"""Protection that applies to every request."""

import base64
import hashlib
import logging
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..domain.errors import (
    DatabaseUnavailable,
    FileTooLarge,
    IntraRagError,
    InvalidInput,
    NotFound,
    SecretKeyMismatch,
    ServiceUnavailable,
    TooManyRequests,
)
from ..domain.rate_limit import SlidingWindowLimit

security_log = logging.getLogger("intrarag.security")

MAX_BODY_BYTES = 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024

WRONG_KEYS_PER_MINUTE = 10

_STATUS = {
    InvalidInput: 400,
    SecretKeyMismatch: 400,
    NotFound: 404,
    FileTooLarge: 413,
    TooManyRequests: 429,
    DatabaseUnavailable: 502,
    ServiceUnavailable: 503,
}


def protect(app: FastAPI, allowed_hosts: tuple[str, ...]) -> None:
    app.add_middleware(BodyLimit)
    # Without this, a website could point its own name at 127.0.0.1 and use the
    # visitor's browser to read answers from a service that is not public.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts, www_redirect=False)
    app.middleware("http")(_add_headers)
    app.exception_handler(IntraRagError)(_expected_error)
    app.exception_handler(RequestValidationError)(_invalid_request)


async def _add_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"  # chat links contain a secret
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"  # a deleted link must stop working at once
    return response


async def _expected_error(_: Request, error: IntraRagError) -> JSONResponse:
    status = next((_STATUS[kind] for kind in type(error).__mro__ if kind in _STATUS), 500)
    return JSONResponse({"detail": str(error)}, status)


async def _invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    # FastAPI's own reply repeats what was sent, which can be a password
    problems = [{key: e[key] for key in ("type", "loc", "msg")} for e in error.errors()]
    return JSONResponse({"detail": problems}, 422)


class BodyLimit:
    """Stops reading a request body that is too large.

    FastAPI reads the body before it checks a key, so without a limit anyone
    could fill the memory. Uploads are left to their route, which knows by then
    that the caller is the admin.
    """

    def __init__(self, app: ASGIApp):
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or "/files/" in scope["path"]:
            await self._app(scope, receive, send)
            return
        size = 0

        async def limited_receive() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                raise HTTPException(413, "The request is too large.")
            return message

        await self._app(scope, limited_receive, send)


class WrongKeyLimit:
    """Slows down anyone who keeps guessing keys, by address."""

    def __init__(self) -> None:
        self._limit = SlidingWindowLimit(WRONG_KEYS_PER_MINUTE, seconds=60)

    def check(self, request: Request) -> None:
        if self._limit.is_reached(_address(request)):
            raise TooManyRequests("Too many wrong keys. Try again in a minute.")

    def record(self, request: Request) -> None:
        self._limit.record(_address(request))
        security_log.warning("wrong key address=%s path=%s", _address(request), request.url.path)


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class Page:
    """An HTML file, sent with a policy that lets only its own script run.

    The policy names the script by its hash. Text that somehow got into the page
    as markup could not run, and the file itself needs no change for this.
    """

    def __init__(self, path: Path, may_be_embedded: bool = False):
        self._html = path.read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", self._html, re.DOTALL)
        hashes = (base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() for s in scripts)
        allowed = " ".join(f"'sha256-{value}'" for value in hashes)
        self._policy = (
            f"default-src 'none'; script-src {allowed}; style-src 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'"
        )
        if not may_be_embedded:
            self._policy += "; frame-ancestors 'none'"

    def response(self) -> HTMLResponse:
        return HTMLResponse(self._html, headers={"Content-Security-Policy": self._policy})
