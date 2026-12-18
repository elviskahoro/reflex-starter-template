"""Offline checks for the auth component: routes exist, no cookie means signed out."""

from __future__ import annotations

from web.components.auth import identity_from_cookie_header, routes


def test_routes_registered() -> None:
    """The login, callback and logout routes are exposed."""
    assert {r.path for r in routes()} == {
        "/auth/login",
        "/auth/callback",
        "/auth/logout",
    }


def test_no_cookie_is_signed_out() -> None:
    """Missing or unrelated cookies never reach the network."""
    assert identity_from_cookie_header("") is None
    assert identity_from_cookie_header("other=1") is None


def test_bad_cookie_is_signed_out() -> None:
    """A tampered cookie (or missing config) means signed out, not a crash."""
    assert identity_from_cookie_header("wos-session=garbage") is None
