from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RATINGS_", extra="ignore")

    database_url: str = "postgresql://ratings:ratings@localhost:5432/ratings"
    # Where the legacy Perl service answers (used by the shadow comparator).
    legacy_url: str = "http://localhost:3000"
    # Feature flag: the recalculation also writes legacy_ratings, so readers of
    # the old table keep working after the legacy job is switched off.
    dual_write: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
