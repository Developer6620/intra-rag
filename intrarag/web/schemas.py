"""The JSON that comes in and goes out."""

from typing import Annotated

from pydantic import BaseModel, Field

from ..domain.answers import Answer, Source
from ..domain.catalog import Table
from ..domain.clients import Client, DatabaseConnection
from ..domain.documents import StoredFile

ClientName = Annotated[str, Field(min_length=1, max_length=60, pattern=r"\S")]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatReply(BaseModel):
    """Other systems depend on these fields, so none may be renamed or removed."""

    answer: str
    source: Source
    files: list[str]

    @classmethod
    def of(cls, answer: Answer) -> "ChatReply":
        # The SQL and the rows stay here. Clients only get the answer.
        files = sorted({passage.file for passage in answer.passages})
        return cls(answer=answer.text, source=answer.source, files=files)


class NewClient(BaseModel):
    name: ClientName


class ClientEdit(BaseModel):
    name: ClientName | None = None
    tagline: str | None = Field(None, max_length=80)
    active: bool | None = None
    new_link: bool = False
    new_key: bool = False


class ConnectionRequest(BaseModel):
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(3306, ge=1, le=65535)
    user: str = Field(min_length=1, max_length=128)
    password: str = Field("", max_length=512, repr=False)
    database: str = Field("", max_length=64)

    def to_domain(self) -> DatabaseConnection:
        return DatabaseConnection(**self.model_dump())


class AccessRequest(BaseModel):
    access: dict[str, list[str]]


class ConnectionView(BaseModel):
    """A saved connection without its password."""

    host: str
    port: int
    user: str
    database: str


class FileView(BaseModel):
    name: str
    bytes: int


class ClientView(BaseModel):
    id: str
    name: str
    tagline: str
    active: bool
    link_token: str
    api_key: str
    connection: ConnectionView | None
    access: dict[str, tuple[str, ...]]
    files: list[FileView]

    @classmethod
    def of(cls, client: Client, files: list[StoredFile]) -> "ClientView":
        return cls.model_validate(
            {
                "id": client.id,
                "name": client.name,
                "tagline": client.tagline,
                "active": client.active,
                "link_token": client.link_token,
                "api_key": client.api_key,
                "connection": client.connection,
                "access": client.access,
                "files": files,
            },
            from_attributes=True,
        )


class ColumnView(BaseModel):
    name: str
    type: str
    comment: str
    refers_to: tuple[str, str] | None
    private: bool


class TableView(BaseModel):
    comment: str
    rows: int | None
    columns: list[ColumnView]

    @classmethod
    def of(cls, table: Table) -> "TableView":
        columns = [
            ColumnView(
                name=column.name,
                type=column.type,
                comment=column.comment,
                refers_to=column.refers_to and (column.refers_to.table, column.refers_to.column),
                private=table.looks_private(column),
            )
            for column in table.columns
        ]
        return cls(comment=table.comment, rows=table.approximate_rows, columns=columns)
