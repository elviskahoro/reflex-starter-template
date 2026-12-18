"""Offline checks for the auth component: routes exist, no cookie means signed out."""

from __future__ import annotations

import os
import subprocess
import sys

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


def test_clerk_provider_has_no_routes_and_no_cookie_is_signed_out() -> None:
    """AUTH_PROVIDER=clerk selects the Clerk backend (no server routes)."""
    code = (
        "from web.components.auth import PROVIDER, identity_from_cookie_header, routes;"
        "assert PROVIDER == 'clerk' and routes() == [];"
        "assert identity_from_cookie_header('') is None"
    )
    env = {**os.environ, "AUTH_PROVIDER": "clerk"}
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        env=env,
        check=False,
    )
    assert done.returncode == 0


def test_unknown_provider_is_rejected() -> None:
    """A typo in AUTH_PROVIDER fails loudly instead of silently picking one."""
    env = {**os.environ, "AUTH_PROVIDER": "nope"}
    done = subprocess.run(
        [sys.executable, "-c", "import web.components.auth"],
        env=env,
        check=False,
        capture_output=True,
    )
    assert done.returncode != 0
