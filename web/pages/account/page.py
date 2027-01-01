"""Account page for the selected auth provider (WorkOS AuthKit or Clerk)."""

from __future__ import annotations

import os

import reflex as rx

from web.components.auth import PROVIDER, clerk_react, identity_from_cookie_header


class AccountState(rx.State):
    """Signed-in identity, verified on the server from the session cookie."""

    signed_in: bool = False
    email: str = ""
    name: str = ""
    organization_id: str = ""

    @rx.event
    def sign_in(self) -> rx.event.EventSpec:
        """Navigate to the login route.

        A plain ``<a href="/auth/...">`` is handled by Reflex's client router,
        which 404s: these are server routes, so force a full-page navigation.
        """
        return rx.call_script("window.location.assign('/auth/login')")

    @rx.event
    def sign_out(self) -> rx.event.EventSpec:
        """Navigate to the logout route (ends the hosted AuthKit session)."""
        return rx.call_script("window.location.assign('/auth/logout')")

    @rx.event
    def load(self) -> None:
        """Read the session cookie from the websocket handshake headers."""
        cookie = self.router.headers.cookie or ""
        who = identity_from_cookie_header(cookie)
        self.signed_in = who is not None
        self.email = who.email if who else ""
        self.name = who.name if who else ""
        self.organization_id = who.organization_id if who else ""


def _workos_view() -> rx.Component:
    """Hosted AuthKit sign-in: server routes, full-page navigation."""
    return rx.el.main(
        rx.el.h1("Account (WorkOS AuthKit)", class_name="text-2xl font-semibold"),
        rx.cond(
            AccountState.signed_in,
            rx.el.div(
                rx.el.p("Signed in as ", AccountState.email, id="who"),
                rx.el.p("Name: ", AccountState.name),
                rx.el.p("Organization: ", AccountState.organization_id),
                rx.el.button(
                    "Sign out",
                    on_click=AccountState.sign_out,
                    id="sign-out",
                    class_name="underline",
                ),
                class_name="space-y-2",
            ),
            rx.el.button(
                "Sign in",
                on_click=AccountState.sign_in,
                id="sign-in",
                class_name="underline",
            ),
        ),
        class_name="mx-auto max-w-xl space-y-4 p-8",
    )


CLERK_PUBLISHABLE_ENV = "CLERK_PUBLISHABLE_KEY"


def _clerk_not_configured() -> rx.Component:
    """Fail-closed notice when the export was built without a publishable key."""
    return rx.el.main(
        rx.el.h1("Account (Clerk)", class_name="text-2xl font-semibold"),
        rx.el.p(
            f"This deployment was built without {CLERK_PUBLISHABLE_ENV} "
            "in its build environment, so the login page cannot render. "
            "Set it at build time (see AUTH.md), keep CLERK_SECRET_KEY in "
            "the runtime secret only, and enable a sign-in method in the "
            "Clerk dashboard.",
            class_name="max-w-xl text-muted-foreground",
        ),
        class_name="mx-auto max-w-xl space-y-4 p-8",
    )


def _clerk_view() -> rx.Component:
    """Clerk sign-in: React components from clerk-js, server-side verification.

    Compile-time gate on the publishable key alone: ``reflex export`` runs
    ``page()`` at image build time, where the secret key must never be
    present. At runtime the backend re-runs this with the runtime secret's
    env, and server verification reads ``CLERK_SECRET_KEY`` there.
    """
    if clerk_react is None:  # pragma: no cover - guarded by PROVIDER
        msg = "Clerk components are unavailable unless AUTH_PROVIDER=clerk"
        raise RuntimeError(msg)
    publishable_key = os.environ.get(CLERK_PUBLISHABLE_ENV) or None
    if publishable_key is None:
        return _clerk_not_configured()
    clerk = clerk_react
    return clerk.clerk_provider(
        rx.el.main(
            rx.el.h1("Account (Clerk)", class_name="text-2xl font-semibold"),
            clerk.signed_out(
                clerk.sign_in_button(
                    rx.el.button("Sign in", class_name="underline"),
                    mode="modal",
                ),
            ),
            clerk.signed_in(
                clerk.user_button(),
                clerk.sign_out_button(
                    rx.el.button("Sign out", class_name="underline", id="sign-out"),
                    redirect_url="/logged-out",
                ),
                clerk.organization_switcher(),
                rx.el.button(
                    "Load server-verified identity",
                    on_click=AccountState.load,
                    id="load",
                ),
            ),
            rx.cond(
                AccountState.signed_in,
                rx.el.div(
                    rx.el.p("Server verified: ", AccountState.email, id="who"),
                    rx.el.p("Name: ", AccountState.name),
                    rx.el.p("Organization: ", AccountState.organization_id),
                ),
            ),
            class_name="mx-auto max-w-xl space-y-4 p-8",
        ),
        publishable_key=publishable_key,
    )


def page() -> rx.Component:
    """Render the account page for the provider chosen by ``AUTH_PROVIDER``."""
    return _clerk_view() if PROVIDER == "clerk" else _workos_view()
