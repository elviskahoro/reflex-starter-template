"""Minimal Reflex wrappers for ``@clerk/react`` (Clerk's Core 3 React SDK).

Clerk ships no Reflex integration. Core 3 renamed ``@clerk/clerk-react`` to
``@clerk/react`` and replaced ``SignedIn``/``SignedOut`` with ``Show``; apps
created after Core 3 refuse Core 2 clients ("outdated version of Clerk").
"""

from __future__ import annotations

import reflex as rx

LIB = "@clerk/react@6.22.2"


class _Clerk(rx.Component):
    library = LIB


class ClerkProvider(_Clerk):
    """Provider that loads clerk-js and exposes the session to children."""

    tag = "ClerkProvider"
    publishable_key: rx.Var[str]


class Show(_Clerk):
    """Render children only when ``when`` matches (``signed-in``/``signed-out``)."""

    tag = "Show"
    when: rx.Var[str]


class SignInButton(_Clerk):
    """Open Clerk's sign-in (modal or redirect) around the child button."""

    tag = "SignInButton"
    mode: rx.Var[str]


class UserButton(_Clerk):
    """Clerk's avatar menu (profile, sessions, sign out)."""

    tag = "UserButton"


class SignOutButton(_Clerk):
    """Sign out and redirect to ``redirect_url``."""

    tag = "SignOutButton"
    redirect_url: rx.Var[str]


class OrganizationSwitcher(_Clerk):
    """Clerk's organization switcher."""

    tag = "OrganizationSwitcher"


sign_in_button = SignInButton.create
sign_out_button = SignOutButton.create
user_button = UserButton.create
organization_switcher = OrganizationSwitcher.create
clerk_provider = ClerkProvider.create


def signed_in(*children: rx.Component) -> rx.Component:
    """Show ``children`` to signed-in users only."""
    return Show.create(*children, when="signed-in")


def signed_out(*children: rx.Component) -> rx.Component:
    """Show ``children`` to signed-out users only."""
    return Show.create(*children, when="signed-out")
