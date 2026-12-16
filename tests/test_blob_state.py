"""State manager tests: real Reflex states, directory-backed blob store."""
# ruff: noqa: SLF001  # exercises private purge and adapter internals

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
import reflex as rx
from vercel_dict.reflex_state import (
    PREFIX,
    BlobInfo,
    DirectoryBlobStore,
    StateManagerVercelBlob,
    VercelBlobStore,
    blob_store_from_env,
)
from reflex.istate.manager.token import BaseStateToken

if TYPE_CHECKING:
    from pathlib import Path


class CounterState(rx.State):
    """A substate with one var, to prove substates persist."""

    count: int = 0


def _manager(store: DirectoryBlobStore, **kwargs: float) -> StateManagerVercelBlob:
    # _write_debounce_seconds=0 writes through, as app.py configures for Functions.
    return StateManagerVercelBlob(store=store, _write_debounce_seconds=0, **kwargs)


def _token(ident: str = "client-1") -> BaseStateToken:
    return BaseStateToken(ident=ident, cls=rx.State)


async def _bump(
    manager: StateManagerVercelBlob,
    token: BaseStateToken,
    loaded: asyncio.Barrier | None = None,
) -> int:
    async with manager.modify_state(token) as root:
        counter = await root.get_state(CounterState)
        if loaded is not None:
            await loaded.wait()  # every instance has loaded before any saves
        counter.count += 1
        return counter.count


def _blobs(store: DirectoryBlobStore) -> list[BlobInfo]:
    return store.list(PREFIX)


def _state_prefix(store: DirectoryBlobStore) -> str:
    """Folder of one stored state (the first listed): reflex-state/<client>/<state>/."""
    return next(iter(_blobs(store))).pathname.rsplit("/", 1)[0] + "/"


def test_state_survives_a_new_instance(tmp_path: Path) -> None:
    """A second manager (a new Function instance) reads what the first one saved."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> int:
        first = _manager(store)
        assert await _bump(first, _token()) == 1
        assert await _bump(first, _token()) == 2
        await first.close()

        second = _manager(store)  # cold instance: empty memory, same store
        root = await second.get_state(_token())
        count = (await root.get_state(CounterState)).count
        await second.close()
        return count

    assert asyncio.run(scenario()) == 2


def test_tokens_are_isolated(tmp_path: Path) -> None:
    """Different clients never see each other's state."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> tuple[int, int]:
        manager = _manager(store)
        await _bump(manager, _token("a"))
        await _bump(manager, _token("a"))
        await _bump(manager, _token("b"))
        await manager.close()
        fresh = _manager(store)
        a = (await (await fresh.get_state(_token("a"))).get_state(CounterState)).count
        b = (await (await fresh.get_state(_token("b"))).get_state(CounterState)).count
        await fresh.close()
        return a, b

    assert asyncio.run(scenario()) == (2, 1)


def test_saves_never_overwrite_and_old_versions_are_dropped(tmp_path: Path) -> None:
    """Each save is a new blob name; the previous version is removed."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> list[str]:
        manager = _manager(store)
        for _ in range(4):
            await _bump(manager, _token())
        await manager.close()
        return [b.pathname for b in _blobs(store)]

    names = asyncio.run(scenario())
    # One surviving version per touched state class in the tree (root + CounterState),
    # not 4.
    assert 1 <= len(names) <= 2
    assert all(name.startswith(PREFIX) and name.endswith(".pkl") for name in names)


def test_load_prefers_newest_and_prunes_stale_versions(tmp_path: Path) -> None:
    """Versions left by other instances are cleaned up on load, keeping the newest."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> tuple[int, int]:
        writer = _manager(store)
        await _bump(writer, _token())
        await writer.close()
        prefix = _state_prefix(store)
        newest = max(store.list(prefix), key=lambda b: b.pathname)
        # Simulate a stale version from another instance, older by name.
        older = prefix + "00000000000000000001.pkl"
        store.put(older, store.get(newest.pathname) or b"")
        before = len(store.list(prefix))
        reader = _manager(store)
        await reader.get_state(_token())
        await reader.close()
        return before, len(store.list(prefix))

    before, after = asyncio.run(scenario())
    assert before == 2
    assert after == 1


def test_unreadable_blob_falls_back_to_next_version(tmp_path: Path) -> None:
    """A corrupt newest blob is skipped instead of breaking the session."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> int:
        writer = _manager(store)
        await _bump(writer, _token())
        await writer.close()
        prefix = _state_prefix(store)
        store.put(prefix + "99999999999999999999.pkl", b"not a pickle")
        reader = _manager(store)
        count = (await (await reader.get_state(_token())).get_state(CounterState)).count
        await reader.close()
        return count

    assert asyncio.run(scenario()) == 1


def test_expired_versions_are_purged(tmp_path: Path) -> None:
    """The throttled sweep deletes blobs older than the token expiration."""
    store = DirectoryBlobStore(tmp_path)
    store.put(f"{PREFIX}abc/00000000000000000001.pkl", b"x")
    manager = _manager(store, token_expiration=60, purge_interval=0)
    manager._purge_expired_states()
    assert len(_blobs(store)) == 1  # fresh blob is kept

    old = datetime.now(tz=UTC) - timedelta(seconds=3600)

    path = tmp_path / f"{PREFIX}abc/00000000000000000001.pkl"
    os.utime(path, (old.timestamp(), old.timestamp()))
    manager._purge_expired_states()
    assert _blobs(store) == []


def test_purge_is_throttled(tmp_path: Path) -> None:
    """Within the interval the sweep does not list the store at all."""
    store = DirectoryBlobStore(tmp_path)
    manager = _manager(store, purge_interval=3600)
    listed: list[str] = []
    store.list = lambda prefix: listed.append(prefix) or []  # type: ignore[method-assign]
    manager._purge_expired_states()
    assert listed == []


def test_store_selection_from_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Directory store, Vercel store, or None, chosen from the environment."""
    for name in (
        "REFLEX_BLOB_LOCAL_DIR",
        "BLOB_STORE_ID",
        "BLOB_READ_WRITE_TOKEN",
        "BLOB_ACCESS",
    ):
        monkeypatch.delenv(name, raising=False)
    assert blob_store_from_env() is None

    monkeypatch.setenv("REFLEX_BLOB_LOCAL_DIR", str(tmp_path))
    assert isinstance(blob_store_from_env(), DirectoryBlobStore)
    monkeypatch.delenv("REFLEX_BLOB_LOCAL_DIR")

    monkeypatch.setenv("BLOB_STORE_ID", "store_123")
    assert blob_store_from_env() is not None

    monkeypatch.setenv("BLOB_ACCESS", "everyone")
    with pytest.raises(ValueError, match="BLOB_ACCESS"):
        blob_store_from_env()


class _FakeBlobModule:
    """Stands in for ``vercel.blob.sync`` and records how the adapter calls it."""

    class BlobNotFoundError(Exception):
        """Raised by get_blob for a missing blob, like the real SDK."""

    class _Item:
        def __init__(self, pathname: str) -> None:
            self.pathname = pathname
            self.uploaded_at = datetime(2026, 1, 1, tzinfo=UTC)

    class _Result:
        def __init__(self, body: bytes) -> None:
            self.body = body

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.calls: list[tuple[str, object]] = []

    def put_blob(self, pathname: str, body: bytes, **kwargs: object) -> None:
        self.calls.append(("put", kwargs))
        self.objects[pathname] = body

    def get_blob(self, pathname: str, *, access: str) -> object:
        self.calls.append(("get", access))
        if pathname not in self.objects:
            raise self.BlobNotFoundError
        return self._Result(self.objects[pathname])

    def query_blobs(self, *, prefix: str) -> list[object]:
        self.calls.append(("list", prefix))
        return [self._Item(p) for p in sorted(self.objects) if p.startswith(prefix)]

    def delete_blob(self, pathnames: list[str]) -> None:
        self.calls.append(("delete", len(pathnames)))
        for pathname in pathnames:
            self.objects.pop(pathname, None)


def test_vercel_adapter_uses_the_sdk_privately_and_in_batches() -> None:
    """Real adapter: private access, new names, missing is None, batched deletes."""
    fake = _FakeBlobModule()
    store = VercelBlobStore.__new__(VercelBlobStore)
    store._blob = fake  # pyright: ignore[reportAttributeAccessIssue]
    store._access = "private"

    store.put("reflex-state/x/1.pkl", b"data")
    assert fake.calls[0][1]["access"] == "private"  # type: ignore[index]
    assert "allow_overwrite" not in fake.calls[0][1]  # type: ignore[operator]  # never overwrite
    assert store.get("reflex-state/x/1.pkl") == b"data"
    assert store.get("reflex-state/x/missing.pkl") is None
    assert [b.pathname for b in store.list("reflex-state/x/")] == [
        "reflex-state/x/1.pkl",
    ]

    for i in range(2500):
        fake.objects[f"reflex-state/y/{i:05d}.pkl"] = b""
    fake.calls.clear()
    store.delete(list(fake.objects))
    assert [c[1] for c in fake.calls if c[0] == "delete"] == [1000, 1000, 501]
    assert fake.objects == {}


def test_cold_load_lists_the_store_once_per_client(tmp_path: Path) -> None:
    """All substates of a client share one listing: one list call per cold load."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> int:
        writer = _manager(store)
        await _bump(writer, _token())
        await writer.close()
        calls: list[str] = []
        real_list = store.list
        store.list = lambda prefix: calls.append(prefix) or real_list(prefix)  # type: ignore[method-assign]
        reader = _manager(store)
        await reader.get_state(_token())  # loads the root state and every substate
        await reader.close()
        return len(calls)

    assert asyncio.run(scenario()) == 1


def test_concurrent_instances_are_last_writer_wins(tmp_path: Path) -> None:
    """Two cold instances bump one visitor from the same base: one update is lost.

    Documents the measured behaviour (see deploy/vercel/CONCURRENCY.md), not a goal.
    """
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> tuple[int, int, int]:
        seed = _manager(store)
        await _bump(seed, _token())
        await seed.close()
        a, b = _manager(store), _manager(store)  # both start from count == 1
        loaded = asyncio.Barrier(2)  # force the overlap
        results = await asyncio.gather(
            _bump(a, _token(), loaded),
            _bump(b, _token(), loaded),
        )
        await a.close()
        await b.close()
        reader = _manager(store)
        root = await reader.get_state(_token())
        final = (await root.get_state(CounterState)).count
        await reader.close()
        return results[0], results[1], final

    first, second, final = asyncio.run(scenario())
    assert (first, second) == (2, 2)  # each saw the same base
    assert final == 2  # two bumps, one survives
    # Newest version wins and nothing is corrupted: a single readable blob per state remains.


def test_sequential_instances_do_not_lose_updates(tmp_path: Path) -> None:
    """When saves do not overlap, a cold instance always starts from the latest save."""
    store = DirectoryBlobStore(tmp_path)

    async def scenario() -> int:
        total = 0
        for _ in range(4):
            manager = _manager(store)
            total = await _bump(manager, _token())
            await manager.close()
        return total

    assert asyncio.run(scenario()) == 4


def test_cache_can_serve_a_stale_snapshot_until_ttl(tmp_path: Path) -> None:
    """A save on an instance without the cache leaves the shared entry stale; Blob is fresh."""
    from vercel_dict.reflex_state import MemoryStateCache

    store = DirectoryBlobStore(tmp_path)
    cache = MemoryStateCache()

    async def scenario() -> tuple[int, int, int]:
        warm = _manager(store, cache=cache)
        await _bump(warm, _token())  # count 1; cache is populated on first cold load
        await warm.close()
        primer = _manager(store, cache=cache)
        await primer.get_state(_token())  # builds and stores the full snapshot
        await primer.close()

        no_cache = _manager(store)  # cannot reach the cache
        await _bump(no_cache, _token())  # count 2 goes to Blob only
        await no_cache.close()

        cached = _manager(store, cache=cache)
        stale = (await (await cached.get_state(_token())).get_state(CounterState)).count
        await cached.close()

        cache.entries.clear()  # TTL expiry
        expired = _manager(store, cache=cache)
        fresh = (
            await (await expired.get_state(_token())).get_state(CounterState)
        ).count
        await expired.close()
        direct = _manager(store)
        blob = (await (await direct.get_state(_token())).get_state(CounterState)).count
        await direct.close()
        return stale, fresh, blob

    stale, fresh, blob = asyncio.run(scenario())
    assert stale == 1  # served from the stale cache entry
    assert fresh == blob == 2  # after expiry, and straight from Blob, it is current
