"""Runtime Cache in front of Blob: it may only ever save Blob calls, never change the answer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
import reflex as rx
from blob_state import (
    CACHE_TAG,
    DirectoryBlobStore,
    MemoryStateCache,
    StateManagerVercelBlob,
    state_cache_from_env,
)
from reflex.istate.manager.token import BaseStateToken


class CounterState(rx.State):
    """One substate with one var."""

    count: int = 0


class CountingStore(DirectoryBlobStore):
    """A directory store that records every operation."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.ops: list[str] = []

    def put(self, pathname: str, data: bytes) -> None:
        self.ops.append("put")
        super().put(pathname, data)

    def get(self, pathname: str) -> bytes | None:
        self.ops.append("get")
        return super().get(pathname)

    def list(self, prefix: str) -> list[Any]:
        self.ops.append("list")
        return super().list(prefix)

    def delete(self, pathnames: Any) -> None:
        self.ops.append("delete")
        super().delete(pathnames)


class BrokenCache(MemoryStateCache):
    """A cache whose every call raises, like an outage."""

    async def get(self, key: str) -> dict[str, Any] | None:
        self.calls.append("get")
        raise RuntimeError("cache down")

    async def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        self.calls.append("set")
        raise RuntimeError("cache down")

    async def delete(self, key: str) -> None:
        self.calls.append("delete")
        raise RuntimeError("cache down")


def _manager(
    store: CountingStore,
    cache: MemoryStateCache | None,
) -> StateManagerVercelBlob:
    return StateManagerVercelBlob(store=store, cache=cache, _write_debounce_seconds=0)


def _token(ident: str = "client-1") -> BaseStateToken:
    return BaseStateToken(ident=ident, cls=rx.State)


async def _bump(manager: StateManagerVercelBlob, token: BaseStateToken) -> int:
    async with manager.modify_state(token) as root:
        counter = await root.get_state(CounterState)
        counter.count += 1
        return counter.count


async def _count(manager: StateManagerVercelBlob, token: BaseStateToken) -> int:
    return (await (await manager.get_state(token)).get_state(CounterState)).count


def _key(cache: MemoryStateCache) -> str:
    (key,) = cache.entries
    return key


def test_cold_load_from_cache_makes_no_blob_calls(tmp_path: Path) -> None:
    """The point of the cache: a new instance finds the snapshot and never touches Blob."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> tuple[int, list[str]]:
        first = _manager(store, cache)
        await _bump(first, _token())
        await _bump(first, _token())
        await first.close()
        store.ops.clear()
        second = _manager(
            store,
            cache,
        )  # new instance: empty memory, shared cache and store
        count = await _count(second, _token())
        await second.close()
        return count, list(store.ops)

    count, ops = asyncio.run(scenario())
    assert count == 2
    assert ops == []


def test_cache_miss_rebuilds_from_blob_and_repopulates(tmp_path: Path) -> None:
    """An evicted entry costs one list plus reads, and puts the snapshot back."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> tuple[int, list[str], bool]:
        first = _manager(store, cache)
        await _bump(first, _token())
        await first.close()
        cache.entries.clear()  # eviction
        store.ops.clear()
        second = _manager(store, cache)
        count = await _count(second, _token())
        await second.close()
        return count, list(store.ops), bool(cache.entries)

    count, ops, repopulated = asyncio.run(scenario())
    assert count == 1
    assert ops.count("list") == 1 and "get" in ops
    assert repopulated


def test_cache_never_changes_the_answer(tmp_path: Path) -> None:
    """With and without a cache, the same saves read back the same state."""

    async def run(cache: MemoryStateCache | None, root: Path) -> int:
        store = CountingStore(root)
        writer = _manager(store, cache)
        for _ in range(3):
            await _bump(writer, _token())
        await writer.close()
        reader = _manager(store, cache)
        count = await _count(reader, _token())
        await reader.close()
        return count

    with_cache = asyncio.run(run(MemoryStateCache(), tmp_path / "a"))
    without = asyncio.run(run(None, tmp_path / "b"))
    assert with_cache == without == 3


def test_snapshot_says_nothing_stored_without_asking_blob(tmp_path: Path) -> None:
    """A complete snapshot is an answer for states that were never saved, too."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> list[str]:
        first = _manager(store, cache)
        await _bump(
            first,
            _token(),
        )  # creates the snapshot; most substates stay unsaved
        await first.close()
        store.ops.clear()
        second = _manager(store, cache)
        await second.get_state(_token())  # loads the root and every substate
        await second.close()
        return list(store.ops)

    assert asyncio.run(scenario()) == []


def test_cache_outage_falls_back_to_blob(tmp_path: Path) -> None:
    """Every cache call raising must not break loads or saves."""
    store, cache = CountingStore(tmp_path), BrokenCache()

    async def scenario() -> int:
        first = _manager(store, cache)
        await _bump(first, _token())
        await _bump(first, _token())
        await first.close()
        second = _manager(store, cache)
        count = await _count(second, _token())
        await second.close()
        return count

    assert asyncio.run(scenario()) == 2
    assert (
        "delete" in cache.calls
    )  # a failed update tries to drop the entry rather than keep it


def test_failed_update_removes_the_entry_so_it_cannot_go_stale(tmp_path: Path) -> None:
    """If folding a save into the cache fails, the old snapshot must not survive."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> tuple[int, bool]:
        first = _manager(store, cache)
        await _bump(first, _token())  # snapshot cached with count 1
        real_set = cache.set

        async def failing_set(key: str, value: dict[str, Any], ttl: int) -> None:
            raise RuntimeError("write failed")

        cache.set = failing_set  # type: ignore[method-assign]
        await _bump(first, _token())  # Blob gets count 2; the cache update fails
        cache.set = real_set  # type: ignore[method-assign]
        await first.close()
        entry_left = bool(cache.entries)
        second = _manager(store, cache)
        return await _count(second, _token()), entry_left

    count, entry_left = asyncio.run(scenario())
    assert count == 2  # not the stale 1
    assert not entry_left


def test_save_never_creates_a_partial_snapshot(tmp_path: Path) -> None:
    """With no cached snapshot, a save leaves the cache empty: partial would mean wrong 'absent'."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> bool:
        manager = _manager(store, cache)
        await _bump(manager, _token())
        cache.entries.clear()  # eviction between events
        await _bump(manager, _token())
        await manager.close()
        return bool(cache.entries)

    assert asyncio.run(scenario()) is False


@pytest.mark.parametrize(
    "bad",
    [
        {"v": 99, "states": {}},
        {"v": 1},
        {"v": 1, "states": {"x": {"p": "a"}}},
        {"junk": True},
    ],
)
def test_malformed_cache_entry_is_a_miss(tmp_path: Path, bad: dict[str, Any]) -> None:
    """Anything unexpected in the cache is ignored and Blob answers."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> int:
        first = _manager(store, cache)
        await _bump(first, _token())
        await first.close()
        await cache.set(_key(cache), bad, 300)
        second = _manager(store, cache)
        count = await _count(second, _token())
        await second.close()
        return count

    assert asyncio.run(scenario()) == 1


def test_corrupt_bytes_in_cache_fall_back_to_blob(tmp_path: Path) -> None:
    """A snapshot that parses but holds unreadable state is bypassed, not trusted."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> int:
        first = _manager(store, cache)
        await _bump(first, _token())
        await first.close()
        key = _key(cache)
        entry = json.loads(cache.entries[key][1])
        for state in entry["states"].values():
            state["d"] = "bm90IGEgcGlja2xl"  # base64 for "not a pickle"
        await cache.set(key, entry, 300)
        second = _manager(store, cache)
        count = await _count(second, _token())
        await second.close()
        return count

    assert asyncio.run(scenario()) == 1


def test_expired_entry_is_a_miss(tmp_path: Path) -> None:
    """TTL bounds how long an entry can be believed."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> list[str]:
        first = _manager(store, cache)
        await _bump(first, _token())
        await first.close()
        key = _key(cache)
        cache.entries[key] = (0.0, cache.entries[key][1])  # expired long ago
        store.ops.clear()
        second = _manager(store, cache)
        await second.get_state(_token())
        await second.close()
        return list(store.ops)

    assert "list" in asyncio.run(scenario())


def test_oversized_snapshot_is_not_cached(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Runtime Cache drops items over 2 MB, so a big snapshot is skipped and the key cleared."""
    import blob_state

    monkeypatch.setattr(blob_state, "_MAX_CACHE_BYTES", 10)
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> tuple[int, bool]:
        first = _manager(store, cache)
        await _bump(first, _token())
        await first.close()
        second = _manager(store, cache)
        return await _count(second, _token()), bool(cache.entries)

    count, cached = asyncio.run(scenario())
    assert count == 1
    assert cached is False


def test_clients_do_not_share_snapshots(tmp_path: Path) -> None:
    """Each client has its own cache entry."""
    store, cache = CountingStore(tmp_path), MemoryStateCache()

    async def scenario() -> tuple[int, int, int]:
        first = _manager(store, cache)
        await _bump(first, _token("a"))
        await _bump(first, _token("a"))
        await _bump(first, _token("b"))
        await first.close()
        second = _manager(store, cache)
        a, b = await _count(second, _token("a")), await _count(second, _token("b"))
        await second.close()
        return a, b, len(cache.entries)

    assert asyncio.run(scenario()) == (2, 1, 2)


def test_entries_carry_the_flush_tag_and_ttl() -> None:
    """The real adapter sends a TTL and the tag that lets one call flush every snapshot."""
    from blob_state import VercelRuntimeCache

    sent: list[tuple[str, object, dict[str, Any] | None]] = []

    class FakeRuntimeCache:
        def set(self, key: str, value: object, options: dict[str, Any]) -> None:
            sent.append((key, value, options))

        def get(self, key: str) -> object:
            return {"v": 1, "states": {}}

        def delete(self, key: str) -> None:
            sent.append((key, None, None))

    adapter = VercelRuntimeCache.__new__(VercelRuntimeCache)
    adapter._cache = FakeRuntimeCache()  # pyright: ignore[reportAttributeAccessIssue]

    async def scenario() -> None:
        await adapter.set("reflex-state:abc", {"v": 1, "states": {}}, 300)
        assert await adapter.get("reflex-state:abc") == {"v": 1, "states": {}}
        await adapter.delete("reflex-state:abc")

    asyncio.run(scenario())
    assert sent[0][2] == {"ttl": 300, "tags": [CACHE_TAG]}
    assert sent[1] == ("reflex-state:abc", None, None)


def test_adapter_is_strict_so_it_never_uses_the_private_fallback() -> None:
    """The SDK's silent in-memory fallback is never shared; strict mode must be on."""
    from blob_state import VercelRuntimeCache

    adapter = VercelRuntimeCache()
    assert adapter._cache._strict is True  # pyright: ignore[reportPrivateUsage]


def test_unreachable_runtime_cache_raises_instead_of_pretending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no request context and nothing primed, a strict read raises; it does not fake a hit."""
    from blob_state import VercelRuntimeCache
    from vercel.cache import RuntimeCacheError

    for name in ("RUNTIME_CACHE_ENDPOINT", "RUNTIME_CACHE_HEADERS"):
        monkeypatch.delenv(name, raising=False)
    import vercel.cache.runtime_cache as sdk

    monkeypatch.setattr(sdk, "_cached_cache_instance", None)
    with pytest.raises(RuntimeCacheError):
        asyncio.run(VercelRuntimeCache().get("reflex-state:x"))


def test_unreachable_runtime_cache_still_serves_state_from_blob(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The manager treats an unreachable real cache as a miss: correct answers, from Blob."""
    from blob_state import VercelRuntimeCache

    for name in ("RUNTIME_CACHE_ENDPOINT", "RUNTIME_CACHE_HEADERS"):
        monkeypatch.delenv(name, raising=False)
    import vercel.cache.runtime_cache as sdk

    monkeypatch.setattr(sdk, "_cached_cache_instance", None)
    store = CountingStore(tmp_path)

    async def scenario() -> int:
        first = StateManagerVercelBlob(
            store=store,
            cache=VercelRuntimeCache(),
            _write_debounce_seconds=0,
        )
        await _bump(first, _token())
        await _bump(first, _token())
        await first.close()
        second = StateManagerVercelBlob(
            store=store,
            cache=VercelRuntimeCache(),
            _write_debounce_seconds=0,
        )
        count = await _count(second, _token())
        await second.close()
        return count

    assert asyncio.run(scenario()) == 2


def test_priming_middleware_primes_http_and_websocket_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It primes while a request exists, never on lifespan, and always passes the call through."""
    import vercel.cache as sdk_cache
    from blob_state import PrimeRuntimeCache

    primed: list[str] = []
    monkeypatch.setattr(sdk_cache, "prime_runtime_cache", lambda: primed.append("x"))
    seen: list[str] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen.append(scope["type"])

    app = PrimeRuntimeCache(inner)

    async def scenario() -> None:
        for kind in ("lifespan", "http", "websocket"):
            await app({"type": kind}, None, None)

    asyncio.run(scenario())
    assert seen == ["lifespan", "http", "websocket"]
    assert len(primed) == 2


def test_priming_failure_never_breaks_a_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If priming raises, the request still goes through."""
    import vercel.cache as sdk_cache
    from blob_state import PrimeRuntimeCache

    def boom() -> None:
        raise RuntimeError("no context")

    monkeypatch.setattr(sdk_cache, "prime_runtime_cache", boom)
    seen: list[str] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen.append("ok")

    asyncio.run(PrimeRuntimeCache(inner)({"type": "http"}, None, None))
    assert seen == ["ok"]


def test_cache_selection_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """On by default on Vercel, off elsewhere; explicit values win; typos error."""
    for name in ("REFLEX_RUNTIME_CACHE", "VERCEL"):
        monkeypatch.delenv(name, raising=False)
    assert state_cache_from_env() is None

    monkeypatch.setenv("VERCEL", "1")
    assert (
        type(state_cache_from_env()).__name__ == "VercelRuntimeCache"
    )  # default on Vercel
    monkeypatch.setenv("REFLEX_RUNTIME_CACHE", "off")
    assert state_cache_from_env() is None  # explicit opt-out
    monkeypatch.delenv("REFLEX_RUNTIME_CACHE")

    monkeypatch.setenv("REFLEX_RUNTIME_CACHE", "vercel")
    assert type(state_cache_from_env()).__name__ == "VercelRuntimeCache"
    monkeypatch.setenv("REFLEX_RUNTIME_CACHE", "memory")
    assert isinstance(state_cache_from_env(), MemoryStateCache)
    monkeypatch.setenv("REFLEX_RUNTIME_CACHE", "off")
    assert state_cache_from_env() is None
    monkeypatch.setenv("REFLEX_RUNTIME_CACHE", "redis")
    with pytest.raises(ValueError, match="REFLEX_RUNTIME_CACHE"):
        state_cache_from_env()
