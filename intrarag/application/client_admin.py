"""What the admin can do with clients in the dashboard."""

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace

from ..domain.catalog import Catalog, PreviewPage, existing_columns
from ..domain.clients import Client, DatabaseConnection, new_api_key, new_link_token
from ..domain.documents import StoredFile, safe_file_name
from ..domain.errors import InvalidInput, NotFound
from .documents import DocumentIndex
from .ports import ClientFiles, ClientRepository, DatabaseGateway, DatabaseSession

# Who did what is recorded by client id. Names, keys and logins stay out.
security_log = logging.getLogger("intrarag.security")


class ClientAdministration:
    def __init__(
        self,
        clients: ClientRepository,
        files: ClientFiles,
        documents: DocumentIndex,
        databases: DatabaseGateway,
    ):
        self._clients = clients
        self._files = files
        self._documents = documents
        self._databases = databases

    # Clients

    def all(self) -> list[Client]:
        return self._clients.all()

    def get(self, client_id: str) -> Client:
        client = self._clients.get(client_id)
        if client is None:
            raise NotFound("That client no longer exists.")
        return client

    def create(self, name: str) -> Client:
        client = Client(name=name.strip())
        self._clients.add(client)
        security_log.info("client created id=%s", client.id)
        return client

    def edit(
        self,
        client: Client,
        *,
        name: str | None = None,
        tagline: str | None = None,
        active: bool | None = None,
        renew_link: bool = False,
        renew_key: bool = False,
    ) -> Client:
        """Change what is given and leave the rest."""
        changes = {}
        if name is not None:
            changes["name"] = name.strip()
        if tagline is not None:
            changes["tagline"] = tagline.strip()
        if active is not None:
            changes["active"] = active
        if renew_link:
            changes["link_token"] = new_link_token()
        if renew_key:
            changes["api_key"] = new_api_key()
        return self._change(client, **changes)

    def delete(self, client: Client) -> None:
        self._documents.drop(client.collection)
        self._clients.delete(client.id)
        self._files.remove_all(client.id)
        security_log.info("client deleted id=%s", client.id)

    def _change(self, client: Client, **changes) -> Client:
        changed = self._clients.update(client.id, lambda current: replace(current, **changes))
        security_log.info("client changed id=%s fields=%s", client.id, ",".join(sorted(changes)))
        return changed

    # Their database

    def database_choices(self, client: Client, login: DatabaseConnection) -> list[str]:
        return self._databases.database_names(self._with_saved_password(client, login))

    def connect(self, client: Client, connection: DatabaseConnection) -> Client:
        """Save the connection once it has been shown to work."""
        connection = self._with_saved_password(client, connection)
        with self._databases.open(connection):
            pass
        # A different database starts with nothing allowed
        same = connection.same_database(client.connection)
        access = client.access if same else {}
        return self._change(client, connection=connection, access=access)

    def disconnect(self, client: Client) -> Client:
        return self._change(client, connection=None, access={})

    def tables(self, client: Client) -> tuple[Catalog, bool]:
        """Return the tables, and whether the login could change them."""
        with self._session(client) as session:
            return session.catalog(), session.can_write()

    def preview(self, client: Client, table: str, page: int) -> PreviewPage:
        with self._session(client) as session:
            if table not in session.catalog():
                raise NotFound("That table no longer exists.")
            return session.preview(table, max(page, 0))

    def allow_columns(self, client: Client, requested: Mapping[str, list[str]]) -> Client:
        with self._session(client) as session:
            access = existing_columns(session.catalog(), requested)
        return self._change(client, access=access)

    @contextmanager
    def _session(self, client: Client) -> Iterator[DatabaseSession]:
        if client.connection is None:
            raise InvalidInput("No database is connected yet.")
        with self._databases.open(client.connection) as session:
            yield session

    @staticmethod
    def _with_saved_password(client: Client, new: DatabaseConnection) -> DatabaseConnection:
        # An empty password while editing means "keep the saved one". Only for the
        # same login, so a saved password is never sent to a different server.
        if not new.password and new.same_login(client.connection):
            return replace(new, password=client.connection.password)
        return new

    # Their files

    def files(self, client: Client) -> list[StoredFile]:
        return self._files.names_and_sizes(client.id)

    def add_file(self, client: Client, name: str, content: bytes) -> None:
        name = safe_file_name(name)
        with self._files.incoming(client.id, name, content) as path:
            self._documents.add(client.collection, path)
        security_log.info("file added client=%s bytes=%d", client.id, len(content))

    def remove_file(self, client: Client, name: str) -> None:
        name = safe_file_name(name)
        self._documents.remove(client.collection, name)
        self._files.remove(client.id, name)
        security_log.info("file removed client=%s", client.id)
