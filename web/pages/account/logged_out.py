"""Landing page after sign-out."""

from __future__ import annotations

import reflex as rx

from web.components.auth import PROVIDER

SIGN_IN = "window.location.assign('/auth/login')"


def page() -> rx.Component:
    """Render the signed-out confirmation with a way back in."""
    return rx.el.main(
        rx.el.h1(
            "You are signed out",
            class_name="text-2xl font-semibold",
            id="signed-out",
        ),
        (
            rx.el.a("Back to the account page", href="/account", class_name="underline")
            if PROVIDER == "clerk"
            else rx.el.button(
                "Sign in again",
                on_click=rx.call_script(SIGN_IN),
                class_name="underline",
            )
        ),
        class_name="mx-auto max-w-xl space-y-4 p-8",
    )
