from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_path: Path = Path("data/runtime/knowledge.db")
    documents_path: Path = Path("data/documents/sample_docs")
    api_key_hashes_json: dict[str, str] = Field(default_factory=dict)
    embedding_model: str = "hashing"
    rerank_model: str = "lexical"
    relevance_threshold: float = 0.25
    audit_log_queries: bool = True
    retrieval_candidates: int = 20
    retrieval_limit: int = 10

    @field_validator("api_key_hashes_json", mode="before")
    @classmethod
    def parse_key_map(cls, value: object) -> object:
        if isinstance(value, str):
            import json

            return json.loads(value)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
