"""Application settings, read from the environment or a local `.env` file."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings. Field names match the environment variable names."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: SecretStr
    DB_POOL_SIZE: int = 5

    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: SecretStr | None = None
    QDRANT_COLLECTION: str = "vibe-context"
    QDRANT_TIMEOUT_SECONDS: int = 10

    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_CACHE_DIR: str | None = None
    EMBEDDING_THREADS: int | None = None

    INDEX_POLL_SECONDS: float = 2.0
    INDEX_IN_SERVER: bool = True

    MCP_ALLOWED_HOSTS: str = "localhost,127.0.0.1"

    @property
    def allowed_hosts(self) -> list[str]:
        """Host names this server answers to, each with and without a port."""
        names = [name.strip() for name in self.MCP_ALLOWED_HOSTS.split(",") if name.strip()]

        return [entry for name in names for entry in (name, f"{name}:*")]


@lru_cache
def get_settings() -> Settings:
    """Return the settings, loaded once per process."""
    return Settings()
