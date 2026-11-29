import re
from functools import cached_property
from typing import Any

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_anthropic._client_utils import (
    _get_default_async_httpx_client,
    _get_default_httpx_client,
)
from langchain_anthropic.chat_models import _supports_forced_tool_choice

from .base_client import BaseLLMClient, normalize_content
from .validators import validate_model

_DEFAULT_TIMEOUT = 600.0

_PASSTHROUGH_KWARGS = (
    "timeout", "max_retries", "api_key", "max_tokens", "temperature",
    "callbacks", "http_client", "http_async_client", "effort",
)

# Anthropic's extended-thinking ``effort`` parameter is accepted by Opus 4.5+,
# Sonnet 4.6+, and the Claude 5 family (Sonnet 5, Opus 5.5, Fable 5). Sonnet 4.5 and any
# Haiku version 400 with ``"This model does not support the effort parameter"``
# (#831). Versions may be dotted (``opus-4-8``) or single-number (``sonnet-5``,
# ``fable-5``), and a snapshot carries its date (``sonnet-4-20250514``), which is
# not a minor version; the per-family minimum below is forward-compatible.
_EFFORT_EXACT = {
    "claude-mythos-preview",  # non-standard preview name; effort-capable
    "claude-mythos-5",        # Fable 5 twin (Project Glasswing); effort-capable
}
_EFFORT_MODEL = re.compile(r"^claude-(opus|sonnet|fable)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$")
_EFFORT_MIN_VERSION = {"opus": (4, 5), "sonnet": (4, 6), "fable": (5, 0)}


def _supports_effort(model: str) -> bool:
    """Whether Anthropic accepts the ``effort`` parameter for this model."""
    model_lc = model.lower()
    if model_lc in _EFFORT_EXACT:
        return True
    match = _EFFORT_MODEL.match(model_lc)
    if not match:
        return False
    family = match.group(1)
    major = int(match.group(2))
    minor = int(match.group(3)) if match.group(3) else 0
    return (major, minor) >= _EFFORT_MIN_VERSION[family]


class NormalizedChatAnthropic(ChatAnthropic):
    """ChatAnthropic with normalized content output.

    Claude models with extended thinking or tool use return content as a
    list of typed blocks. This normalizes to string for consistent
    downstream handling.
    """

    def invoke(self, input, config=None, **kwargs):
        return normalize_content(super().invoke(input, config, **kwargs))

    def with_structured_output(self, schema, *, method=None, **kwargs):
        # langchain defaults to forced tool calling, which Opus 5.5, Sonnet 5.5
        # and Fable 5.1 reject (as does extended thinking): the tool call then
        # goes unforced and a plain-text answer fails the parse. Claude's
        # native structured output constrains the answer to the schema instead.
        if method is None:
            thinking = self.thinking is not None and self.thinking.get("type") in ("enabled", "adaptive")
            method = "json_schema" if thinking or not _supports_forced_tool_choice(self.model) else "function_calling"
        return super().with_structured_output(schema, method=method, **kwargs)


class SignedInChatAnthropic(NormalizedChatAnthropic):
    """ChatAnthropic that sends the person's Anthropic sign-in, never an API key.

    The SDK clients are built here from the profile ``ant auth login`` left (see
    ``claude_auth``): the SDK refreshes the token and sends it as a bearer
    credential with the OAuth beta header. ``ANTHROPIC_API_KEY`` is not read.
    """

    def _signed_in_params(self) -> dict[str, Any]:
        from .claude_auth import client_kwargs

        params = {k: v for k, v in self._client_params.items() if k != "api_key"}
        signed = client_kwargs(self.anthropic_api_url)
        params["base_url"] = signed["base_url"]
        params["credentials"] = signed["credentials"]
        params["default_headers"] = {**signed["default_headers"], **params["default_headers"]}
        return params

    def _http_params(self, params: dict[str, Any]) -> dict[str, Any]:
        http_params: dict[str, Any] = {"base_url": params["base_url"]}
        if "timeout" in params:
            http_params["timeout"] = params["timeout"]
        if self.anthropic_proxy:
            http_params["anthropic_proxy"] = self.anthropic_proxy
        return http_params

    @cached_property
    def _client(self) -> anthropic.Client:
        params = self._signed_in_params()
        return anthropic.Client(**params, http_client=_get_default_httpx_client(**self._http_params(params)))

    @cached_property
    def _async_client(self) -> anthropic.AsyncClient:
        params = self._signed_in_params()
        return anthropic.AsyncClient(**params,
                                     http_client=_get_default_async_httpx_client(**self._http_params(params)))


class AnthropicClient(BaseLLMClient):
    """Client for Anthropic Claude models.

    ``signed_in`` runs on the person's Anthropic sign-in (the ``claude`` provider)
    instead of ``ANTHROPIC_API_KEY``.
    """

    def __init__(self, model: str, base_url: str | None = None, signed_in: bool = False, **kwargs):
        super().__init__(model, base_url, **kwargs)
        self.signed_in = signed_in

    def get_llm(self) -> Any:
        """Return configured ChatAnthropic instance."""
        self.warn_if_unknown_model()
        llm_kwargs = {"model": self.model}

        if self.base_url:
            llm_kwargs["base_url"] = self.base_url

        for key in _PASSTHROUGH_KWARGS:
            if key not in self.kwargs:
                continue
            if key == "effort" and not _supports_effort(self.model):
                continue
            llm_kwargs[key] = self.kwargs[key]
        # ChatAnthropic hands the SDK ``timeout=None`` when none is given, which
        # disables it: a connection dropped mid-request (a network switch) then
        # waits forever. Keep the SDK's own 10-minute default so it is retried.
        llm_kwargs.setdefault("timeout", _DEFAULT_TIMEOUT)

        if not self.signed_in:
            return NormalizedChatAnthropic(**llm_kwargs)
        if "api_key" in llm_kwargs:
            raise ValueError("Provider 'claude' uses your Anthropic sign-in, not an api_key.")
        from .claude_auth import credentials_file

        profile = credentials_file()  # no sign-in stops the run now, not at its first model call
        # The profile's endpoint fills in when the run names none; ChatAnthropic
        # would otherwise take its own default for api.anthropic.com.
        if "base_url" not in llm_kwargs and profile.resolved_base_url:
            llm_kwargs["base_url"] = profile.resolved_base_url
        return SignedInChatAnthropic(**llm_kwargs)

    def validate_model(self) -> bool:
        """Validate model for Anthropic."""
        return validate_model("anthropic", self.model)
