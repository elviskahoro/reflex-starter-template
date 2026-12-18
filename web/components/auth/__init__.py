"""Auth backend selected by ``AUTH_PROVIDER`` (``workos`` default, or ``clerk``).

The choice is made at import time, and the Clerk frontend is baked into the
export, so set ``AUTH_PROVIDER`` before ``reflex run`` / ``reflex export``.
"""

from __future__ import annotations

import os

from .identity import Identity

PROVIDER = os.environ.get("AUTH_PROVIDER", "workos").strip().lower()

if PROVIDER == "clerk":
    from . import clerk_react
    from .clerk import identity_from_cookie_header, routes
elif PROVIDER == "workos":
    from .workos import identity_from_cookie_header, routes

    clerk_react = None
else:
    msg = f"AUTH_PROVIDER must be 'workos' or 'clerk', got {PROVIDER!r}"
    raise ValueError(msg)

__all__ = [
    "PROVIDER",
    "Identity",
    "clerk_react",
    "identity_from_cookie_header",
    "routes",
]
