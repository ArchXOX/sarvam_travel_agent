"""Settings, read from environment variables or the .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# Change this whenever the prompts, ranking or scheduler change.
# Saved runs are grouped by it, so versions can be compared.
VERSION = "v3.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    serper_api_key: str = ""
    sarvam_api_key: str = ""
    visitor_salt: str = ""
    allowed_origins: str = "https://sarvamtravelfrontend.bubbleapps.io"
    trips_per_visitor: int = 3
    trips_per_day: int = 30
    voice_per_visitor: int = 40
    voice_per_day: int = 400
    proxy_hops: int = 0
    data_dir: str = "data"
    cache_hours: int = 24


@lru_cache
def get_settings() -> Settings:
    return Settings()
