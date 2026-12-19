from pathlib import Path

import yaml

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
TAG = "v[0-9]+.[0-9]+.[0-9]+"


def _load():
    data = yaml.safe_load(CI.read_text())
    # YAML 1.1 parses the bare key `on` as True.
    return data, data.get("on", data.get(True))


def test_push_triggers_include_vn_market_main_and_tag():
    _, on = _load()
    push = on["push"]
    refs = list(push.get("branches", [])) + list(push.get("tags", []))
    assert "vn-market" in push["branches"]
    assert "main" in push["branches"]
    assert TAG in refs


def test_pull_request_trigger_kept():
    _, on = _load()
    assert "pull_request" in on


def test_jobs_exist():
    data, _ = _load()
    for job in ("test", "smoke-install", "lint"):
        assert job in data["jobs"]
