import hmac
import logging

from ..domain.answers import Answer
from ..domain.clients import Client
from ..domain.errors import NotFound, TooManyRequests
from ..domain.rate_limit import SlidingWindowLimit
from .answering import KnowledgeScope, QuestionAnswerer
from .ports import ClientRepository

security_log = logging.getLogger("intrarag.security")

QUESTIONS_PER_MINUTE = 10


class ClientChat:
    """Lets the people at one client talk to that client's chatbot."""

    def __init__(self, clients: ClientRepository, answerer: QuestionAnswerer):
        self._clients = clients
        self._answerer = answerer
        self._limit = SlidingWindowLimit(QUESTIONS_PER_MINUTE, seconds=60)

    def client_with_link(self, token: str) -> Client:
        client = self._active_client(lambda c: c.link_token, token)
        if client is None:
            raise NotFound("This chatbot link is not active.")
        return client

    def client_with_key(self, key: str) -> Client | None:
        return self._active_client(lambda c: c.api_key, key)

    def ask(self, client: Client, question: str) -> Answer:
        if not self._limit.try_acquire(client.id):
            security_log.warning("question limit reached client=%s", client.id)
            raise TooManyRequests("Too many questions at once. Try again in a minute.")
        scope = KnowledgeScope(client.collection, client.connection, client.access)
        return self._answerer.answer(question, scope)

    def _active_client(self, secret_of, given: str) -> Client | None:
        # compare_digest takes equally long for any wrong value. A lookup by the
        # secret itself would let response times give something away.
        for client in self._clients.all():
            if client.active and hmac.compare_digest(secret_of(client).encode(), given.encode()):
                return client
        return None
