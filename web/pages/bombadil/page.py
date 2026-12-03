"""Fixtures page for Bombadil (https://github.com/antithesishq/bombadil).

Each fixture is a small, self-contained widget with stable ``id`` / ``data-*``
hooks so ``bombadil/specification.ts`` can extract state and assert properties.
Visit ``/bombadil?bug=counter`` (or ``notifications`` / ``form``) to switch on
a deliberate defect and confirm Bombadil actually finds it.
"""

# pyright: reportUnknownMemberType=false

from __future__ import annotations

import asyncio

# Runtime import: Reflex resolves handler annotations, so not under TYPE_CHECKING.
from collections.abc import AsyncGenerator  # noqa: TC003

import reflex as rx

from web.components.agent import section
from web.components.ui.badge import badge
from web.components.ui.button import button

MAX_NOTIFICATIONS = 5
MAX_COUNTER = 3
KNOWN_BUGS = ("counter", "notifications", "form")


class BombadilState(rx.State):
    """State behind the Bombadil fixtures."""

    bug: str = ""
    counter: int = 0
    notifications: list[str] = []  # noqa: RUF012  # reflex state vars are per-instance
    name: str = ""
    submitted_name: str = ""
    name_error: str = ""
    loading: bool = False
    loaded: bool = False

    @rx.event
    def on_load(self) -> None:
        """Read the optional ``?bug=`` flag and reset every fixture."""
        requested = self.router.url.query_parameters.get("bug", "")
        self.bug = requested if requested in KNOWN_BUGS else ""
        self.counter = 0
        self.notifications = []
        self.name = ""
        self.submitted_name = ""
        self.name_error = ""
        self.loading = False
        self.loaded = False

    @rx.event
    def increment(self) -> None:
        """Count up, clamped to MAX_COUNTER."""
        if self.counter < MAX_COUNTER:
            self.counter += 1

    @rx.event
    def decrement(self) -> None:
        """Count down, clamped at zero (unless the counter bug is on)."""
        # Deliberate defect when bugged: no lower clamp, so one click breaks 0..MAX.
        self.counter = (
            self.counter - 1 if self.bug == "counter" else max(0, self.counter - 1)
        )

    @rx.event
    def reset_counter(self) -> None:
        """Return the counter to zero."""
        self.counter = 0

    @rx.event
    def notify(self) -> None:
        """Append a notification, capped at MAX_NOTIFICATIONS."""
        self.notifications.append(f"Notification {len(self.notifications) + 1}")
        if self.bug != "notifications":
            self.notifications = self.notifications[-MAX_NOTIFICATIONS:]

    @rx.event
    def dismiss_all(self) -> None:
        """Clear every notification."""
        self.notifications = []

    @rx.event
    def set_name(self, value: str) -> None:
        """Track the name input."""
        self.name = value

    @rx.event
    def submit_name(self) -> None:
        """Validate and submit the name; an error must clear on valid input."""
        if not self.name.strip():
            self.name_error = "Name is required"
            return
        if self.bug != "form":  # deliberate defect: error never clears
            self.name_error = ""
        self.submitted_name = self.name.strip()

    @rx.event
    async def load_data(self) -> AsyncGenerator[None, None]:
        """Show a spinner, then resolve: loading must always end."""
        if self.loading:
            return
        self.loading = True
        self.loaded = False
        yield
        await asyncio.sleep(0.5)
        self.loading = False
        self.loaded = True


def _btn(label: str, testid: str, on_click: rx.EventHandler) -> rx.Component:
    return button(label, on_click=on_click, variant="outline", data_testid=testid)


def _counter() -> rx.Component:
    return section(
        "Counter",
        f"Invariant: the value stays within 0..{MAX_COUNTER}.",
        rx.el.div(
            rx.el.span(
                BombadilState.counter,
                id="counter-value",
                class_name="text-3xl font-semibold tabular-nums",
            ),
            _btn("Increment", "counter-increment", BombadilState.increment),
            _btn("Decrement", "counter-decrement", BombadilState.decrement),
            _btn("Reset", "counter-reset", BombadilState.reset_counter),
            class_name="flex items-center gap-3",
        ),
        anchor="counter",
    )


def _notifications() -> rx.Component:
    return section(
        "Notifications",
        f"Invariant: never more than {MAX_NOTIFICATIONS} are shown.",
        rx.el.div(
            _btn("Notify", "notify", BombadilState.notify),
            _btn("Dismiss all", "dismiss-all", BombadilState.dismiss_all),
            class_name="flex gap-3",
        ),
        rx.el.ul(
            rx.foreach(
                BombadilState.notifications,
                lambda text: rx.el.li(
                    text,
                    class_name="rounded border px-3 py-1 text-sm",
                    data_notification="true",
                ),
            ),
            id="notifications",
            class_name="flex flex-col gap-2",
        ),
        anchor="notifications",
    )


def _form() -> rx.Component:
    return section(
        "Form validation",
        "Guarantee: the error message disappears once valid input is submitted.",
        rx.el.form(
            rx.el.input(
                id="name-input",
                placeholder="Your name",
                max_length=40,
                value=BombadilState.name,
                on_change=BombadilState.set_name,
                class_name="h-9 rounded-md border bg-transparent px-3 text-sm",
            ),
            button("Submit", type="submit", data_testid="name-submit"),
            on_submit=lambda _: BombadilState.submit_name(),
            reset_on_submit=False,
            class_name="flex gap-3",
        ),
        rx.el.p(
            BombadilState.name_error,
            id="name-error",
            role="alert",
            class_name="text-sm text-destructive",
        ),
        rx.el.p(
            BombadilState.submitted_name,
            id="submitted-name",
            class_name="text-sm",
        ),
        anchor="form",
    )


def _async() -> rx.Component:
    return section(
        "Async loading",
        "Liveness: the spinner always goes away and data eventually appears.",
        _btn("Load data", "load-data", BombadilState.load_data),
        rx.cond(
            BombadilState.loading,
            rx.el.p("Loading…", id="loading", class_name="text-sm"),
        ),
        rx.cond(
            BombadilState.loaded,
            rx.el.p("Data loaded", id="loaded", class_name="text-sm"),
        ),
        anchor="async",
    )


def page() -> rx.Component:
    """Render the Bombadil fixtures page."""
    return rx.el.main(
        rx.el.div(
            badge("Bombadil target", variant="secondary"),
            rx.el.h1(
                "Bombadil fixtures",
                class_name="text-4xl font-semibold tracking-tight",
            ),
            rx.el.p(
                "Widgets with stable selectors for property-based testing. "
                "Append ?bug=counter, notifications or form to inject a defect.",
                class_name="text-muted-foreground",
            ),
            rx.el.p(
                BombadilState.bug,
                id="active-bug",
                class_name="text-xs text-muted-foreground",
            ),
            class_name="flex flex-col gap-2",
        ),
        _counter(),
        _notifications(),
        _form(),
        _async(),
        class_name="mx-auto flex max-w-3xl flex-col gap-12 px-6 py-16",
    )
