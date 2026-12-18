"""Provider-neutral identity returned by every auth backend."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Identity:
    """The signed-in user as verified on the server."""

    user_id: str
    email: str
    name: str
    organization_id: str
