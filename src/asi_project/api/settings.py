from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PersistenceMode = Literal["sql", "disabled"]

DEFAULT_MODEL_PATH = Path("data/06_models/model_package")
DEFAULT_DATABASE_URL = "sqlite:///./data/predictions.db"


class ApiSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_key: str = Field(default="", repr=False)
    model_path: Path = Field(default=DEFAULT_MODEL_PATH)
    persistence_mode: PersistenceMode = "sql"
    database_url: str = Field(default=DEFAULT_DATABASE_URL, repr=False)

    @field_validator("persistence_mode", mode="before")
    @classmethod
    def _normalize_persistence_mode(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("model_path", mode="before")
    @classmethod
    def _validate_non_empty_model_path(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("MODEL_PATH nie może być pusty.")
            return stripped
        return value

    @model_validator(mode="after")
    def _validate_persistence_database_url(self) -> "ApiSettings":
        if self.persistence_mode == "sql" and not self.database_url.strip():
            raise ValueError("DATABASE_URL jest wymagany w trybie PERSISTENCE_MODE=sql.")
        return self


def get_settings() -> ApiSettings:
    return ApiSettings()
