class ScrapeFailed(Exception):
    """A scrape failed. The message is shown to the user; `retry` says if trying again may help."""

    def __init__(self, message, retry=False):
        super().__init__(message)
        self.retry = retry
        self.status_code = None  # if the site answered with an error
        self.retry_after = None  # seconds, if the site asked for a pause


class TorUnavailable(ScrapeFailed):
    """Tor could not be verified. Callers must never fall back to a direct request."""

    def __init__(self, message='Tor is not available; request was not sent'):
        super().__init__(message, retry=True)


class DatabaseUnavailable(RuntimeError):
    """No usable database connection"""


class QueueFull(RuntimeError):
    """Too many scrapes are waiting"""
