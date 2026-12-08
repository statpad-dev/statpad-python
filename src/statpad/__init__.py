"""The Python client for Statpad, a live sports data API.

Example::

    from statpad import Statpad

    statpad = Statpad()  # reads STATPAD_API_KEY
    game = statpad.games.get_game("nfl", "01a1d60f-67be-7bdd-83f4-53286521d9bb").data
"""

from ._client import DEFAULT_BASE_URL, DEFAULT_MAX_RETRIES, DEFAULT_TIMEOUT, AsyncStatpad, Statpad
from ._errors import (
    BadRequestError,
    ForbiddenError,
    InternalError,
    NotFoundError,
    QuotaExhaustedError,
    RateLimitedError,
    ResyncRequiredError,
    StatpadError,
    UnauthorizedError,
    UnavailableError,
)
from ._pagination import CursorPage, paginate, paginate_async
from ._period import period_label
from ._response import APIResponse, RateLimit
from ._version import __version__

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_TIMEOUT",
    "APIResponse",
    "AsyncStatpad",
    "BadRequestError",
    "CursorPage",
    "ForbiddenError",
    "InternalError",
    "NotFoundError",
    "QuotaExhaustedError",
    "RateLimit",
    "RateLimitedError",
    "ResyncRequiredError",
    "Statpad",
    "StatpadError",
    "UnauthorizedError",
    "UnavailableError",
    "__version__",
    "paginate",
    "paginate_async",
    "period_label",
]
