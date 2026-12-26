"""Offline checks for the example Statsig wrapper: no key means no-op."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from web.components.statsig import get_client, log_event


@dataclass
class RecordedCall:
    """One event handed to the fake client."""

    user_id: str
    event_name: str
    value: str | float | None
    metadata: dict[str, str] | None


class FakeClient:
    """Records log_event calls instead of talking to Statsig."""

    def __init__(self) -> None:
        """Start with no recorded calls."""
        self.calls: list[RecordedCall] = []

    def log_event(
        self,
        user: object,
        event_name: str,
        value: str | float | None = None,
        metadata: dict[str, str] | None = None,
    ) -> None:
        """Record the call, extracting the user id from the StatsigUser."""
        self.calls.append(
            RecordedCall(
                user_id=str(getattr(user, "user_id", "")),
                event_name=event_name,
                value=value,
                metadata=metadata,
            ),
        )


def test_disabled_without_server_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """No STATSIG_SERVER_KEY: no client, events dropped, never any network."""
    monkeypatch.delenv("STATSIG_SERVER_KEY", raising=False)
    assert get_client() is None
    assert log_event("user-1", "account_viewed") is False


def test_log_event_with_client() -> None:
    """A configured client receives user, event name, value, and metadata."""
    fake = FakeClient()
    sent = log_event(
        "user-1",
        "add_to_cart",
        value="SKU_12345",
        metadata={"price": "9.99"},
        client=fake,
    )
    assert sent is True
    assert fake.calls == [
        RecordedCall(
            user_id="user-1",
            event_name="add_to_cart",
            value="SKU_12345",
            metadata={"price": "9.99"},
        ),
    ]


@pytest.mark.parametrize(
    ("user_id", "event_name"),
    [
        ("", "account_viewed"),
        ("   ", "account_viewed"),
        ("user-1", ""),
        ("user-1", "  "),
    ],
)
def test_log_event_rejects_blank_identifiers(user_id: str, event_name: str) -> None:
    """Blank user or event name is dropped before reaching the client."""
    fake = FakeClient()
    assert log_event(user_id, event_name, client=fake) is False
    assert fake.calls == []
