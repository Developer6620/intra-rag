"""The two web applications: the service for clients, and the local chat page."""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from ..application.answering import KnowledgeScope, QuestionAnswerer
from ..domain.answers import Answer
from ..domain.errors import DatabaseUnavailable
from .chat_routes import nothing_internal
from .schemas import ChatRequest
from .security import Page, protect


def service_app(ui: Path, allowed_hosts: tuple[str, ...]) -> FastAPI:
    """The service without its admin and chat routes, which need the use cases."""
    app = FastAPI(title="RAG Chatbot Service", version="2.0.0")
    protect(app, allowed_hosts)
    admin_page = Page(ui / "admin.html")

    @app.get("/health")
    def health():
        """Is the service itself running?"""
        return {"status": "ok"}

    @app.get("/admin", include_in_schema=False)
    def show_admin() -> HTMLResponse:
        return admin_page.response()

    @app.get("/assets/{name}", include_in_schema=False)
    def show_picture(name: Literal["robot.webp", "logo.webp", "icon.png"]) -> FileResponse:
        return FileResponse(ui / name)

    return app


def local_app(
    ui: Path, allowed_hosts: tuple[str, ...], answerer: QuestionAnswerer, scope: KnowledgeScope
) -> FastAPI:
    """A chat page without a login, for this computer only. It also shows the SQL."""
    app = FastAPI(title="RAG Chatbot")
    protect(app, allowed_hosts)
    chat_page = Page(ui / "index.html")

    @app.get("/", include_in_schema=False)
    def show_chat() -> HTMLResponse:
        return chat_page.response()

    @app.post("/chat")
    def chat(body: ChatRequest):
        """Answer one question from the files, the database, or both."""
        with nothing_internal("Ollama or Qdrant is not responding."):
            try:
                return _with_evidence(answerer.answer(body.message, scope))
            except DatabaseUnavailable as error:
                raise HTTPException(503, "The company database is not responding.") from error

    return app


def _with_evidence(answer: Answer) -> dict:
    return {
        "answer": answer.text,
        "route": answer.source,
        "sql": answer.result.sql if answer.result else None,
        "rows": answer.result.rows if answer.result else [],
        "chunks_read": [
            {"file": p.file, "page": p.page, "score": p.score} for p in answer.passages
        ],
    }
