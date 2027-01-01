"""Clerk session verification: sign-in happens in the browser, we verify on the server.

clerk-js (see ``clerk_react.py``) signs the user in and sets the ``__session``
cookie on this origin. The Reflex state reads it from the websocket handshake
headers and verifies it here with ``clerk-backend-api``.

Env: ``CLERK_SECRET_KEY`` (server, runtime only — never present at export
build time), ``CLERK_PUBLISHABLE_KEY`` (public, baked into the export) and
optionally ``CLERK_AUTHORIZED_PARTIES`` (comma-separated origins).

A missing secret key fails closed (returns None) instead of raising, so a
misconfigured deployment renders signed-out rather than crashing page load.
"""

from __future__ import annotations

import os

from clerk_backend_api import Clerk
from clerk_backend_api.security import AuthenticateRequestOptions

from .identity import Identity


class _Request:
    """The minimal request shape ``authenticate_request`` reads."""

    def __init__(self, cookie_header: str) -> None:
        self.headers = {"cookie": cookie_header}


def identity_from_cookie_header(cookie_header: str) -> Identity | None:
    """Return the signed-in user from a raw Cookie header, or None."""
    if "__session=" not in (cookie_header or ""):
        return None
    secret = os.environ.get("CLERK_SECRET_KEY") or None
    if secret is None:
        return None
    parties = [
        p for p in os.environ.get("CLERK_AUTHORIZED_PARTIES", "").split(",") if p
    ] or None
    client = Clerk(bearer_auth=secret)
    state = client.authenticate_request(
        _Request(cookie_header),
        AuthenticateRequestOptions(secret_key=secret, authorized_parties=parties),
    )
    if not state.is_signed_in or not state.payload:
        return None
    sub = state.payload["sub"]
    user = client.users.get(user_id=sub)
    emails = {e.id: e.email_address for e in (user.email_addresses or [])}
    return Identity(
        user_id=sub,
        email=emails.get(
            user.primary_email_address_id or "",
            next(iter(emails.values()), ""),
        ),
        name=" ".join(filter(None, [user.first_name, user.last_name])),
        organization_id=state.payload.get("org_id") or "",
    )


def routes() -> list:
    """Clerk needs no server routes: sign-in is handled by clerk-js."""
    return []
