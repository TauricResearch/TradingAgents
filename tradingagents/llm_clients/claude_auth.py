"""Sign in to Anthropic, so a run uses the person's Anthropic sign-in instead of an API key.

Anthropic's sign-in is the OAuth profile that ``ant auth login`` (the Anthropic CLI)
creates under ``~/.config/anthropic/``: a browser sign-in bound to a Console
organization and workspace. The ``anthropic`` SDK reads that profile, refreshes its
token and sends it as a bearer credential, so nothing here handles tokens; this
module runs the CLI for the sign-in, checks that a profile is there, and builds
the SDK client arguments the ``claude`` provider uses.

Unlike the ChatGPT sign-in, which draws on a ChatGPT plan, an Anthropic profile
bills the organization it is bound to at API rates. Anthropic publishes no way
for a third-party program to draw on a Claude Pro or Max plan.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable

PROVIDER = "claude"
CLI = "ant"
INSTALL_HINT = ("Install the Anthropic CLI first: `brew install anthropics/tap/ant` "
                "(or `go install github.com/anthropics/anthropic-cli/cmd/ant@latest`).")
LOGIN_HINT = "Not signed in to Anthropic; run `tradingagents login claude`."


class ClaudeAuthError(RuntimeError):
    """Signing in failed, or no sign-in is there; the message says what to do."""


def _profile_args() -> list[str]:
    """``--profile <name>`` when ``ANTHROPIC_PROFILE`` names one, so the CLI and the
    SDK agree on which profile a run uses."""
    profile = os.environ.get("ANTHROPIC_PROFILE")
    return ["--profile", profile] if profile else []


def credentials_file():
    """The SDK's provider for the active profile, with its config loaded, or raise
    ClaudeAuthError when there is no sign-in to read."""
    from anthropic import AnthropicError
    from anthropic.lib.credentials import CredentialsFile

    provider = CredentialsFile()
    try:
        provider.extra_headers()      # loads the profile's config; absent means not signed in
    except AnthropicError as exc:
        raise ClaudeAuthError(f"{LOGIN_HINT} ({exc})") from None
    return provider


def client_kwargs(base_url: str | None = None) -> dict:
    """Keyword arguments that make an ``anthropic.Anthropic`` client send the sign-in:
    the profile's credentials provider, its extra headers (the workspace), and
    its endpoint when the caller names none."""
    provider = credentials_file()
    kwargs = {"credentials": provider, "default_headers": provider.extra_headers()}
    endpoint = base_url or provider.resolved_base_url
    if endpoint:
        kwargs["base_url"] = endpoint
    return kwargs


def signed_in() -> bool:
    try:
        credentials_file()
    except ClaudeAuthError:
        return False
    return True


def signed_in_as() -> str | None:
    """A line naming the sign-in: its profile, organization and workspace, or None."""
    try:
        provider = credentials_file()
    except ClaudeAuthError:
        return None
    config = provider._load_config()
    parts = [f"profile {provider.profile!r}"]
    for key, label in (("organization_id", "organization"), ("workspace_id", "workspace")):
        if config.get(key):
            parts.append(f"{label} {config[key]}")
    return ", ".join(parts)


def check() -> str:
    """Make sure the sign-in works: build a client from it and list one model.
    Returns the sign-in's name; raises ClaudeAuthError with what to do."""
    import anthropic

    who = signed_in_as()
    if who is None:
        raise ClaudeAuthError(LOGIN_HINT)
    try:
        anthropic.Anthropic(**client_kwargs()).models.list(limit=1)
    except anthropic.AuthenticationError as exc:
        raise ClaudeAuthError(f"Anthropic refused the sign-in ({exc.message}); "
                              "run `tradingagents login claude` again.") from None
    except anthropic.APIConnectionError as exc:
        raise ClaudeAuthError(f"Could not reach Anthropic to check the sign-in ({type(exc).__name__}); "
                              "try again.") from None
    except anthropic.APIStatusError as exc:
        raise ClaudeAuthError(f"Anthropic could not check the sign-in ({exc.message}); try again.") from None
    return who


def list_models() -> list[tuple[str, str]]:
    """(name, model ID) for each model the sign-in can use, as Anthropic lists them."""
    import anthropic

    models = anthropic.Anthropic(**client_kwargs()).models.list()
    return [(m.display_name or m.id, m.id) for m in models]


def sign_in(say: Callable[[str], None] = print, run=subprocess.run) -> str:
    """Run ``ant auth login`` and confirm the profile it leaves; returns the sign-in's name.

    The CLI opens the browser and keeps the tokens; this only waits for it.
    """
    cli = shutil.which(CLI)
    if cli is None:
        raise ClaudeAuthError(f"The `{CLI}` command was not found. {INSTALL_HINT}")
    say("Signing in to Anthropic with the Anthropic CLI; a browser window will open.")
    if run([cli, "auth", "login", *_profile_args()]).returncode != 0:
        raise ClaudeAuthError("`ant auth login` did not complete; run `tradingagents login claude` again.")
    return check()


def sign_out(run=subprocess.run) -> str | None:
    """Sign out through the CLI. Returns None when nobody was signed in, "revoked" when
    the CLI signed out, or "kept" when the CLI is not installed to do it."""
    if not signed_in():
        return None
    cli = shutil.which(CLI)
    if cli is None:
        return "kept"
    return "revoked" if run([cli, "auth", "logout", *_profile_args()]).returncode == 0 else "kept"
