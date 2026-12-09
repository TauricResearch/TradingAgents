import json
from importlib import metadata

from cli import doctor


def test_dependency_check_reports_missing_and_incompatible_packages(monkeypatch):
    def version(name):
        if name == "installed":
            return "1.0"
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(doctor.metadata, "version", version)
    check = doctor._dependency_check(
        "Core", ["installed>=2", "missing", 'ignored; python_version < "3.0"'], "install"
    )
    assert check.status == "FAIL"
    assert "installed" in check.detail
    assert "missing" in check.detail
    assert "ignored" not in check.detail


def test_model_probe_failure_does_not_expose_endpoint_or_token(monkeypatch):
    url = "https://private.example/v1"
    token = "private-test-token"
    monkeypatch.setenv("COLAB_LLM_API_KEY", token)
    requests = []

    def request(url, **options):
        requests.append((url, options["headers"]))
        raise RuntimeError(f"{url} {token}")

    monkeypatch.setattr(doctor, "_get_json", request)
    checks = doctor._llm_checks(
        {
            "llm_provider": "colab",
            "backend_url": url,
            "quick_think_llm": "quick",
            "deep_think_llm": "deep",
        },
        online=True,
    )
    assert [check.status for check in checks] == ["FAIL", "FAIL"]
    assert requests == [(f"{url}/models", {"Authorization": f"Bearer {token}"})] * 2
    assert all("model listing failed" in check.detail for check in checks)
    assert url not in repr(checks)
    assert token not in repr(checks)


def test_doctor_json_and_strict_exit_status(monkeypatch, capsys):
    monkeypatch.setattr(
        doctor, "run_checks", lambda _: [doctor.Check("Runtime", "WARN", "Check it")]
    )
    assert doctor.main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"name": "Runtime", "status": "WARN", "detail": "Check it"}
    ]
    assert doctor.main(["--strict"]) == 1
