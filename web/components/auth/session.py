"""WorkOS AuthKit login: hosted sign-in, sealed session cookie, no frontend SDK.

Flow: ``/auth/login`` redirects to AuthKit; AuthKit redirects to
``/auth/callback?code=...``; the callback exchanges the code, seals the session
into the ``wos-session`` cookie and redirects to ``/account``. The Reflex state
reads that cookie from the websocket handshake headers.

Env: ``WORKOS_API_KEY``, ``WORKOS_CLIENT_ID``, ``WORKOS_COOKIE_PASSWORD`` (a
Fernet key; arbitrary 32+ character strings fail) and optionally
``WORKOS_REDIRECT_URI`` (defaults to ``<request origin>/auth/callback``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from http.cookies import SimpleCookie
from typing import TYPE_CHECKING

from starlette.responses import RedirectResponse
from starlette.routing import Route
from workos import WorkOSClient
from workos.session import seal_session_from_auth_response

if TYPE_CHECKING:
    from starlette.requests import Request

COOKIE = "wos-session"
CALLBACK_PATH = "/auth/callback"


def _client() -> WorkOSClient:
    return WorkOSClient(
        api_key=os.environ["WORKOS_API_KEY"],
        client_id=os.environ["WORKOS_CLIENT_ID"],
    )


def _password() -> str:
    return os.environ["WORKOS_COOKIE_PASSWORD"]


def _origin(request: Request) -> str:
    """Public origin of the app; ``WORKOS_REDIRECT_URI`` wins (proxies hide https)."""
    configured = os.environ.get("WORKOS_REDIRECT_URI")
    if configured:
        return configured.removesuffix(CALLBACK_PATH)
    return str(request.base_url).rstrip("/")


@dataclass(frozen=True)
class Identity:
    """The signed-in user as read from the sealed session cookie."""

    user_id: str
    email: str
    name: str
    organization_id: str


def identity_from_cookie_header(cookie_header: str) -> Identity | None:
    """Return the signed-in user from a raw Cookie header, or None."""
    jar: SimpleCookie = SimpleCookie()
    jar.load(cookie_header or "")
    morsel = jar.get(COOKIE)
    if morsel is None:
        return None
    try:
        result = _client().user_management.authenticate_with_session_cookie(
            session_data=morsel.value,
            cookie_password=_password(),
        )
    except Exception:  # noqa: BLE001  # a tampered or stale cookie means signed out
        return None
    if not getattr(result, "authenticated", False):
        return None
    user = getattr(result, "user", None) or {}
    if not isinstance(user, dict):  # the SDK returns a plain dict; tolerate objects
        user = {
            k: getattr(user, k, None)
            for k in ("id", "email", "first_name", "last_name")
        }
    return Identity(
        user_id=user.get("id") or "",
        email=user.get("email") or "",
        name=" ".join(filter(None, [user.get("first_name"), user.get("last_name")])),
        organization_id=getattr(result, "organization_id", None) or "",
    )


async def login(request: Request) -> RedirectResponse:
    """Redirect to the hosted AuthKit sign-in page."""
    url = _client().user_management.get_authorization_url(
        provider="authkit",
        redirect_uri=_origin(request) + CALLBACK_PATH,
    )
    return RedirectResponse(url)


async def callback(request: Request) -> RedirectResponse:
    """Exchange the authorization code for a session and set the sealed cookie."""
    code = request.query_params.get("code")
    if not code:
        return RedirectResponse("/account?error=missing_code")
    try:
        auth = _client().user_management.authenticate_with_code(code=code)
    except Exception:  # noqa: BLE001  # expired or reused codes must not 500
        return RedirectResponse("/account?error=auth_failed")
    sealed = seal_session_from_auth_response(
        access_token=auth.access_token,
        refresh_token=auth.refresh_token,
        user=auth.user.to_dict(),
        cookie_password=_password(),
    )
    response = RedirectResponse("/account")
    response.set_cookie(
        COOKIE,
        sealed,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        path="/",
    )
    return response


async def logout(request: Request) -> RedirectResponse:
    """Clear our cookie and end the AuthKit session.

    Clearing the cookie alone leaves the hosted session alive, so the next
    ``/auth/login`` would sign the user straight back in.
    """
    return_to = _origin(request) + "/logged-out"
    target = return_to
    morsel = SimpleCookie(request.headers.get("cookie", "")).get(COOKIE)
    if morsel is not None:
        try:
            users = _client().user_management
            result = users.authenticate_with_session_cookie(
                session_data=morsel.value,
                cookie_password=_password(),
            )
            session_id = getattr(result, "session_id", None)
            if getattr(result, "authenticated", False) and session_id:
                target = users.get_logout_url(
                    session_id=session_id,
                    return_to=return_to,
                )
        except Exception:  # noqa: BLE001  # a bad or expired cookie still logs out locally
            target = return_to
    response = RedirectResponse(target)
    response.delete_cookie(COOKIE, path="/")
    return response


def routes() -> list[Route]:
    """Server routes to register on the Reflex app's Starlette API."""
    return [
        Route("/auth/login", login),
        Route(CALLBACK_PATH, callback),
        Route("/auth/logout", logout),
    ]
