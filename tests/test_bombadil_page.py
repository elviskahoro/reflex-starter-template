"""Tests for the Bombadil fixtures page."""

from __future__ import annotations

import reflex as rx

from web.pages.bombadil import BombadilState, page


def test_page_returns_component() -> None:
    """The fixtures page renders a Reflex component."""
    assert isinstance(page(), rx.Component)


def test_fixture_selectors_exist() -> None:
    """The spec relies on these ids; renaming one must fail loudly."""
    rendered = str(page().render())
    for hook in (
        "counter-value",
        "notifications",
        "name-error",
        "submitted-name",
        "loading",
    ):
        assert hook in rendered
