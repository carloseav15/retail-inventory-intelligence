"""Settings, read from environment variables or a local .env file."""

from typing import Literal

from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: Literal["groq", "watsonx"] = "groq"
    groq_api_key: SecretStr = SecretStr("")
    groq_model_id: str = "openai/gpt-oss-120b"
    # Used when the main model fails or has no quota left. Leave empty to turn it off.
    groq_fallback_model_id: str = "openai/gpt-oss-20b"
    watsonx_api_key: SecretStr = SecretStr("")
    watsonx_project_id: str = ""
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"
    watsonx_model_id: str = "ibm/granite-4-h-small"
    rii_agent_mode: Literal["local", "model"] = "local"

    questions_per_visitor_hour: PositiveInt = 15
    questions_per_day: PositiveInt = 60

    @property
    def missing_credentials(self) -> list[str]:
        """Names of the variables the chosen provider still needs."""
        required = {
            "groq": {"GROQ_API_KEY": self.groq_api_key.get_secret_value()},
            "watsonx": {
                "WATSONX_API_KEY": self.watsonx_api_key.get_secret_value(),
                "WATSONX_PROJECT_ID": self.watsonx_project_id,
            },
        }[self.llm_provider]
        return [name for name, value in required.items() if not value]
