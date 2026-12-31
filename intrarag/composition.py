"""Puts the parts together. The only module that knows every layer."""

import logging
from functools import cached_property

from fastapi import FastAPI
from qdrant_client import QdrantClient

from .application.answering import KnowledgeScope, QuestionAnswerer
from .application.client_admin import ClientAdministration
from .application.client_chat import ClientChat
from .application.documents import DocumentIndex
from .application.folder_sync import FolderSync
from .infrastructure.client_storage import ClientFolders, JsonClientRepository, SecretBox
from .infrastructure.mysql import MySqlGateway
from .infrastructure.ollama import Ollama
from .infrastructure.qdrant import QdrantPassageStore
from .infrastructure.settings import Settings
from .infrastructure.sql_guard import SqlGlotGuard
from .infrastructure.text_extraction import FileTextExtractor
from .web.admin_routes import admin_router
from .web.apps import local_app, service_app
from .web.chat_routes import chat_router
from .web.security import Page


class Container:
    """Builds each part once, when it is first needed."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.databases = MySqlGateway()

    @cached_property
    def ollama(self) -> Ollama:
        s = self.settings
        return Ollama(s.ollama_url, s.chat_model, s.embed_model)

    @cached_property
    def store(self) -> QdrantPassageStore:
        # The version check would call Qdrant here, before anything needs it
        return QdrantPassageStore(QdrantClient(self.settings.qdrant_url, check_compatibility=False))

    @cached_property
    def documents(self) -> DocumentIndex:
        return DocumentIndex(FileTextExtractor(), self.ollama, self.store)

    @cached_property
    def answerer(self) -> QuestionAnswerer:
        return QuestionAnswerer(self.documents, self.ollama, self.databases, SqlGlotGuard())

    @cached_property
    def local_scope(self) -> KnowledgeScope:
        return KnowledgeScope(self.settings.collection, self.settings.local_database)

    @cached_property
    def folder_sync(self) -> FolderSync:
        s = self.settings
        return FolderSync(s.uploads_folder, s.collection, self.documents, self.store)

    def service(self) -> FastAPI:
        s = self.settings
        clients = JsonClientRepository(s.data_folder, SecretBox(s.secret_key))
        files = ClientFolders(s.data_folder)
        admin = ClientAdministration(clients, files, self.documents, self.databases)
        chat_page = Page(s.ui_folder / "chat.html", may_be_embedded=True)

        app = service_app(s.ui_folder, s.allowed_hosts)
        app.include_router(admin_router(admin, s.admin_key, s.admin_name))
        app.include_router(
            chat_router(ClientChat(clients, self.answerer), chat_page, self.ollama.is_online)
        )
        return app

    def local_chat(self) -> FastAPI:
        s = self.settings
        return local_app(s.ui_folder, s.allowed_hosts, self.answerer, self.local_scope)


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # otherwise a line per Qdrant call


def service() -> FastAPI:
    """For a web server that starts the application itself, as Docker does."""
    configure_logging()
    return Container(Settings.load()).service()
