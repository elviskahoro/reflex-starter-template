"""Reflex app entrypoint."""

from __future__ import annotations

import reflex as rx

from web.pages.account import (
    AccountState,
    logged_out_page,
    page as account_page,
)
from web.pages.bombadil import (
    BombadilState,
    page as bombadil_page,
)
from web.pages.index import page

app = rx.App(
    stylesheets=[
        "https://fonts.googleapis.com/css2?family=Oxanium:wght@200..800&display=swap",
        "/globals.css",
    ],
)
app.add_page(  # pyright: ignore[reportUnknownMemberType]  # reflex typing is partially Unknown
    component=page,
    route="/",
    title="Elvis Kahoro's Reflex Starter Template",
    description=(
        "A Reflex starter that documents and enforces its conventions, "
        "so AI agents can extend it correctly on the first try."
    ),
    image="favicon",
    on_load=None,
    meta=[{"author": "elvis kahoro"}],
)
app.add_page(  # pyright: ignore[reportUnknownMemberType]  # reflex typing is partially Unknown
    component=bombadil_page,
    route="/bombadil",
    title="Bombadil fixtures",
    description="Fixtures for Bombadil property-based browser testing.",
    on_load=BombadilState.on_load,
)
app.add_page(  # pyright: ignore[reportUnknownMemberType]  # reflex typing is partially Unknown
    component=account_page,
    route="/account",
    title="Account",
    on_load=AccountState.load,
)
app.add_page(  # pyright: ignore[reportUnknownMemberType]  # reflex typing is partially Unknown
    component=logged_out_page,
    route="/logged-out",
    title="Signed out",
)
