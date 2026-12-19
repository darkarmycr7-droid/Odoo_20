import json
import logging

from odoo import api, models

from ..tools.intent import json_schema
from .afkary_ai_provider import ProviderError

try:
    import anthropic
except ImportError:
    anthropic = None

_logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
TIMEOUT = 15  # seconds; past that, the visitor gets the keyword search
MAX_TOKENS = 4000
# Models that can hand a declined request over to another model by themselves.
FALLBACK_MODELS = ("claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2")
NO_EFFORT_MODELS = ("claude-haiku-4", "claude-sonnet-4-5")


class AfkaryAiProvider(models.AbstractModel):
    _inherit = "afkary.ai.provider"

    @api.model
    def _get_providers(self):
        return [*super()._get_providers(), ("claude", self.env._("Claude (Anthropic)"))]

    @api.model
    def _interpret_claude(self, website, message, context, instructions):
        if not anthropic:
            raise ProviderError("The Python package 'anthropic' is not installed", pause=600)
        website = website.sudo()
        model = (website.afk_ai_model or "").strip() or DEFAULT_MODEL
        client = anthropic.Anthropic(api_key=website.afk_ai_api_key, timeout=TIMEOUT, max_retries=0)
        output = {"format": {"type": "json_schema", "schema": json_schema()}}
        if not model.startswith(NO_EFFORT_MODELS):
            output["effort"] = "low"  # a short extraction: quick and cheap
        params = {
            "model": model,
            "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": self._user_content(message, context)}],
            "output_config": output,
        }
        try:
            if model.startswith(FALLBACK_MODELS):
                response = client.beta.messages.create(
                    **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            else:
                response = client.messages.create(**params)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise ProviderError(f"The API key was refused: {error}", pause=600) from error
        except anthropic.NotFoundError as error:
            raise ProviderError(f"Unknown model {model!r}: {error}", pause=600) from error
        except anthropic.RateLimitError as error:
            raise ProviderError(f"Too many requests: {error}", pause=60) from error
        except anthropic.BadRequestError as error:
            raise ProviderError(f"Request refused: {error}", pause=60) from error
        except anthropic.APIError as error:  # server errors, network, timeout
            raise ProviderError(f"Claude is unreachable: {error}", pause=60) from error

        if response.stop_reason in ("refusal", "max_tokens"):
            raise ProviderError(f"No answer ({response.stop_reason})", pause=0)
        text = next((block.text for block in response.content if block.type == "text"), "")
        _logger.info(
            "AI product finder: %s, %s tokens in (%s cached), %s out", model, response.usage.input_tokens,
            response.usage.cache_read_input_tokens or 0, response.usage.output_tokens)
        try:
            return json.loads(text)
        except ValueError as error:
            raise ProviderError("The answer is not valid JSON", pause=0) from error
