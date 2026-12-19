"""Starting and stopping what stays up between commands: the DocGraph server and the Telegram bot.

``up`` starts each in its own session, apart from any terminal, logging to ``services_dir``; ``down``
stops what ``up`` started and nothing else: a DocGraph some other shell started keeps running, and is
only reported. ``status`` reads the two, the TCBS sign-in's expiry and the free disk.

It only keeps these two running. The routines stay the user's to run by hand.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests

LOG_LIMIT = 20_000_000          # a log past this many bytes is set aside at the next start
READY_SECONDS = 90.0            # how long `up` waits for DocGraph to answer (it loads its models)
STOP_SECONDS = 15.0             # how long `down` waits after asking a service to stop
ASK_AGAIN_SECONDS = 5.0         # when it interrupts: uvicorn waits on open connections until a SIGINT follows
LOW_DISK_BYTES = 5_000_000_000


@dataclass
class State:
    """A service as found or left: ``running`` by ``up`` at ``pid``, or ``foreign`` (answering, but
    started elsewhere), with a note for the user."""

    name: str
    running: bool = False
    pid: int | None = None
    foreign: bool = False
    note: str = ""
    log: Path | None = None


def services_dir(config: dict) -> Path:
    """``services_dir`` (the default config puts it at ~/.tradingagents/run), else a folder in ``results_dir``."""
    given = config.get("services_dir")
    return Path(given).expanduser() if given else Path(config["results_dir"]).expanduser() / "run"


def _files(config: dict, name: str) -> tuple[Path, Path]:
    folder = services_dir(config)
    return folder / f"{name}.pid", folder / f"{name}.log"


def _command_of(pid: int) -> str:
    """The process's command line, empty when there is no such process."""
    result = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True)
    return result.stdout.strip()


def _live_pid(config: dict, name: str, marker: str) -> int | None:
    """The pid ``up`` recorded, if that process is still this service: the system may have given the
    number to something else since, and that must never be stopped."""
    pid_file, _log = _files(config, name)
    try:
        pid = int(pid_file.read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if marker in _command_of(pid) else None


def _start(config: dict, name: str, command: list[str], cwd: str | None, env: dict) -> tuple[subprocess.Popen, Path]:
    pid_file, log = _files(config, name)
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > LOG_LIMIT:
        log.replace(log.with_suffix(".log.1"))
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=fd,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    finally:
        os.close(fd)
    pid_file.write_text(str(process.pid))
    return process, log


def _tail(log: Path, lines: int = 5) -> str:
    try:
        return "\n".join(log.read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


def docgraph_answers(url: str, get: Callable = requests.get) -> bool:
    try:
        return get(f"{url.rstrip('/')}/api/health", timeout=3).status_code == 200
    except requests.RequestException:
        return False


def _without_dotenv(env: dict, dotenv_names: set[str]) -> dict:
    """The environment for DocGraph: without this project's .env (its keys are not DocGraph's to read)
    and without an activated virtualenv's marker."""
    return {k: v for k, v in env.items() if k not in dotenv_names and k != "VIRTUAL_ENV"}


def _dotenv_names() -> set[str]:
    from dotenv import dotenv_values, find_dotenv

    path = find_dotenv(usecwd=True)
    return set(dotenv_values(path)) if path else set()


def docgraph_servers(listing: str) -> list[int]:
    """The pids in a ``ps`` listing (``pid command``) running DocGraph's own program with ``serve``,
    directly or as `poetry run` writes it. A shell whose script merely names them is not one."""
    found = []
    for line in listing.splitlines():
        pid, _, command = line.strip().partition(" ")
        program = command.split(" ", 1)[0].rsplit("/", 1)[-1]
        if program not in ("zsh", "bash", "sh") and re.search(r"bin/docgraph['\"]?,?\s+['\"]?serve\b", command):
            found.append(int(pid))
    return found


def _other_docgraphs() -> list[int]:
    """Every DocGraph server process on this machine, including one no longer listening that still
    holds the index open while it waits to exit."""
    return docgraph_servers(subprocess.run(["ps", "-axwwo", "pid=,command="], capture_output=True, text=True).stdout)


def docgraph_program(folder: str | Path, run: Callable = subprocess.run) -> Path | None:
    """The ``docgraph`` program in whichever of the folder's Poetry environments has it installed.
    `poetry run` picks its environment by the Python first on the PATH, so from an activated virtualenv
    or conda it can pick an empty one."""
    listed = run(["poetry", "env", "list", "--full-path"], cwd=str(folder), capture_output=True, text=True)
    for line in listed.stdout.splitlines():
        program = Path(line.replace("(Activated)", "").strip()) / "bin" / "docgraph"
        if line.strip() and program.is_file():
            return program
    return None


def docgraph_state(config: dict, answers: Callable = docgraph_answers) -> State:
    url = config.get("docgraph_url")
    _pid_file, log = _files(config, "docgraph")
    if not url:
        return State("docgraph", note="TRADINGAGENTS_DOCGRAPH_URL is not set")
    pid = _live_pid(config, "docgraph", "docgraph")
    if pid:
        ready = answers(url)
        return State("docgraph", running=True, pid=pid, log=log, note=url if ready else f"{url}, still starting")
    if answers(url):
        return State("docgraph", foreign=True, note=f"{url} answers, but `up` did not start it")
    return State("docgraph", note=f"{url} does not answer")


def start_docgraph(config: dict, answers: Callable = docgraph_answers, sleep: Callable = time.sleep,
                   ready_seconds: float = READY_SECONDS, command: list[str] | None = None,
                   others: Callable = _other_docgraphs) -> State:
    """Start DocGraph unless it is already up, and wait for it to answer. Two servers must never share
    its index, so a process of an earlier one still exiting holds the start back."""
    state = docgraph_state(config, answers)
    if state.running or state.foreign or not config.get("docgraph_url"):
        return state
    folder = config.get("docgraph_dir")
    if command is None:
        lingering = others()
        if lingering:
            pids = ", ".join(map(str, lingering))
            return State("docgraph", note=f"another DocGraph process is still running ({pids}) and holds its data; "
                                          f"not starting a second. Stop it first: kill -INT {pids}")
        if not folder or not Path(folder).expanduser().is_dir():
            return State("docgraph", note="set TRADINGAGENTS_DOCGRAPH_DIR in .env to DocGraph's folder")
        if not shutil.which("poetry"):
            return State("docgraph", note="poetry is not on the PATH")
        program = docgraph_program(Path(folder).expanduser())
        if not program:
            return State("docgraph", note=f"no Poetry environment of {folder} has DocGraph; run `poetry install` there")
        command = [str(program), "serve"]
    # Its reranker takes gigabytes: load it at the first search that needs it, not at every start.
    env = {"DOCGRAPH_RERANK_PREWARM": "false", **_without_dotenv(dict(os.environ), _dotenv_names())}
    process, log = _start(config, "docgraph", command, str(Path(folder).expanduser()) if folder else None, env)
    waited = 0.0
    while waited < ready_seconds:
        if process.poll() is not None:
            return State("docgraph", log=log, note=f"stopped at once (exit {process.returncode}):\n{_tail(log)}")
        if answers(config["docgraph_url"]):
            return State("docgraph", running=True, pid=process.pid, log=log, note=config["docgraph_url"])
        sleep(1.0)
        waited += 1.0
    return State("docgraph", running=True, pid=process.pid, log=log, note="still starting; see its log")


def telegram_state(config: dict) -> State:
    _pid_file, log = _files(config, "telegram")
    pid = _live_pid(config, "telegram", "telegram")
    if pid:
        return State("telegram", running=True, pid=pid, log=log)
    return State("telegram", note="not running", log=log if log.exists() else None)


def start_telegram(config: dict, basket: str = "VN30", portfolio: str = "tcbs", sleep: Callable = time.sleep,
                   command: list[str] | None = None, settle_seconds: float = 3.0) -> State:
    """Start the bot unless it is already up. It reads its token from .env, so it starts in this
    folder; a bot that exits at once (no token) is reported."""
    state = telegram_state(config)
    if state.running:
        return state
    if command is None:
        if not os.environ.get("TELEGRAM_BOT_TOKEN", "").strip():
            return State("telegram", note="set TELEGRAM_BOT_TOKEN in .env")
        command = [str(Path(sys.executable).parent / "tradingagents"), "telegram", "--basket", basket,
                   "--portfolio", portfolio]
    process, log = _start(config, "telegram", command, os.getcwd(), {**os.environ, "PYTHONUNBUFFERED": "1"})
    sleep(settle_seconds)
    if process.poll() is not None:
        return State("telegram", log=log, note=f"stopped at once (exit {process.returncode}):\n{_tail(log)}")
    return State("telegram", running=True, pid=process.pid, log=log)


def stop(config: dict, name: str, sleep: Callable = time.sleep, stop_seconds: float = STOP_SECONDS) -> State:
    """Ask the service ``up`` started to stop, and wait for it, interrupting it if it lingers: a client
    holding a stream open keeps uvicorn waiting until a SIGINT follows the first signal (another SIGTERM
    does nothing), and it still shuts down in order. It is never killed: DocGraph holds its index open,
    so one slow to stop is reported instead."""
    pid_file, _log = _files(config, name)
    pid = _live_pid(config, name, name)
    if pid is None:
        pid_file.unlink(missing_ok=True)
        return State(name, note="was not started by `up`")
    os.killpg(pid, signal.SIGTERM)
    waited, asked_again = 0.0, False
    while waited < stop_seconds:
        if waited >= min(ASK_AGAIN_SECONDS, stop_seconds / 2) and not asked_again:
            os.killpg(pid, signal.SIGINT)
            asked_again = True
        _reap(pid)
        if not _command_of(pid):
            pid_file.unlink(missing_ok=True)
            return State(name, note="stopped")
        sleep(0.25)
        waited += 0.25
    return State(name, running=True, pid=pid, note="asked to stop, still running; see its log")


def _reap(pid: int) -> None:
    """Collect a child of this very process, which would otherwise linger as a zombie."""
    with contextlib.suppress(OSError):
        os.waitpid(pid, os.WNOHANG)


def tcbs_expiry(now: Callable = time.time, claims: Callable | None = None) -> tuple[bool, str]:
    """``(signed in, how long the TCBS sign-in has left)``, from the token on this machine: no request."""
    if claims is None:
        from tradingagents.dataflows.vendors import tcbs

        claims = tcbs.token_claims
    expires = claims().get("exp")
    if not expires:
        return False, "not signed in"
    left = float(expires) - now()
    if left <= 0:
        return False, "expired"
    return True, f"{int(left // 3600)}h{int(left % 3600 // 60):02d}m left"


def free_disk(config: dict) -> tuple[int, bool]:
    """``(free bytes on the disk holding the records, whether that is low)``."""
    folder = Path(config["results_dir"]).expanduser()
    while not folder.exists():
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    return free, free < LOW_DISK_BYTES
