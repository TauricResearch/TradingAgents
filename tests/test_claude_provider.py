"""The claude provider runs on the person's Anthropic sign-in.

The sign-in is the OAuth profile the Anthropic CLI leaves on disk; the SDK reads
it and sends a bearer token. A profile is written here under a temporary config
directory, so the provider is exercised for real, and the CLI is a fake.
"""

import json
import os
import time
from types import SimpleNamespace
from unittest import mock

import anthropic
import httpx2
import pytest
import typer
from typer.testing import CliRunner

import cli.prompts as prompts
from tradingagents import default_config
from tradingagents.llm_clients import anthropic_client, claude_auth, factory
from tradingagents.llm_clients.anthropic_client import SignedInChatAnthropic
from tradingagents.llm_clients.signed_in import SIGNED_IN_PROVIDERS


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    """A config directory with no profile; ``profile()`` writes one."""
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_PROFILE", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    return tmp_path


def _profile(config_dir, name="default", token="tok-1", **config):
    (config_dir / "configs").mkdir(exist_ok=True)
    (config_dir / "credentials").mkdir(exist_ok=True)
    cfg = config_dir / "configs" / f"{name}.json"
    cfg.write_text(json.dumps({"version": "1.0", "authentication": {"type": "user_oauth"},
                               "organization_id": "org_1", "workspace_id": "wrkspc_1", **config}))
    cfg.chmod(0o600)
    creds = config_dir / "credentials" / f"{name}.json"
    creds.write_text(json.dumps({"type": "oauth_token", "access_token": token,
                                 "expires_at": int(time.time()) + 3600}))
    creds.chmod(0o600)


def _llm(base_url=None, **kwargs):
    config = {**default_config.DEFAULT_CONFIG, "llm_provider": "claude", "anthropic_effort": "high", **kwargs}
    return factory.create_llm_client("claude", "claude-opus-5-5", base_url,
                                     **factory.build_llm_kwargs(config)).get_llm()


# --- the client ------------------------------------------------------------------

@pytest.mark.unit
def test_claude_is_a_signed_in_provider():
    assert "claude" in SIGNED_IN_PROVIDERS


@pytest.mark.unit
def test_the_sign_in_is_sent_as_a_bearer_never_an_api_key(config_dir, monkeypatch):
    _profile(config_dir)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-be-used")
    seen = {}

    def handler(request):
        seen.update(headers=dict(request.headers), url=str(request.url))
        return httpx2.Response(200, json={"data": [], "has_more": False, "first_id": None, "last_id": None})

    monkeypatch.setattr(anthropic_client, "_get_default_httpx_client",
                        lambda **kw: httpx2.Client(transport=httpx2.MockTransport(handler), base_url=kw["base_url"]))
    llm = _llm()
    assert isinstance(llm, SignedInChatAnthropic)
    assert llm.effort == "high"
    client = llm._client
    assert client.api_key is None
    client.models.list(limit=1)
    assert seen["headers"]["authorization"] == "Bearer tok-1"
    assert "oauth-2025-04-20" in seen["headers"]["anthropic-beta"]
    assert seen["headers"]["anthropic-workspace-id"] == "wrkspc_1"
    assert "x-api-key" not in seen["headers"]
    assert seen["url"].startswith("https://api.anthropic.com/")


@pytest.mark.unit
def test_the_profile_s_endpoint_is_used_unless_the_run_names_one(config_dir):
    _profile(config_dir, base_url="https://relay.example")
    assert str(_llm()._client.base_url).rstrip("/") == "https://relay.example"
    assert str(_llm(base_url="https://mine.example/")._client.base_url).rstrip("/") == "https://mine.example"


@pytest.mark.unit
def test_a_named_profile_is_read(config_dir, monkeypatch):
    _profile(config_dir, name="work", token="tok-work")
    monkeypatch.setenv("ANTHROPIC_PROFILE", "work")
    assert _llm()._client._token_cache.get_token() == "tok-work"
    assert claude_auth.signed_in_as() == "profile 'work', organization org_1, workspace wrkspc_1"


@pytest.mark.unit
def test_a_run_without_a_sign_in_stops_before_any_request(config_dir):
    with pytest.raises(claude_auth.ClaudeAuthError, match="tradingagents login claude"):
        _llm()


@pytest.mark.unit
def test_an_api_key_passed_to_the_signed_in_provider_is_refused(config_dir):
    _profile(config_dir)
    with pytest.raises(ValueError, match="sign-in, not an api_key"):
        factory.create_llm_client("claude", "claude-opus-5-5", api_key="sk-x").get_llm()


@pytest.mark.unit
def test_a_claude_tier_beside_a_keyed_anthropic_tier_keeps_each_credential(config_dir, monkeypatch):
    _profile(config_dir)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-anthropic")
    config = {**default_config.DEFAULT_CONFIG, "llm_provider": "anthropic", "backend_url": None,
              "quick_think_provider": "claude", "quick_think_llm": "claude-sonnet-5-5",
              "deep_think_llm": "claude-opus-5-5", "anthropic_effort": "low"}
    quick = factory.create_tier_client(config, "quick").get_llm()
    deep = factory.create_tier_client(config, "deep").get_llm()
    assert isinstance(quick, SignedInChatAnthropic) and quick.effort == "low"
    assert quick._client.api_key is None
    assert not isinstance(deep, SignedInChatAnthropic)
    assert deep._client.api_key == "sk-anthropic"


# --- signing in and out -------------------------------------------------------------

@pytest.mark.unit
def test_sign_in_runs_the_anthropic_cli_then_checks_the_profile(config_dir, monkeypatch):
    monkeypatch.setattr(claude_auth.shutil, "which", lambda name: "/usr/local/bin/ant")
    monkeypatch.setenv("ANTHROPIC_PROFILE", "work")
    ran = []

    def run(argv):
        ran.append(argv)
        _profile(config_dir, name="work")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(claude_auth, "check", lambda: "profile 'work'")
    assert claude_auth.sign_in(say=lambda line: None, run=run) == "profile 'work'"
    assert ran == [["/usr/local/bin/ant", "auth", "login", "--profile", "work"]]


@pytest.mark.unit
def test_sign_in_without_the_cli_says_how_to_install_it(config_dir, monkeypatch):
    monkeypatch.setattr(claude_auth.shutil, "which", lambda name: None)
    with pytest.raises(claude_auth.ClaudeAuthError, match="brew install anthropics/tap/ant"):
        claude_auth.sign_in(say=lambda line: None, run=lambda argv: pytest.fail("must not run"))


@pytest.mark.unit
def test_a_cli_login_that_does_not_complete_is_reported(config_dir, monkeypatch):
    monkeypatch.setattr(claude_auth.shutil, "which", lambda name: "ant")
    with pytest.raises(claude_auth.ClaudeAuthError, match="did not complete"):
        claude_auth.sign_in(say=lambda line: None, run=lambda argv: SimpleNamespace(returncode=1))


@pytest.mark.unit
def test_check_names_a_refused_or_unreachable_sign_in(config_dir, monkeypatch):
    _profile(config_dir)
    request = httpx2.Request("GET", "https://api.anthropic.com/v1/models")

    def refuse(self, **kw):
        raise anthropic.AuthenticationError("invalid token", response=httpx2.Response(401, request=request),
                                            body={"error": {"message": "invalid token"}})

    with mock.patch.object(anthropic.resources.models.Models, "list", refuse), \
         pytest.raises(claude_auth.ClaudeAuthError, match="login claude"):
        claude_auth.check()

    def down(self, **kw):
        raise anthropic.APIConnectionError(request=request)

    with mock.patch.object(anthropic.resources.models.Models, "list", down), \
         pytest.raises(claude_auth.ClaudeAuthError, match="Could not reach"):
        claude_auth.check()


@pytest.mark.unit
def test_sign_out_goes_through_the_cli(config_dir, monkeypatch):
    assert claude_auth.sign_out() is None
    _profile(config_dir)
    monkeypatch.setattr(claude_auth.shutil, "which", lambda name: None)
    assert claude_auth.sign_out() == "kept"
    monkeypatch.setattr(claude_auth.shutil, "which", lambda name: "ant")
    ran = []
    assert claude_auth.sign_out(run=lambda argv: ran.append(argv) or SimpleNamespace(returncode=0)) == "revoked"
    assert ran == [["ant", "auth", "logout"]]


@pytest.mark.unit
def test_cli_login_and_logout_claude(config_dir, monkeypatch):
    import cli.main as m

    monkeypatch.setattr(claude_auth, "sign_in", lambda say: "profile 'default'")
    monkeypatch.setattr(claude_auth, "sign_out", lambda: "revoked")
    runner = CliRunner()
    signed_in = runner.invoke(m.app, ["login", "claude"])
    assert signed_in.exit_code == 0, signed_in.output
    assert "Signed in to Anthropic" in signed_in.output and "API rates" in signed_in.output
    signed_out = runner.invoke(m.app, ["logout", "claude"])
    assert signed_out.exit_code == 0 and "Signed out of Anthropic" in signed_out.output

    def refuse(say):
        raise claude_auth.ClaudeAuthError("The `ant` command was not found.")

    monkeypatch.setattr(claude_auth, "sign_in", refuse)
    refused = runner.invoke(m.app, ["login", "claude"])
    assert refused.exit_code == 1 and "ant" in refused.output


# --- the CLI before a run -------------------------------------------------------------

@pytest.mark.unit
def test_claude_is_offered_under_subscription():
    shown = []

    def select(message, choices, **kwargs):
        shown.append([c.title for c in choices])
        if message.startswith("Select your LLM"):
            return SimpleNamespace(ask=lambda: next(c.value for c in choices if c.title.startswith("Subscription")))
        return SimpleNamespace(ask=lambda: next(c.value for c in choices if c.title.startswith("Claude")))

    with mock.patch("cli.prompts.questionary.select", select):
        provider, url = prompts.select_llm_provider()
    assert not any(t.startswith("Claude (") for t in shown[0])
    assert shown[1] == ["ChatGPT (Plus or Pro plan)", "Claude (Anthropic sign-in)"]
    assert (provider, url) == ("claude", "https://api.anthropic.com/")


@pytest.mark.unit
def test_a_working_sign_in_is_named_before_the_run(monkeypatch, capsys):
    monkeypatch.setattr(claude_auth, "check", lambda: "profile 'default', organization org_1")
    monkeypatch.setattr(claude_auth, "signed_in_as", lambda: "profile 'default', organization org_1")
    prompts.ensure_signed_in("claude")
    assert "Using your Anthropic sign-in" in capsys.readouterr().out


@pytest.mark.unit
def test_an_interactive_run_signs_in_through_the_login_command(monkeypatch, capsys):
    def missing():
        raise claude_auth.ClaudeAuthError(claude_auth.LOGIN_HINT)

    monkeypatch.setattr(claude_auth, "check", missing)
    monkeypatch.setattr(claude_auth, "signed_in_as", lambda: "profile 'default'")
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    ran = []
    monkeypatch.setattr(prompts.subprocess, "run", lambda argv: ran.append(argv) or SimpleNamespace(returncode=0))
    prompts.ensure_signed_in("claude")
    assert ran[0][1:] == ["-P", "-m", "cli.main", "login", "claude"]

    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(typer.Exit):
        prompts.ensure_signed_in("claude")
    assert "tradingagents login claude" in capsys.readouterr().out


@pytest.mark.unit
def test_the_sign_in_s_models_are_listed_for_the_picker(config_dir, monkeypatch):
    _profile(config_dir)
    page = [SimpleNamespace(id="claude-opus-5-5", display_name="Claude Opus 5.5"),
            SimpleNamespace(id="claude-x", display_name=None)]
    with mock.patch.object(anthropic.resources.models.Models, "list", lambda self, **kw: page):
        assert claude_auth.list_models() == [("Claude Opus 5.5", "claude-opus-5-5"), ("claude-x", "claude-x")]


@pytest.mark.unit
def test_effort_is_asked_for_the_signed_in_provider_too():
    assert "claude" in factory.ANTHROPIC_PROVIDERS
    assert factory.build_llm_kwargs({"llm_provider": "claude", "anthropic_effort": "medium"})["effort"] == "medium"
    assert os.environ.get("ANTHROPIC_API_KEY") != "sk-should-not-be-used"
