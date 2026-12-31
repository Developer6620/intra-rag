import secrets
from dataclasses import dataclass, field

from .catalog import ColumnAccess


@dataclass(frozen=True, slots=True)
class DatabaseConnection:
    host: str
    port: int
    user: str
    password: str = field(repr=False)
    database: str

    def same_login(self, other: "DatabaseConnection | None") -> bool:
        return other is not None and (self.host, self.port, self.user) == (
            other.host,
            other.port,
            other.user,
        )

    def same_database(self, other: "DatabaseConnection | None") -> bool:
        return self.same_login(other) and self.database == other.database


def new_link_token() -> str:
    return secrets.token_urlsafe(24)


def new_api_key() -> str:
    return secrets.token_urlsafe(32)


@dataclass(frozen=True, slots=True)
class Client:
    """One company with a chatbot of its own."""

    name: str
    id: str = field(default_factory=lambda: secrets.token_hex(4))
    tagline: str = ""
    active: bool = True
    link_token: str = field(default_factory=new_link_token, repr=False)
    api_key: str = field(default_factory=new_api_key, repr=False)
    connection: DatabaseConnection | None = None
    access: ColumnAccess = field(default_factory=dict)

    @property
    def collection(self) -> str:
        """Where this client's file chunks are stored, apart from everyone else's."""
        return f"client_{self.id}"
