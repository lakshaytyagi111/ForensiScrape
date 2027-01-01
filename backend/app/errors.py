class ScrapeFailed(Exception):
    """A scrape failed. The message is shown to the user; `retry` says if trying again may help."""

    def __init__(self, message, retry=False):
        super().__init__(message)
        self.retry = retry
        self.status_code = None  # if the site answered with an error
        self.retry_after = None  # seconds, if the site asked for a pause
        self.before_contact = False  # refused before anything was sent


class TorUnavailable(ScrapeFailed):
    """Tor could not be verified. Callers must never fall back to a direct request."""

    def __init__(self, message='Tor is not available; request was not sent'):
        super().__init__(message, retry=True)


class ScrapeRefused(ScrapeFailed):
    """Not allowed in this installation, whatever the site would answer. The code is for the browser"""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


class PageRemoved(ScrapeRefused):
    """A person reported or hid this page, so it may not come back"""

    def __init__(self):
        super().__init__('This page was removed here, so it is not saved again. An administrator can restore it', 'removed')


class DatabaseUnavailable(RuntimeError):
    """No usable database connection"""


class LoginEnded(RuntimeError):
    """The account was deactivated or deleted while its request was on the way"""

    def __init__(self):
        super().__init__('Please log in')


class QueueFull(RuntimeError):
    """Too many scrapes of all users together are waiting"""

    def __init__(self):
        super().__init__('The system is busy. Try again in a few minutes')


class LimitReached(RuntimeError):
    """A limit of this user (limit_model.py). The message is shown to the user. limit 0: not allowed at all."""

    def __init__(self, name, limit, used, reset_at=None, wait=None):
        thing = 'question' if name == 'questions_per_day' else 'scrape'
        many = f"{limit} {thing}{'' if limit == 1 else 's'}"
        super().__init__(
            f'Your account may not {"ask questions" if thing == "question" else "start scrapes"}. An administrator can change this' if limit == 0
            else f'You can have {many} in progress. Wait for one to finish' if name == 'active_scrapes'
            else f"You have reached your limit of {many} {'an hour' if name == 'scrapes_per_hour' else 'a day'}")
        self.name, self.limit, self.used, self.reset_at, self.wait = name, limit, used, reset_at, wait
        self.code = f'limit_{name}' if limit else 'not_allowed'
