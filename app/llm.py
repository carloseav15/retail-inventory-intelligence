"""The only file that knows about the model providers.

To add another one, write a class with the same `chat` method and register it in `connect`.
"""

import logging
from typing import TYPE_CHECKING, Protocol

from app.config import Settings

if TYPE_CHECKING:
    from groq import Groq

logger = logging.getLogger(__name__)


class ModelUnavailable(Exception):
    """The model provider could not be reached or rejected the request."""


class QuotaUsedUp(ModelUnavailable):
    """The provider's usage quota has run out for now."""


class ChatModel(Protocol):
    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Return the assistant message: text in `content` or requests in `tool_calls`."""
        ...


class GroqModel:
    def __init__(self, settings: Settings) -> None:
        from groq import Groq

        self._client = Groq(
            api_key=settings.groq_api_key.get_secret_value(), timeout=15, max_retries=0
        )
        models = [settings.groq_model_id, settings.groq_fallback_model_id]
        self._model_ids = [model for model in models if model]

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Ask the main model, and the fallback model if that fails."""
        from groq import GroqError, RateLimitError

        *first, last = self._model_ids
        for model_id in first:
            try:
                # No retries here: the fallback answers sooner than waiting for quota.
                return self._complete(
                    self._client.with_options(max_retries=0), model_id, messages, tools
                )
            except GroqError as error:
                logger.warning(
                    "%s failed (%s), trying the next model", model_id, type(error)
                )
        try:
            return self._complete(self._client, last, messages, tools)
        except RateLimitError as error:
            logger.warning("The Groq quota is used up")
            raise QuotaUsedUp from error
        except GroqError as error:
            logger.warning("The Groq chat request failed")
            raise ModelUnavailable from error

    @staticmethod
    def _complete(
        client: "Groq", model_id: str, messages: list[dict], tools: list[dict]
    ) -> dict:
        response = client.chat.completions.create(
            model=model_id,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            temperature=0,
            max_completion_tokens=1500,
        )
        return response.choices[0].message.model_dump(exclude_none=True)


class WatsonxModel:
    def __init__(self, settings: Settings) -> None:
        # Imported here because the SDK is slow to load and only this class needs it.
        # Install it with `uv sync --extra watsonx`.
        from ibm_watsonx_ai import Credentials
        from ibm_watsonx_ai.foundation_models import ModelInference

        try:
            self._model = ModelInference(
                model_id=settings.watsonx_model_id,
                credentials=Credentials(
                    url=settings.watsonx_url,
                    api_key=settings.watsonx_api_key.get_secret_value(),
                ),
                project_id=settings.watsonx_project_id,
                params={"temperature": 0, "max_tokens": 800},
            )
        except Exception as error:  # the SDK raises many unrelated types
            logger.warning("Could not connect to watsonx")
            raise ModelUnavailable from error

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        try:
            response = self._model.chat(
                messages=messages, tools=tools, tool_choice_option="auto"
            )
            return response["choices"][0]["message"]
        except Exception as error:
            logger.warning("The watsonx chat request failed")
            raise ModelUnavailable from error


def connect(settings: Settings) -> ChatModel:
    providers = {"groq": GroqModel, "watsonx": WatsonxModel}
    return providers[settings.llm_provider](settings)
