"""Tests for deploy/pi/deploy.sh (AC-23..AC-26, AC-34..AC-39, AC-41)."""

import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "deploy" / "pi" / "deploy.sh"


def git(cwd, *args):
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
    }
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


def _fake(path: Path, body: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(0o755)


class Env:
    """A bare remote, a clone used as TA_DIR, and fake commands logging to calls.log."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.remote = tmp / "remote.git"
        self.work = tmp / "work"
        self.ta = tmp / "ta"
        self.home = tmp / "home"
        self.state = self.home / ".tradingagents" / "run"
        self.fakebin = tmp / "fakebin"
        self.calls = tmp / "calls.log"
        self.calls.write_text("")
        self.home.mkdir()
        git(tmp, "init", "-q", "--bare", "-b", "vn-market", str(self.remote))
        git(tmp, "clone", "-q", str(self.remote), str(self.work))
        git(self.work, "checkout", "-q", "-b", "vn-market")
        (self.work / "a.txt").write_text("1")
        (self.work / "ui").mkdir()
        (self.work / "ui" / "x.txt").write_text("1")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "c1")
        git(self.work, "push", "-q", "origin", "vn-market")
        git(tmp, "clone", "-q", "-b", "vn-market", str(self.remote), str(self.ta))
        git(self.ta, "checkout", "-q", "--detach")
        self._install_fakes()
        # sample user data and untracked files
        (self.home / ".tradingagents" / "memory").mkdir(parents=True)
        (self.home / ".tradingagents" / "memory" / "m.md").write_text("memory")
        (self.ta / ".env").write_text("FOO=bar\n")
        (self.ta / "untracked.txt").write_text("keep")

    def _install_fakes(self):
        log = f'echo "$(basename "$0") $* (cwd=$PWD)" >> "{self.calls}"\n'
        _fake(self.fakebin / "systemctl", log + """
            if [ "$2" = "is-active" ]; then
              case "$3" in
                tradingagents-ui.service) ans="${FAKE_UI_ACTIVE:-active}" ;;
                tradingagents-telegram.service) ans="${FAKE_TG_ACTIVE:-active}" ;;
                *) if [[ ",${FAKE_ROUTINES_ACTIVE:-}," == *",$3,"* ]]; then ans=active; else ans=inactive; fi ;;
              esac
              echo "$ans"; [ "$ans" = active ]; exit
            fi
            exit "${FAKE_RESTART_RC:-0}"
        """)
        _fake(self.fakebin / "flock", log + 'exit "${FAKE_FLOCK_RC:-0}"\n')
        _fake(self.fakebin / "curl", log + 'exit "${FAKE_CURL_RC:-0}"\n')
        _fake(self.fakebin / "npm", log + """
            # FAKE_NPM_FAIL_ON=ci|run fails only the first call of that subcommand
            if [ "$1" = "${FAKE_NPM_FAIL_ON:-}" ] && [ "$(grep -c "^npm $1 " "%s")" = 1 ]; then exit 1; fi
            exit 0
        """ % self.calls)  # noqa: UP031 - the shell text is full of ${...}, so no str.format
        # *_RC fails every call; *_FAIL_FIRST fails only the first call
        for name, var in (("pip", "PIP"), ("python", "PY"), ("tradingagents", "TA")):
            _fake(self.ta / ".venv" / "bin" / name, log + f"""
                if [ -n "${{FAKE_{var}_FAIL_FIRST:-}}" ] && [ "$(grep -c "^{name} " "{self.calls}")" = 1 ]; then exit 1; fi
                exit "${{FAKE_{var}_RC:-0}}"
            """)

    def commit(self, files=None, msg="c"):
        for name, content in (files or {"a.txt": msg}).items():
            p = self.work / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", msg)
        git(self.work, "push", "-q", "origin", "vn-market")
        return git(self.work, "rev-parse", "HEAD")

    def head(self):
        return git(self.ta, "rev-parse", "HEAD")

    def run(self, **extra):
        env = {
            "PATH": f"{self.fakebin}:{os.environ['PATH']}",
            "HOME": str(self.home),
            "TA_DIR": str(self.ta),
            "TA_SETTLE_SECONDS": "0",
            "TELEGRAM_BOT_TOKEN": "tok",
            "TELEGRAM_ALLOWED_USERS": "11,22",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
        env.update(extra)
        return subprocess.run(
            ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, cwd=self.tmp
        )

    def calls_list(self):
        return self.calls.read_text().splitlines()

    def called(self, prefix):
        return [c for c in self.calls_list() if c.startswith(prefix)]

    def log(self):
        p = self.state / "deploy.log"
        return p.read_text() if p.exists() else ""

    def assert_data_intact(self):
        assert (self.home / ".tradingagents" / "memory" / "m.md").read_text() == "memory"
        assert (self.ta / ".env").read_text() == "FOO=bar\n"
        assert (self.ta / "untracked.txt").read_text() == "keep"


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_script_mode_is_executable_in_git():  # AC-41
    out = git(REPO, "ls-files", "-s", "deploy/pi/deploy.sh")
    assert out.startswith("100755")


def test_script_header_and_defaults():  # AC-23
    text = SCRIPT.read_text()
    assert "set -euo pipefail" in text
    for default in ('TA_STATE_DIR:-$HOME/.tradingagents/run', "TA_REMOTE:-origin",
                    "TA_BRANCH:-vn-market", "TA_SETTLE_SECONDS:-10"):
        assert default in text


def test_default_ta_dir_and_state_dir(env):  # AC-23
    # TA_DIR and TA_STATE_DIR unset: TA_DIR is the repo two levels above the
    # script, the state dir defaults under HOME.
    new = env.commit()
    script = env.ta / "deploy" / "pi" / "deploy.sh"
    script.parent.mkdir(parents=True)
    shutil.copy(SCRIPT, script)
    cp = subprocess.run(
        ["bash", str(script)], capture_output=True, text=True, cwd=env.tmp,
        env={"PATH": f"{env.fakebin}:{os.environ['PATH']}", "HOME": str(env.home),
             "TA_SETTLE_SECONDS": "0", "GIT_CONFIG_GLOBAL": "/dev/null"},
    )
    assert cp.returncode == 0, cp.stderr
    assert env.head() == new
    pip = env.called("pip install -e .")
    assert pip and pip[0].endswith(f"(cwd={env.ta.resolve()})")
    assert (env.state / "deploy.log").exists()


def test_no_new_commit_does_nothing_twice(env):  # AC-24
    old = env.head()
    for _ in range(2):
        cp = env.run()
        assert cp.returncode == 0
        assert env.head() == old
        assert not env.called("pip")
        assert not any("restart" in c for c in env.called("systemctl"))
        assert not env.called("curl")
    env.assert_data_intact()


def test_new_commit_deploys(env):  # AC-25
    new = env.commit()
    cp = env.run()
    assert cp.returncode == 0, cp.stderr
    assert env.head() == new
    detached = subprocess.run(["git", "symbolic-ref", "-q", "HEAD"], cwd=env.ta)
    assert detached.returncode != 0
    calls = env.calls_list()
    assert any(c.startswith("pip install -e .") for c in calls)
    assert any(c.startswith('python -c import tradingagents, cli.main') for c in calls)
    assert any(c.startswith("tradingagents --help") for c in calls)
    restart = [c for c in calls if "restart" in c]
    assert restart and "--user restart tradingagents-telegram.service tradingagents-ui.service" in restart[0]
    after = calls[calls.index(restart[0]) + 1:]
    assert any("is-active tradingagents-ui.service" in c for c in after)
    assert any("is-active tradingagents-telegram.service" in c for c in after)
    curls = env.called("curl")
    assert len(curls) == 2
    assert env.called("npm") == []
    env.assert_data_intact()


def test_ui_change_runs_npm_in_ui_dir(env):  # AC-26
    env.commit({"ui/x.txt": "changed"})
    cp = env.run()
    assert cp.returncode == 0, cp.stderr
    npm = env.called("npm")
    assert len(npm) == 2
    assert npm[0].startswith("npm ci") and npm[1].startswith("npm run build")
    assert all(c.endswith("/ui)") for c in npm)


def test_no_ui_change_no_npm(env):  # AC-26
    env.commit({"a.txt": "other"})
    assert env.run().returncode == 0
    assert env.called("npm") == []


def test_routine_active_skips_then_deploys(env):  # AC-34
    old = env.head()
    new = env.commit()
    for unit in ("morning", "evening", "rank-watch"):
        cp = env.run(FAKE_ROUTINES_ACTIVE=f"tradingagents-{unit}.service")
        assert cp.returncode == 0
        assert env.head() == old
        assert not env.called("pip")
        assert not env.called("curl")
        assert not any("restart" in c for c in env.called("systemctl"))
    assert "tradingagents-" in env.log()
    assert env.run().returncode == 0
    assert env.head() == new
    env.assert_data_intact()


def test_lock_held_exits_immediately(env):  # AC-35
    env.commit()
    old = env.head()
    cp = env.run(FAKE_FLOCK_RC="1")
    assert cp.returncode == 0
    assert env.head() == old
    assert not env.called("pip")
    assert not any("restart" in c for c in env.called("systemctl"))
    # git fetch not done: origin ref in TA_DIR still the old commit
    assert git(env.ta, "rev-parse", "origin/vn-market") == old
    env.assert_data_intact()


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock not installed")
def test_real_flock_held_by_other_process(env):  # AC-35
    env.commit()
    old = env.head()
    env.state.mkdir(parents=True)
    # real flock found after fakebin: drop the fake so the real one is used
    (env.fakebin / "flock").unlink()
    holder = subprocess.Popen(
        ["flock", str(env.state / "deploy.lock"), "sleep", "5"]
    )
    try:
        import time
        time.sleep(0.5)
        cp = env.run()
        assert cp.returncode == 0
        assert env.head() == old
        assert not env.called("pip")
    finally:
        holder.kill()


def test_no_token_deploys_without_curl(env):  # AC-36
    new = env.commit()
    cp = env.run(TELEGRAM_BOT_TOKEN="")
    assert cp.returncode == 0
    assert env.head() == new
    assert not env.called("curl")
    assert env.called("pip")
    assert "Không gửi được tin" in env.log()
    env.assert_data_intact()


def test_empty_users_no_curl(env):  # AC-36
    env.commit()
    assert env.run(TELEGRAM_ALLOWED_USERS="").returncode == 0
    assert not env.called("curl")
    assert "Không gửi được tin" in env.log()


def test_curl_failure_does_not_fail_deploy(env):  # AC-36
    new = env.commit()
    cp = env.run(FAKE_CURL_RC="22")
    assert cp.returncode == 0
    assert env.head() == new
    assert len(env.called("curl")) == 2
    assert not (env.state / "deploy.bad").exists()


def test_credentials_from_dotenv(env):  # AC-37
    env.commit()
    (env.ta / ".env").write_text(
        'FOO=bar\nTELEGRAM_BOT_TOKEN="dottoken"\nTELEGRAM_ALLOWED_USERS=7, 8,9\n'
    )
    cp = env.run(TELEGRAM_BOT_TOKEN="", TELEGRAM_ALLOWED_USERS="")
    assert cp.returncode == 0
    curls = env.called("curl")
    assert len(curls) == 3
    assert all("api.telegram.org/botdottoken/sendMessage" in c for c in curls)
    assert any("chat_id=7" in c for c in curls) and any("chat_id=9" in c for c in curls)


def test_message_names_commit_in_vietnamese(env):  # AC-25
    new = env.commit()
    env.run()
    assert all(new[:7] in c for c in env.called("curl"))
    assert any("chat_id=11" in c for c in env.called("curl"))
    assert any("chat_id=22" in c for c in env.called("curl"))


def test_log_has_timestamps(env):  # AC-38
    env.commit()
    env.run()
    lines = env.log().splitlines()
    assert lines
    import re
    assert all(re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", ln) for ln in lines)


def test_known_bad_commit_skipped_silently(env):
    new = env.commit()
    env.state.mkdir(parents=True)
    (env.state / "deploy.bad").write_text(new + "\n")
    old = env.head()
    cp = env.run()
    assert cp.returncode == 0
    assert env.head() == old
    assert not env.called("pip") and not env.called("curl")
    env.assert_data_intact()


BAD_STEP_CASES = [
    ("FAKE_PY_FAIL_FIRST", "kiểm import", {}),
    ("FAKE_PIP_FAIL_FIRST", "pip install", {}),
    ("FAKE_TA_FAIL_FIRST", "tradingagents --help", {}),
    ("FAKE_NPM_FAIL_ON", "npm build", {"value": "ci", "ui": True}),
    ("FAKE_NPM_FAIL_ON", "npm build", {"value": "run", "ui": True}),
    ("FAKE_UI_ACTIVE", "kiểm is-active", {"value": "failed"}),
    ("FAKE_TG_ACTIVE", "kiểm is-active", {"value": "inactive"}),
]


@pytest.mark.parametrize("var,step,opt", BAD_STEP_CASES)
def test_failing_step_rolls_back(env, var, step, opt):  # AC-27..AC-29
    old = env.head()
    new = env.commit({"ui/x.txt": "changed"} if opt.get("ui") else None)
    cp = env.run(**{var: opt.get("value", "1")})
    assert cp.returncode == 0, cp.stderr
    assert env.head() == old
    assert (env.state / "deploy.bad").read_text().split() == [new]
    calls = env.calls_list()
    assert len([c for c in calls if c.startswith("pip install -e .")]) >= 2
    assert any("--user restart" in c for c in calls)
    curls = env.called("curl")
    assert len(curls) == 2
    assert all(new[:7] in c and step in c for c in curls)
    if opt.get("ui"):
        assert len(env.called("npm run build")) >= 1  # rollback rebuilt the UI
    env.assert_data_intact()


def test_restart_failure_rolls_back(env):  # AC-28
    old = env.head()
    new = env.commit()
    sc = env.fakebin / "systemctl"
    sc.write_text(sc.read_text().replace(
        'exit "${FAKE_RESTART_RC:-0}"',
        f'[ "$(git -C "{env.ta}" rev-parse HEAD)" = "{old}" ] && exit 0; exit 1'))
    cp = env.run()
    assert cp.returncode == 0
    assert env.head() == old
    assert (env.state / "deploy.bad").read_text().split() == [new]
    assert len([c for c in env.called("systemctl") if "--user restart" in c]) == 2
    assert all("restart" in c and new[:7] in c for c in env.called("curl"))
    env.assert_data_intact()


def test_settle_seconds_waited_before_check(env):  # AC-29
    import time
    env.commit()
    t = time.time()
    assert env.run(TA_SETTLE_SECONDS="2").returncode == 0
    assert time.time() - t >= 2


def test_newer_commit_after_bad_is_deployed(env):  # AC-31
    bad = env.commit({"a.txt": "bad"})
    env.state.mkdir(parents=True)
    (env.state / "deploy.bad").write_text(bad + "\n")
    newer = env.commit({"a.txt": "good"})
    assert env.run().returncode == 0
    assert env.head() == newer
    assert (env.state / "deploy.bad").read_text().split() == [bad]


def test_bad_list_kept_and_old_bad_stays_skipped(env):  # AC-32
    x = env.commit({"a.txt": "x"})
    env.state.mkdir(parents=True)
    (env.state / "deploy.bad").write_text(x + "\n")
    y = env.commit({"a.txt": "y"})
    assert env.run().returncode == 0
    assert env.head() == y
    git(env.work, "push", "-q", "--force", "origin", f"{x}:vn-market")
    env.calls.write_text("")
    cp = env.run()
    assert cp.returncode == 0
    assert env.head() == y
    assert not env.called("pip") and not env.called("curl")
    assert not any("restart" in c for c in env.called("systemctl"))
    assert (env.state / "deploy.bad").read_text().split() == [x]
    env.assert_data_intact()


def test_bad_list_appends(env):  # AC-27
    first = env.commit({"a.txt": "first"})
    assert env.run(FAKE_PY_RC="1").returncode == 0
    second = env.commit({"a.txt": "second"})
    assert env.run(FAKE_PY_RC="1").returncode == 0
    assert (env.state / "deploy.bad").read_text().split() == [first, second]


def test_force_push_to_older_commit_deploys_it(env):  # AC-33
    c1 = env.head()
    c2 = env.commit({"a.txt": "2"})
    c3 = env.commit({"a.txt": "3"})
    assert env.run().returncode == 0
    assert env.head() == c3
    git(env.work, "push", "-q", "--force", "origin", f"{c2}:vn-market")
    assert env.run().returncode == 0
    assert env.head() == c2 != c1
    env.assert_data_intact()


def test_rollback_failure_exits_nonzero(env):  # AC-40
    old = env.head()
    new = env.commit()
    cp = env.run(FAKE_PIP_RC="1")
    assert cp.returncode != 0
    assert (env.state / "deploy.bad").read_text().split() == [new]
    assert len(env.called("curl")) == 2
    assert all(new[:7] in c for c in env.called("curl"))
    assert env.head() == old
    env.assert_data_intact()
