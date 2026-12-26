"""Example Statsig server client (Python Server Core + Statsig AI).

Example only: no page calls this yet. Copy the pattern to wire Statsig into
a real flow — ``log_event(user_id, event_name, value=..., metadata={...})``
from a state handler with the verified user id.

Disabled unless ``STATSIG_SERVER_KEY`` is set: with no key :func:`log_event`
is a no-op returning ``False``, so offline tests and fresh clones never touch
the network. Set ``STATSIG_ENVIRONMENT`` (e.g. ``development``) to tag
evaluations.

The client is built lazily on first use and cached per secret key (changing
the env var rebuilds it); the Statsig AI SDK is attached so future AI calls
are traced and gated through Statsig.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import TYPE_CHECKING, Protocol, cast

from statsig_ai import StatsigAI, StatsigAttachConfig
from statsig_python_core import Statsig, StatsigOptions, StatsigUser

if TYPE_CHECKING:
    from collections.abc import Mapping

logger = logging.getLogger(__name__)


class EventClient(Protocol):
    """The slice of the Statsig client ``log_event`` needs (tests fake it)."""

    def log_event(
        self,
        user: StatsigUser,
        event_name: str,
        value: object = None,
        metadata: dict[str, str] | None = None,
    ) -> None:
        """Record one event for a user."""


class _Cache:
    """The lazily built client, keyed by the secret it was built from."""

    def __init__(self) -> None:
        """Start empty; the first keyed call builds the client."""
        self.key: str | None = None
        self.client: Statsig | None = None
        self.lock = threading.Lock()


_cache = _Cache()


def get_client() -> Statsig | None:
    """Return the initialized Statsig client, or ``None`` when disabled."""
    secret_key = os.environ.get("STATSIG_SERVER_KEY", "").strip()
    if secret_key == _cache.key:
        return _cache.client
    with _cache.lock:
        if secret_key == _cache.key:
            return _cache.client
        _cache.key = secret_key
        _cache.client = None
        if not secret_key:
            return None
        options = StatsigOptions()
        environment = os.environ.get("STATSIG_ENVIRONMENT", "").strip()
        if environment:
            options.environment = environment
        client = Statsig(secret_key, options)
        client.initialize().wait()
        _attach_ai(client)
        _cache.client = client
        return _cache.client


def _attach_ai(client: Statsig) -> None:
    """Attach the Statsig AI SDK; a failure here must not disable logging."""
    try:
        StatsigAI(statsig_source=StatsigAttachConfig(statsig=client)).initialize()
    except Exception:
        logger.warning(
            "statsig_ai attach failed; core client still active",
            exc_info=True,
        )


def log_event(
    user_id: str,
    event_name: str,
    value: str | float | None = None,
    metadata: Mapping[str, str] | None = None,
    client: EventClient | None = None,
) -> bool:
    """Log an event for ``user_id``. Returns ``False`` when Statsig is off.

    ``client`` is injectable for tests; production callers leave it ``None``
    and get the cached env-configured client.
    """
    if not user_id.strip() or not event_name.strip():
        return False
    active: EventClient | None = client
    if active is None:
        real = get_client()
        if real is None:
            return False
        active = cast("EventClient", real)
    _ = active.log_event(
        user=StatsigUser(user_id),
        event_name=event_name,
        value=value,
        metadata=dict(metadata) if metadata is not None else None,
    )
    return True
