#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fallback chain for LLM calls.

When a model hits a quota, rate or budget limit, the call moves to the next
model in the chain instead of silently dropping the agent.

Model names match the defaults in .github/workflows/ta.yml. The chain only
contains the models the workflow already uses; no cheaper model is assumed.
"""
from __future__ import annotations

import re
import sys

# Keyed by provider. The first entry is the default model from ta.yml.
FALLBACK_CHAINS = {
    'anthropic': ['claude-haiku-4-5'],
    'xai': ['grok-4'],
    'google': ['gemini-3-flash-preview'],
    'openai': ['gpt-5-mini'],
}

# HTTP statuses that mean "this model is out of quota / rate limited".
LIMIT_STATUSES = {402, 403, 429}
LIMIT_WORDS = re.compile(r'quota|rate.?limit|limit exceeded|budget|insufficient|too many', re.I)


def is_limit_error(exc: Exception) -> bool:
    text = str(exc)
    match = re.search(r'HTTP (\d{3})', text)
    if match and int(match.group(1)) in LIMIT_STATUSES:
        return True
    return bool(LIMIT_WORDS.search(text))


def chain_for(provider: str, preferred: str | None = None) -> list[str]:
    chain = list(FALLBACK_CHAINS.get(provider, []))
    if preferred and preferred not in chain:
        chain.insert(0, preferred)
    elif preferred and preferred in chain:
        chain = chain[chain.index(preferred):]
    return chain


def call_with_fallback(call_fn, provider, preferred, system_prompt, user_prompt, key, max_tokens=350, log=print):
    """call_fn(provider, model, system_prompt, user_prompt, key, max_tokens) -> str.

    Tries each model in the chain. Returns (text, model_used). Raises the last
    error if every model in the chain failed.
    """
    last_exc = None
    for model in chain_for(provider, preferred):
        try:
            text = call_fn(provider, model, system_prompt, user_prompt, key, max_tokens)
            if model != preferred:
                log(f'[fallback] {provider}: {preferred} -> {model}', file=sys.stderr)
            return text, model
        except Exception as exc:
            last_exc = exc
            if not is_limit_error(exc):
                raise
            log(f'[fallback] {provider}/{model} limit hit: {exc}', file=sys.stderr)
    raise last_exc if last_exc else RuntimeError(f'no models configured for {provider}')
