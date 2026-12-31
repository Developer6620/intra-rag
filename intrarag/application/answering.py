import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from ..domain.answers import Answer, QueryResult, Source
from ..domain.catalog import Catalog, ColumnAccess, describe, permitted
from ..domain.clients import DatabaseConnection
from ..domain.documents import Passage
from ..domain.errors import ModelUnavailable, QueryFailed, QueryRefused
from . import prompts
from .documents import DocumentIndex
from .ports import DatabaseGateway, DatabaseSession, LanguageModel, SqlGuard

log = logging.getLogger(__name__)

_ROUTE_FIELD = {"route": {"type": "string", "enum": [source.value for source in Source]}}
_SQL_FIELD = {"sql": {"type": "string"}}


@dataclass(frozen=True, slots=True)
class KnowledgeScope:
    """What one chatbot may answer from."""

    collection: str
    connection: DatabaseConnection | None = None
    access: ColumnAccess | None = None  # None: every column the login can read

    @property
    def has_database(self) -> bool:
        return self.connection is not None and self.access != {}


class QuestionAnswerer:
    def __init__(
        self,
        documents: DocumentIndex,
        model: LanguageModel,
        databases: DatabaseGateway,
        guard: SqlGuard,
    ):
        self._documents = documents
        self._model = model
        self._databases = databases
        self._guard = guard

    def answer(self, question: str, scope: KnowledgeScope) -> Answer:
        # Files are searched first, because the router needs to see what is there
        passages = self._documents.closest(scope.collection, question)
        source, result, refused = Source.FILES, None, False
        if scope.has_database:
            with self._databases.open(scope.connection) as session:
                allowed = permitted(session.catalog(), scope.access)
                schema = describe(allowed)
                if allowed:
                    source = self._choose_source(question, schema, passages)
                if source.uses_database:
                    database = scope.connection.database
                    try:
                        result = self._query(session, database, question, allowed, schema)
                    except (QueryRefused, QueryFailed) as error:
                        log.warning("Query not run: %s", type(error).__name__)
                        refused = True

        used = passages if source.uses_files else []
        text = self._write(question, used, result)

        # The router can be wrong. If the database had no answer, try the files.
        if text == prompts.NOT_FOUND and source is Source.DATABASE and passages:
            from_files = self._write(question, passages, None)
            if from_files != prompts.NOT_FOUND:
                return Answer(from_files, Source.FILES, tuple(passages))

        if text == prompts.NOT_FOUND and refused:
            text = prompts.REFUSED
        return Answer(text, source, tuple(used), result)

    def _choose_source(self, question: str, schema: str, passages: Sequence[Passage]) -> Source:
        reply = self._model.fill_in(
            prompts.router_rules(schema), prompts.router_prompt(question, passages), _ROUTE_FIELD
        )
        try:
            return Source(reply["route"])
        except ValueError as error:
            raise ModelUnavailable("The model chose a source that does not exist.") from error

    def _query(
        self,
        session: DatabaseSession,
        database: str,
        question: str,
        allowed: Catalog,
        schema: str,
    ) -> QueryResult:
        rules = prompts.sql_rules(schema, date.today())
        prompt = question
        while True:
            sql = self._model.fill_in(rules, prompt, _SQL_FIELD)["sql"]
            query = self._guard.approve(sql, allowed, database)
            try:
                return QueryResult(query.shown, session.run(query))
            except QueryFailed as error:
                if prompt is not question:
                    raise
                # Usually a wrong column name. The model gets one chance to fix it.
                prompt = prompts.sql_repair_prompt(question, query.shown, error)

    def _write(self, question: str, passages: Sequence[Passage], result: QueryResult | None) -> str:
        if not passages and not result:
            return prompts.NOT_FOUND
        text = self._model.write(
            prompts.ANSWER_RULES, prompts.answer_prompt(question, passages, result)
        )
        return prompts.NOT_FOUND if prompts.is_not_found(text) else text
