import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from ..domain.clients import DatabaseConnection

PROJECT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT / ".env"


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything that can be set from outside. The names match .env.example."""

    admin_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    admin_name: str
    ollama_url: str
    qdrant_url: str
    chat_model: str
    # Files and questions must use the same embedding model. After changing it,
    # delete the collections in Qdrant and add every file again.
    embed_model: str
    collection: str
    service_host: str
    service_port: int
    allowed_hosts: tuple[str, ...]
    # The database behind the local chat page and the command line. None until
    # DB_PASSWORD is set, because a password has no safe default.
    local_database: DatabaseConnection | None
    watch_by_polling: bool
    ui_folder: Path = PROJECT / "ui"
    data_folder: Path = PROJECT / "data"
    uploads_folder: Path = PROJECT / "uploads"

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(ENV_FILE)
        return cls.from_env(os.environ)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        password = env.get("DB_PASSWORD")
        hosts = env.get("ALLOWED_HOSTS") or "localhost,127.0.0.1"
        return cls(
            admin_key=env.get("ADMIN_KEY", ""),
            secret_key=env.get("SECRET_KEY", ""),
            admin_name=env.get("ADMIN_NAME", "").strip() or "Mahmood Ali",
            ollama_url=env.get("OLLAMA_URL", "http://localhost:11434"),
            qdrant_url=env.get("QDRANT_URL", "http://localhost:6333"),
            chat_model=env.get("CHAT_MODEL", "gemma4:e2b"),
            embed_model=env.get("EMBED_MODEL", "nomic-embed-text"),
            collection=env.get("COLLECTION", "intrarag_documents"),
            service_host=env.get("SERVICE_HOST", "127.0.0.1"),
            service_port=int(env.get("SERVICE_PORT", "8001")),
            allowed_hosts=tuple(host.strip() for host in hosts.split(",") if host.strip()),
            local_database=DatabaseConnection(
                host=env.get("DB_HOST", "127.0.0.1"),
                port=int(env.get("DB_PORT", "3306")),
                user=env.get("DB_USER", "chatbot_ro"),
                password=password,
                database=env.get("DB_NAME", "rag_company"),
            )
            if password
            else None,
            watch_by_polling=env.get("WATCH_POLLING") == "1",
        )
