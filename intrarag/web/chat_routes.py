"""The chat page behind a client's link, and the same chatbot for their backend."""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import APIKeyHeader

from ..application.client_chat import ClientChat
from ..domain.clients import Client
from ..domain.errors import IntraRagError, NotFound, TooManyRequests
from .schemas import ChatReply, ChatRequest
from .security import Page, WrongKeyLimit

log = logging.getLogger(__name__)


@contextmanager
def nothing_internal(unavailable: str) -> Iterator[None]:
    """Turn any failure into one general message, for callers who are not the admin."""
    try:
        yield
    except (NotFound, TooManyRequests, HTTPException):
        raise
    except IntraRagError as error:
        log.error("%s: %s", type(error).__name__, error)
        raise HTTPException(503, unavailable) from error
    except Exception as error:
        log.exception("Unexpected error while answering")
        raise HTTPException(503, unavailable) from error


_UNAVAILABLE = "The assistant is not available right now."


def chat_router(chat: ClientChat, page: Page, model_is_online: Callable[[], bool]) -> APIRouter:
    router = APIRouter()
    wrong_keys = WrongKeyLimit()

    def client_from_link(token: str) -> Client:
        with nothing_internal(_UNAVAILABLE):
            return chat.client_with_link(token)

    def client_from_key(
        request: Request,
        key: Annotated[str | None, Depends(APIKeyHeader(name="X-API-Key", auto_error=False))],
    ) -> Client:
        with nothing_internal(_UNAVAILABLE):
            wrong_keys.check(request)
            client = chat.client_with_key(key or "")
        if client is None:
            wrong_keys.record(request)
            raise HTTPException(401, "Missing or wrong API key.")
        return client

    LinkedClient = Annotated[Client, Depends(client_from_link)]
    KeyedClient = Annotated[Client, Depends(client_from_key)]

    def reply(client: Client, body: ChatRequest) -> ChatReply:
        with nothing_internal(_UNAVAILABLE):
            return ChatReply.of(chat.ask(client, body.message))

    @router.get("/c/{token}", include_in_schema=False)
    def show_page(client: LinkedClient) -> HTMLResponse:
        return page.response()

    @router.get("/c/{token}/info", include_in_schema=False)
    def show_info(client: LinkedClient):
        return {"name": client.name, "tagline": client.tagline, "online": model_is_online()}

    @router.post("/c/{token}/chat", include_in_schema=False)
    def chat_from_link(body: ChatRequest, client: LinkedClient) -> ChatReply:
        return reply(client, body)

    @router.post("/v1/chat")
    def chat_from_backend(body: ChatRequest, client: KeyedClient) -> ChatReply:
        """Answer one question for the client that owns the key."""
        return reply(client, body)

    return router
