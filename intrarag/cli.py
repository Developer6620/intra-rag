import argparse
import secrets
import sys
from pathlib import Path

import uvicorn
from cryptography.fernet import Fernet
from dotenv import set_key

from .application.answering import KnowledgeScope
from .composition import Container, configure_logging
from .domain.documents import is_supported
from .domain.errors import DatabaseUnavailable, IntraRagError, PassageStoreUnavailable
from .infrastructure.folder_watcher import watch
from .infrastructure.settings import ENV_FILE, Settings

_SEARCH_RESULTS = 3
_SEARCH_PREVIEW = 400
_NO_DATABASE = "Set DB_PASSWORD in .env first. See .env.example."


def main() -> None:
    configure_logging()
    arguments = _parser().parse_args()
    container = Container(Settings.load())
    try:
        arguments.run(container, arguments)
    except KeyboardInterrupt:
        print("Stopped.")
    except IntraRagError as error:
        sys.exit(f"{error}\nRun: python service.py check")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="service.py", description="IntraRAG chatbot")
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, run, help: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help)
        sub.set_defaults(run=run)
        return sub

    command("admin-key", make_admin_key, "create your dashboard key, or replace it")
    command("serve", serve, "start the dashboard and the client chatbots")
    command("check", check, "see whether Ollama, Qdrant and MySQL are ready")
    command("local-chat", local_chat, "start the chat page for this computer only")
    command("watch", watch_uploads, "keep the uploads folder searchable")
    ask_command = command("ask", ask, "ask one question")
    ask_command.add_argument("question")
    ask_command.add_argument("--files-only", action="store_true", help="leave the database out")
    command("ingest", ingest, "store one file").add_argument("file", type=Path)
    command("search", search, "show the closest passages").add_argument("question")
    return parser


def make_admin_key(container: Container, _: argparse.Namespace) -> None:
    ENV_FILE.touch(mode=0o600)
    key = secrets.token_urlsafe(24)
    set_key(ENV_FILE, "ADMIN_KEY", key)
    if not container.settings.secret_key:
        # Never replaced: everything saved so far is encrypted with it
        set_key(ENV_FILE, "SECRET_KEY", Fernet.generate_key().decode())
    print(
        f"Your admin key:\n\n  {key}\n\nIt is saved in .env. Do not share it.\n"
        "If the service is running, restart it."
    )


def serve(container: Container, _: argparse.Namespace) -> None:
    s = container.settings
    if not s.admin_key or not s.secret_key:
        sys.exit("First run: python service.py admin-key")
    print(f"Dashboard: http://localhost:{s.service_port}/admin")
    _run(container.service(), s.service_host, s.service_port)


def local_chat(container: Container, _: argparse.Namespace) -> None:
    if container.settings.local_database is None:
        sys.exit(_NO_DATABASE)
    _run(container.local_chat(), "127.0.0.1", 8000)  # it has no login, so never wider


def _run(app, host: str, port: int) -> None:
    # Access logs stay off, because the chat links in them are secret
    uvicorn.run(app, host=host, port=port, access_log=False, server_header=False)


def check(container: Container, _: argparse.Namespace) -> None:
    try:
        missing = container.ollama.missing_models()
        print("OK       Ollama is running")
        for model in (container.settings.embed_model, container.settings.chat_model):
            fix = f"MISSING  run: ollama pull {model}"
            print(fix if model in missing else f"OK       {model}")
    except IntraRagError:
        print("MISSING  Ollama is not reachable. Open the Ollama app.")
    try:
        container.store.has(container.settings.collection)
        print("OK       Qdrant is running")
    except PassageStoreUnavailable:
        print("MISSING  Qdrant is not reachable. Start its Docker container.")
    if container.settings.local_database is None:
        print(f"MISSING  {_NO_DATABASE}")
        return
    try:
        with container.databases.open(container.settings.local_database) as session:
            print(f"OK       MySQL is running. Tables: {', '.join(session.catalog())}")
    except DatabaseUnavailable as error:
        print(f"MISSING  {error} Is MySQL running in XAMPP?")


def ask(container: Container, arguments: argparse.Namespace) -> None:
    scope = container.local_scope
    if arguments.files_only:
        scope = KnowledgeScope(scope.collection)
    elif scope.connection is None:
        sys.exit(_NO_DATABASE)
    print("Thinking... this can take a few minutes on a laptop.")
    answer = container.answerer.answer(arguments.question, scope)
    print(f"\n{answer.text}\n\nSource: {answer.source}")
    if answer.result:
        print(f"SQL:    {answer.result.sql}\nRows:   {len(answer.result.rows)}")
    for passage in answer.passages:
        print(f"  {passage.score:.2f}  {passage.file}, page {passage.page}")


def ingest(container: Container, arguments: argparse.Namespace) -> None:
    path: Path = arguments.file
    if not path.is_file():
        sys.exit(f"File not found: {path}")
    if not is_supported(path.name):
        sys.exit(f"Unsupported file type: {path.suffix}. Use .pdf, .txt or .md")
    count = container.documents.add(container.settings.collection, path)
    print(f"Stored {count} chunks from {path.name}")


def search(container: Container, arguments: argparse.Namespace) -> None:
    passages = container.documents.closest(
        container.settings.collection, arguments.question, _SEARCH_RESULTS
    )
    if not passages:
        sys.exit("Nothing stored yet. Run ingest first.")
    for p in passages:
        print(f"\n{p.score:.2f}  {p.file}, page {p.page}\n{p.text[:_SEARCH_PREVIEW]}")


def watch_uploads(container: Container, _: argparse.Namespace) -> None:
    print(f"Watching {container.settings.uploads_folder}\nPress Ctrl + C to stop.\n")
    watch(container.folder_sync, container.settings.watch_by_polling, print)
