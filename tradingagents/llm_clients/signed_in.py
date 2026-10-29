"""The providers a person signs in to rather than keys: a ChatGPT plan, and an
Anthropic sign-in. The CLI offers them under "Subscription" and checks each
sign-in before a run."""

from .claude_auth import PROVIDER as CLAUDE
from .openai_client import SIGNED_IN_PROVIDERS as _OPENAI_SIGNED_IN

SIGNED_IN_PROVIDERS = (*_OPENAI_SIGNED_IN, CLAUDE)
