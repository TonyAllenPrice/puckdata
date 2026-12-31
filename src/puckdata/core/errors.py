"""Core errors for puckdata."""


class PuckdataError(Exception):
    """Base class for all puckdata errors."""


class FetchError(PuckdataError):
    """A request failed after retries, or the upstream returned an error."""


class OfflineCacheMiss(PuckdataError):
    """Offline mode was requested but the data is not in the local cache."""


class NotImplementedLeague(PuckdataError, NotImplementedError):
    """The requested league/provider is not implemented yet."""
