import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import APIKeyHeader

from ..application.client_admin import ClientAdministration
from ..domain.clients import Client
from ..domain.documents import safe_file_name
from ..domain.errors import (
    DatabaseUnavailable,
    FileTooLarge,
    NoTextFound,
    ServiceUnavailable,
    UnreadableDocument,
)
from .schemas import (
    AccessRequest,
    ClientEdit,
    ClientView,
    ConnectionRequest,
    NewClient,
    TableView,
)
from .security import MAX_FILE_BYTES, WrongKeyLimit


def admin_router(admin: ClientAdministration, admin_key: str, admin_name: str) -> APIRouter:
    wrong_keys = WrongKeyLimit()

    def admin_only(
        request: Request,
        key: Annotated[str | None, Depends(APIKeyHeader(name="X-Admin-Key", auto_error=False))],
    ) -> None:
        if not admin_key:
            raise HTTPException(503, "No admin key yet. Run: python service.py admin-key")
        wrong_keys.check(request)
        if not hmac.compare_digest((key or "").encode(), admin_key.encode()):
            wrong_keys.record(request)
            raise HTTPException(401, "That is not the admin key.")

    router = APIRouter(
        prefix="/admin/api", dependencies=[Depends(admin_only)], include_in_schema=False
    )
    ChosenClient = Annotated[Client, Depends(lambda client_id: admin.get(client_id))]

    def view(client: Client) -> ClientView:
        return ClientView.of(client, admin.files(client))

    @router.get("/me")
    def me():
        return {"name": admin_name}

    @router.get("/clients")
    def list_clients() -> list[ClientView]:
        return [view(client) for client in admin.all()]

    @router.post("/clients")
    def create_client(body: NewClient) -> ClientView:
        return view(admin.create(body.name))

    @router.patch("/clients/{client_id}")
    def edit_client(body: ClientEdit, client: ChosenClient) -> ClientView:
        changed = admin.edit(
            client,
            name=body.name,
            tagline=body.tagline,
            active=body.active,
            renew_link=body.new_link,
            renew_key=body.new_key,
        )
        return view(changed)

    @router.delete("/clients/{client_id}")
    def delete_client(client: ChosenClient):
        admin.delete(client)
        return {"deleted": True}

    @router.post("/clients/{client_id}/connection")
    def connect(body: ConnectionRequest, client: ChosenClient):
        """Without a database name, reply with the ones to choose from."""
        connection = body.to_domain()
        try:
            if not connection.database:
                return {"choose": admin.database_choices(client, connection)}
            return view(admin.connect(client, connection))
        except DatabaseUnavailable as error:
            # Here the admin's input is wrong. Elsewhere the same error is a 502.
            raise HTTPException(400, str(error)) from error

    @router.delete("/clients/{client_id}/connection")
    def disconnect(client: ChosenClient) -> ClientView:
        return view(admin.disconnect(client))

    @router.get("/clients/{client_id}/tables")
    def show_tables(client: ChosenClient):
        catalog, can_write = admin.tables(client)
        tables = {name: TableView.of(table) for name, table in catalog.items()}
        return {"tables": tables, "can_write": can_write}

    @router.get("/clients/{client_id}/rows")
    def show_rows(table: str, client: ChosenClient, page: int = 0):
        return admin.preview(client, table, page)

    @router.put("/clients/{client_id}/access")
    def allow_columns(body: AccessRequest, client: ChosenClient) -> ClientView:
        return view(admin.allow_columns(client, body.access))

    @router.put("/clients/{client_id}/files/{name}")
    async def add_file(name: str, request: Request, client: ChosenClient) -> ClientView:
        name, content = safe_file_name(name), bytearray()
        async for part in request.stream():
            content += part
            if len(content) > MAX_FILE_BYTES:
                raise FileTooLarge("The file is larger than 20 MB.")
        try:
            await run_in_threadpool(admin.add_file, client, name, bytes(content))
        except NoTextFound as error:
            raise HTTPException(
                400, f"No text found in {name}. A scanned PDF needs OCR first."
            ) from error
        except (UnreadableDocument, ServiceUnavailable) as error:
            raise HTTPException(
                503,
                f"{name} could not be read. Check that the file opens, "
                "and that Ollama and Qdrant are running.",
            ) from error
        return view(client)

    @router.delete("/clients/{client_id}/files/{name}")
    def remove_file(name: str, client: ChosenClient) -> ClientView:
        admin.remove_file(client, name)
        return view(client)

    return router
