"""Everything that can go wrong, in the terms of this application.

The messages are written for the person using the dashboard, so they must never
contain passwords, SQL, file paths or text from a driver.
"""


class IntraRagError(Exception):
    """Base for the errors raised on purpose."""


class InvalidInput(IntraRagError):
    """The caller sent something that cannot be used."""


class NotFound(IntraRagError):
    """The client, table or link does not exist."""


class TooManyRequests(IntraRagError):
    """A caller went over a rate limit."""


class FileTooLarge(IntraRagError):
    """An upload is over the size limit."""


class UnreadableDocument(IntraRagError):
    """The file is damaged, encrypted or not what its extension says."""


class NoTextFound(IntraRagError):
    """The file opens but holds no text, for example a scanned PDF."""


class SecretKeyMismatch(IntraRagError):
    """SECRET_KEY is missing, or not the one the saved secrets were encrypted with."""


class ServiceUnavailable(IntraRagError):
    """Something this application depends on is not answering."""


class ModelUnavailable(ServiceUnavailable):
    """Ollama is down, or sent a reply that makes no sense."""


class PassageStoreUnavailable(ServiceUnavailable):
    """Qdrant is down."""


class DatabaseUnavailable(ServiceUnavailable):
    """A company database cannot be reached, or refused the login."""


class QueryRefused(IntraRagError):
    """The SQL is not a plain read of the allowed columns."""


class QueryFailed(IntraRagError):
    """The database rejected a query that had passed the checks.

    Holds the driver's own words, because the model needs them to repair the
    query. It must not reach a person or a log.
    """
