"""Runtime configuration. Every value can be overridden through environment variables or `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_prefix="FI_", extra="ignore")

    profile: Literal["lite", "full"] = "lite"
    env: Literal["dev", "test", "prod"] = "dev"

    data_dir: Path = REPO_ROOT / "data" / "runtime"
    database_url: str = ""

    # full-profile services (docker-compose.yml)
    qdrant_url: str = "http://localhost:6333"
    opensearch_url: str = "http://localhost:9200"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "change-me-neo4j"
    redis_url: str = "redis://localhost:6379/0"

    # auth
    jwt_secret: str = "dev-only-secret-change-me-in-env-file-32b"
    jwt_ttl_minutes: int = 12 * 60
    demo_password: str = "failureintel-demo"

    # LLM: offline is the default and needs no key or local model.
    llm_provider: Literal["offline", "openai_compatible", "groq", "gemini"] = "offline"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    # retrieval models
    embedding_backend: Literal["fastembed", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_backend: Literal["fastembed", "lexical"] = "fastembed"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path = REPO_ROOT / "data" / "models"
    retrieval_weights: Path = REPO_ROOT / "config" / "retrieval" / "weights.yaml"

    # uploads
    max_upload_mb: int = 20
    max_pdf_pages: int = 200

    mlflow_tracking_uri: str = ""
    seed: int = 20260101

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'failureintel.db').as_posix()}"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "indexes"

    @property
    def object_dir(self) -> Path:
        return self.data_dir / "objects"

    @property
    def sensor_dir(self) -> Path:
        return self.data_dir / "sensors"

    @property
    def mlflow_uri(self) -> str:
        return self.mlflow_tracking_uri or f"sqlite:///{(self.data_dir / 'mlflow.db').as_posix()}"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.index_dir, self.object_dir, self.sensor_dir, self.model_cache_dir):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
