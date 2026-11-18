"""Starting and stopping the services, on a real child process that only sleeps."""

import os
import sys
import time

import pytest

from tradingagents import services

SLEEPER = [sys.executable, "-c", "import time, sys; sys.argv[0]; time.sleep(60)", "docgraph", "telegram"]
_FAILS = [sys.executable, "-c", "print('no token'); raise SystemExit(3)", "docgraph"]


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path / "logs"), "services_dir": str(tmp_path / "run"), "docgraph_url": "http://x:1"}


@pytest.fixture
def cleanup(config):
    yield
    for name in ("docgraph", "telegram"):
        services.stop(config, name, stop_seconds=5)


@pytest.mark.unit
def test_up_starts_docgraph_waits_for_it_and_down_stops_it(config, cleanup, monkeypatch):
    monkeypatch.setattr(services, "_dotenv_names", lambda: set())
    answers = iter([False, False, True, True])
    state = services.start_docgraph(config, answers=lambda url: next(answers), sleep=lambda s: None, command=SLEEPER)
    assert state.running and state.pid and state.note == "http://x:1"
    assert services.services_dir(config).joinpath("docgraph.pid").read_text() == str(state.pid)
    os.killpg(state.pid, 0)                                                  # it leads its own session

    again = services.start_docgraph(config, answers=lambda url: True, command=SLEEPER)
    assert again.pid == state.pid                                            # a second `up` starts nothing

    assert services.stop(config, "docgraph").note == "stopped"
    assert not services._command_of(state.pid)
    assert not services.services_dir(config).joinpath("docgraph.pid").exists()


@pytest.mark.unit
def test_a_docgraph_started_elsewhere_is_left_alone(config):
    state = services.start_docgraph(config, answers=lambda url: True, command=SLEEPER)
    assert state.foreign and not state.running and not state.pid
    assert not services.services_dir(config).joinpath("docgraph.pid").exists()
    assert services.stop(config, "docgraph").note == "was not started by `up`"


@pytest.mark.unit
def test_a_recorded_pid_now_used_by_something_else_is_never_stopped(config):
    import subprocess

    stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    try:
        pid_file = services.services_dir(config) / "docgraph.pid"
        pid_file.parent.mkdir(parents=True)
        pid_file.write_text(str(stranger.pid))
        assert services.stop(config, "docgraph").note == "was not started by `up`"
        time.sleep(0.2)
        assert stranger.poll() is None
    finally:
        stranger.kill()
        stranger.wait()


@pytest.mark.unit
def test_a_service_that_exits_at_once_is_reported_with_its_log(config, monkeypatch):
    monkeypatch.setattr(services, "_dotenv_names", lambda: set())
    state = services.start_docgraph(config, answers=lambda url: False, sleep=lambda s: time.sleep(0.2), command=_FAILS)
    assert not state.running and "exit 3" in state.note and "no token" in state.note


@pytest.mark.unit
def test_docgraph_needs_its_folder_and_its_url(config, monkeypatch):
    assert "TRADINGAGENTS_DOCGRAPH_DIR" in services.start_docgraph(config, answers=lambda url: False, others=list).note
    assert "URL" in services.start_docgraph({**config, "docgraph_url": None}).note


@pytest.mark.unit
def test_docgraph_does_not_inherit_this_projects_env_or_virtualenv():
    env = {"PATH": "/bin", "VIRTUAL_ENV": "/venv", "OPENAI_API_KEY": "k", "TELEGRAM_BOT_TOKEN": "t"}
    assert services._without_dotenv(env, {"OPENAI_API_KEY", "TELEGRAM_BOT_TOKEN"}) == {"PATH": "/bin"}


@pytest.mark.unit
def test_the_bot_starts_once_and_needs_a_token(config, cleanup, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert "TELEGRAM_BOT_TOKEN" in services.start_telegram(config).note
    state = services.start_telegram(config, sleep=lambda s: None, command=SLEEPER)
    assert state.running and services.telegram_state(config).pid == state.pid
    assert services.start_telegram(config, command=SLEEPER).pid == state.pid
    log = services.services_dir(config) / "telegram.log"
    assert oct(log.stat().st_mode & 0o777) == "0o600"


@pytest.mark.unit
def test_a_long_log_is_set_aside_at_the_next_start(config, cleanup, monkeypatch):
    monkeypatch.setattr(services, "LOG_LIMIT", 10)
    folder = services.services_dir(config)
    folder.mkdir(parents=True)
    (folder / "telegram.log").write_text("x" * 50)
    services.start_telegram(config, sleep=lambda s: None, command=SLEEPER)
    assert (folder / "telegram.log.1").stat().st_size == 50


@pytest.mark.unit
def test_the_sign_in_expiry_is_read_without_a_request():
    now = lambda: 1000.0  # noqa: E731
    assert services.tcbs_expiry(now, lambda: {"exp": 1000 + 2 * 3600 + 300}) == (True, "2h05m left")
    assert services.tcbs_expiry(now, lambda: {"exp": 999}) == (False, "expired")
    assert services.tcbs_expiry(now, dict) == (False, "not signed in")


@pytest.mark.unit
def test_the_free_disk_is_read_for_a_folder_not_yet_made(config):
    free, low = services.free_disk(config)
    assert free > 0 and low == (free < services.LOW_DISK_BYTES)


@pytest.mark.unit
def test_docgraph_runs_from_the_environment_that_has_it_not_the_activated_one(tmp_path):
    from types import SimpleNamespace

    empty, full = tmp_path / "docgraph-py3.13", tmp_path / "docgraph-py3.12"
    (empty / "bin").mkdir(parents=True)
    (full / "bin").mkdir(parents=True)
    (full / "bin" / "docgraph").write_text("#!/bin/sh")
    listing = f"{empty} (Activated)\n{full}\n"
    assert services.docgraph_program(tmp_path, lambda *a, **k: SimpleNamespace(stdout=listing)) == full / "bin" / "docgraph"
    assert services.docgraph_program(tmp_path, lambda *a, **k: SimpleNamespace(stdout=f"{empty} (Activated)\n")) is None


@pytest.mark.unit
def test_a_service_waiting_on_open_connections_is_interrupted(config, cleanup, monkeypatch, tmp_path):
    # As uvicorn does: SIGTERM only begins the shutdown, and it waits on until a SIGINT.
    monkeypatch.setattr(services, "ASK_AGAIN_SECONDS", 1.0)
    ready = tmp_path / "ready"
    program = (
        "import signal, time, pathlib, sys\n"
        "signal.signal(signal.SIGTERM, lambda *a: None)\n"
        "signal.signal(signal.SIGINT, lambda *a: sys.exit(0))\n"
        f"pathlib.Path({str(ready)!r}).touch()\n"
        "time.sleep(60)\n"
    )
    state = services.start_telegram(config, sleep=lambda s: None, command=[sys.executable, "-c", program, "telegram"])
    while not ready.exists():
        time.sleep(0.05)
    assert services.stop(config, "telegram", stop_seconds=8).note == "stopped"
    assert not services._command_of(state.pid)


@pytest.mark.unit
def test_a_second_docgraph_is_not_started_while_an_earlier_one_holds_its_data(config, tmp_path):
    state = services.start_docgraph({**config, "docgraph_dir": str(tmp_path)}, answers=lambda url: False,
                                    others=lambda: [51207])
    assert not state.running and "51207" in state.note and "kill -INT" in state.note
    assert not services.services_dir(config).joinpath("docgraph.pid").exists()


@pytest.mark.unit
def test_only_docgraphs_own_program_counts_as_a_server():
    listing = """
      10 /venv/bin/python /venv/bin/docgraph serve
      11 /venv/bin/python -c import sys; sys.argv = ['/venv/bin/docgraph', 'serve']; sys.exit(main())
      12 /bin/zsh -c eval 'poetry run /venv/bin/docgraph serve'
      13 /bin/zsh -c grep "docgraph.*serve"
      14 vim docgraph/serve.py
      15 /venv/bin/python /venv/bin/docgraph watch add /x
    """
    assert services.docgraph_servers(listing) == [10, 11]


@pytest.mark.unit
def test_up_starts_docgraph_without_prewarming_its_reranker(config, cleanup, monkeypatch, tmp_path):
    monkeypatch.setattr(services, "_dotenv_names", lambda: set())
    monkeypatch.delenv("DOCGRAPH_RERANK_PREWARM", raising=False)
    seen = tmp_path / "env"
    program = f"import os, pathlib, time; pathlib.Path({str(seen)!r}).write_text(os.environ['DOCGRAPH_RERANK_PREWARM']); time.sleep(60)"
    services.start_docgraph(config, answers=lambda url: seen.exists(), sleep=lambda s: time.sleep(0.1),
                            command=[sys.executable, "-c", program, "docgraph"])
    assert seen.read_text() == "false"
