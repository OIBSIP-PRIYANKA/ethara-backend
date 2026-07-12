from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ directory, so the default SQLite file is stable regardless of CWD.
BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = f"sqlite:///{(BACKEND_DIR / 'ethara.db').as_posix()}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    database_url: str = DEFAULT_DB
    gemini_api_key: str = ""
    ai_model: str = "gemini-2.5-flash"
    cors_origins: str = "*"


settings = Settings()
