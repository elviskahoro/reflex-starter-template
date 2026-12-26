"""Statsig server integration (see ``client.py``). Pages import only from here."""

from .client import get_client, log_event

__all__ = [
    "get_client",
    "log_event",
]
