# ruff: noqa: INP001  # deploy script dir, not a package
"""A Reflex state manager keeping client state in Vercel Blob, behind Runtime Cache.

Reflex ships three state managers: memory, disk and Redis. The disk manager already has
what
a Function needs (a per-token lock, an in-memory cache, debounced write-behind, expiry),
and it
reaches storage through exactly two methods: ``load_state`` and
``set_state_for_substate``.
``StateManagerVercelBlob`` subclasses it and replaces only those two, so locking,
touched-state
tracking, substate handling and pickling stay Reflex's own code
(``StateToken.serialize`` and
``StateToken.deserialize``).

Blob is the source of truth. Vercel Blob facts that shape the layout (Python SDK
reference,
``vercel-blob`` 0.5+):

- Reads go through the CDN cache and the Python SDK cannot bypass it, and overwrites can
  be
  served stale. So a state is never overwritten: every save is a new immutable blob
  named
  ``reflex-state/<client hash>/<state hash>/<time_ns>.pkl``, and a load reads the newest
  one found
  by listing. Listing is not cached.
- Python uploads are not conditional, so two instances saving the same client at once
  would be
  last-writer-wins. A WebSocket stays pinned to one instance, so this only matters right
  after a
  reconnect that lands elsewhere, and Reflex's per-token lock already serializes events
  within
  an instance.
- The SDK has no blob expiry, so ``_purge_expired_states`` deletes versions older than
  the
  token expiration. It runs at most once per ``purge_interval`` seconds per instance.
- Operations are billed.

Runtime Cache (optional) only saves Blob operations on a cold load. Its documented
traits are
regional, ephemeral and evictable, so it is never the only copy:

- One entry per client holds a *complete snapshot*: the newest bytes of every state
  stored for
  that client. A cold load that finds it makes no Blob calls at all. A missing entry, an
  error, or
  an unreadable snapshot all mean "go to Blob", which rebuilds the snapshot.
- Every save goes to Blob first. Only then is the snapshot updated, and only if one
  exists (a
  partial snapshot would wrongly say "nothing stored"). If the update fails the entry is
  deleted,
  and the TTL bounds anything that slips through.
- Known gap, which is why the cache is opt-in: a save that lands on an instance with no
  reach to
  the cache cannot update or delete the entry other instances hold, so those instances
  can serve
  a snapshot up to ``cache_ttl`` seconds old. Blob is never stale; only the cache can
  be.
- Entries carry the tag ``reflex-state``, so ``expire_tag("reflex-state")`` flushes them
  all, for
  example after a deploy that changes state classes.

Pickle is Reflex's own state format. Anyone able to write to the store can run code in
the app,
exactly as with the disk and Redis managers, so keep the store private.
"""

from __future__ import annotations

import base64
import dataclasses
import json
import logging
import os
import time
from datetime import UTC, datetime, timedelta
from hashlib import md5
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast

from reflex.istate.manager.disk import StateManagerDisk
from reflex.state import BaseState
from reflex.utils.misc import run_in_thread
from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Iterable

    from reflex.istate.manager.token import TOKEN_TYPE, BaseStateToken, StateToken
    from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

PREFIX = "reflex-state/"
CACHE_TAG = "reflex-state"
_KEEP_VERSIONS = 1  # versions kept per state after a load; older ones are deleted
_SNAPSHOT_MEMO_TTL = (
    5.0  # seconds a client's snapshot is reused while its substates load
)
_MAX_CACHE_BYTES = (
    1_500_000  # Runtime Cache items over 2 MB are not stored; stay well under
)


@dataclasses.dataclass(frozen=True)
class BlobInfo:
    """One stored blob, as listed."""

    pathname: str
    uploaded_at: datetime


class BlobStore(Protocol):
    """The four blob operations the state manager needs. All are blocking."""

    def put(self, pathname: str, data: bytes) -> None:
        """Store ``data`` at a new ``pathname``."""
        ...

    def get(self, pathname: str) -> bytes | None:
        """Return the bytes at ``pathname``, or None if it does not exist."""
        ...

    def list(self, prefix: str) -> list[BlobInfo]:
        """List blobs whose pathname starts with ``prefix``."""
        ...

    def delete(self, pathnames: Iterable[str]) -> None:
        """Delete blobs; deleting a missing blob is not an error."""
        ...


class VercelBlobStore:
    """``BlobStore`` backed by the Vercel Blob Python SDK (synchronous API).

    Credentials resolve the way the SDK documents: on Vercel, OIDC plus
    ``BLOB_STORE_ID``;
    elsewhere ``BLOB_READ_WRITE_TOKEN``. ``access`` must match the store's access mode.
    """

    def __init__(self, access: Literal["private", "public"] = "private") -> None:
        """Create the store handle."""
        from vercel.blob import sync as blob  # noqa: PLC0415  # optional dep

        self._blob = blob
        self._access = access

    def put(self, pathname: str, data: bytes) -> None:
        """Upload a new immutable blob."""
        self._blob.put_blob(
            pathname,
            data,
            access=self._access,
            content_type="application/octet-stream",
        )

    def get(self, pathname: str) -> bytes | None:
        """Download a blob, or None if missing."""
        try:
            return self._blob.get_blob(pathname, access=self._access).body
        except self._blob.BlobNotFoundError:
            return None

    def list(self, prefix: str) -> list[BlobInfo]:
        """List blobs under ``prefix``."""
        return [
            BlobInfo(item.pathname, item.uploaded_at)
            for item in self._blob.query_blobs(prefix=prefix)
        ]

    def delete(self, pathnames: Iterable[str]) -> None:
        """Delete blobs in batches of up to 1,000 (the SDK limit)."""
        names = list(pathnames)
        for start in range(0, len(names), 1000):
            self._blob.delete_blob(names[start : start + 1000])


class DirectoryBlobStore:
    """``BlobStore`` on a local directory, for tests and offline development."""

    def __init__(self, root: str | Path) -> None:
        """Use ``root`` as the store."""
        self._root = Path(root)

    def put(self, pathname: str, data: bytes) -> None:
        """Write a new file."""
        path = self._root / pathname
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, pathname: str) -> bytes | None:
        """Read a file, or None if missing."""
        path = self._root / pathname
        return path.read_bytes() if path.is_file() else None

    def list(self, prefix: str) -> list[BlobInfo]:
        """List files under ``prefix``."""
        return [
            BlobInfo(
                path.relative_to(self._root).as_posix(),
                datetime.fromtimestamp(path.stat().st_mtime, tz=UTC),
            )
            for path in sorted(self._root.rglob("*"))
            if path.is_file()
            and path.relative_to(self._root).as_posix().startswith(prefix)
        ]

    def delete(self, pathnames: Iterable[str]) -> None:
        """Delete files, ignoring missing ones."""
        for pathname in pathnames:
            (self._root / pathname).unlink(missing_ok=True)


class StateCache(Protocol):
    """A best-effort cache of JSON values. It may forget anything at any time."""

    async def get(self, key: str) -> dict[str, Any] | None:
        """Return the cached value, or None on a miss."""
        ...

    async def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        """Store ``value`` for ``ttl`` seconds."""
        ...

    async def delete(self, key: str) -> None:
        """Remove ``key``."""
        ...


class VercelRuntimeCache:
    """``StateCache`` on Vercel Runtime Cache (``RuntimeCache``, strict mode).

    The SDK finds the real cache through the current *HTTP request's* context, which
    Reflex's
    background event tasks do not have. ``PrimeRuntimeCache`` (below) calls the SDK's
    ``prime_runtime_cache()`` while a request is in flight so later calls can reuse it.
    Strict
    mode makes an unreachable cache raise ``RuntimeCacheError`` instead of silently
    falling back
    to the SDK's private in-memory cache, which is never shared between instances.
    """

    def __init__(self) -> None:
        """Create the cache handle."""
        from vercel.cache import RuntimeCache  # noqa: PLC0415  # optional dep

        self._cache = RuntimeCache(strict=True)

    async def get(self, key: str) -> dict[str, Any] | None:
        """Read an entry; raises ``RuntimeCacheError`` if the cache is unreachable."""
        value = await run_in_thread(lambda: self._cache.get(key))
        return value if isinstance(value, dict) else None

    async def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        """Write an entry with a TTL and the flush tag."""
        await run_in_thread(
            lambda: self._cache.set(key, value, {"ttl": ttl, "tags": [CACHE_TAG]}),
        )

    async def delete(self, key: str) -> None:
        """Remove an entry."""
        await run_in_thread(lambda: self._cache.delete(key))


class PrimeRuntimeCache:
    """ASGI middleware: remember the Runtime Cache while a request context exists.

    Vercel's Python runtime attaches the cache to each request.
    ``prime_runtime_cache()`` stores
    it process-wide, so work that runs later outside any request (Reflex's event
    processor and
    its worker threads) can still reach it. Priming is cheap and a no-op where no cache
    exists.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap an ASGI app."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Prime on HTTP and WebSocket scopes, then pass through unchanged."""
        if scope["type"] in ("http", "websocket"):
            try:
                from vercel.cache import prime_runtime_cache  # noqa: PLC0415

                prime_runtime_cache()
            except Exception:
                logger.debug("Could not prime Runtime Cache", exc_info=True)
        await self.app(scope, receive, send)


class MemoryStateCache:
    """``StateCache`` in process memory, JSON round-tripped. Tests and offline."""

    def __init__(self) -> None:
        """Start empty."""
        self.entries: dict[str, tuple[float, str]] = {}
        self.calls: list[str] = []

    async def get(self, key: str) -> dict[str, Any] | None:
        """Read an entry unless it expired."""
        self.calls.append("get")
        entry = self.entries.get(key)
        if entry is None or entry[0] < time.time():
            return None
        return json.loads(entry[1])

    async def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        """Write an entry."""
        self.calls.append("set")
        self.entries[key] = (time.time() + ttl, json.dumps(value))

    async def delete(self, key: str) -> None:
        """Remove an entry."""
        self.calls.append("delete")
        self.entries.pop(key, None)


def blob_store_from_env() -> BlobStore | None:
    """Pick a store from the environment, or None when Blob is not configured.

    ``REFLEX_BLOB_LOCAL_DIR`` selects the directory store (tests, offline). Otherwise a
    Vercel
    Blob store is used when ``BLOB_STORE_ID`` or ``BLOB_READ_WRITE_TOKEN`` is set.
    ``BLOB_ACCESS`` ("private" by default) must match the store's access mode.
    """
    if local_dir := os.environ.get("REFLEX_BLOB_LOCAL_DIR"):
        return DirectoryBlobStore(local_dir)
    if os.environ.get("BLOB_STORE_ID") or os.environ.get("BLOB_READ_WRITE_TOKEN"):
        access = os.environ.get("BLOB_ACCESS", "private")
        if access not in ("private", "public"):
            msg = f"BLOB_ACCESS must be 'private' or 'public', got {access!r}"
            raise ValueError(msg)
        return VercelBlobStore(cast("Literal['private', 'public']", access))
    return None


def runtime_cache_mode() -> str:
    """The resolved ``REFLEX_RUNTIME_CACHE`` mode: ``vercel``, ``memory`` or ``off``.

    On by default on Vercel (``VERCEL`` set); off elsewhere, where the SDK would silently
    use a private in-memory cache. Set ``REFLEX_RUNTIME_CACHE=off`` to disable. A cached
    snapshot can be stale for up to its TTL if a save lands on an instance that cannot
    reach the cache (see the module docstring).
    """
    default = "vercel" if os.environ.get("VERCEL") else "off"
    return os.environ.get("REFLEX_RUNTIME_CACHE") or default


def state_cache_from_env() -> StateCache | None:
    """Pick a cache from ``REFLEX_RUNTIME_CACHE`` (see ``runtime_cache_mode``)."""
    mode = runtime_cache_mode()
    if mode == "vercel":
        return VercelRuntimeCache()
    if mode == "memory":
        return MemoryStateCache()
    if mode == "off":
        return None
    msg = f"REFLEX_RUNTIME_CACHE must be 'vercel', 'memory' or 'off', got {mode!r}"
    raise ValueError(msg)


# One state, as held in a snapshot: (blob pathname, serialized bytes).
Snapshot = dict[str, tuple[str, bytes]]


@dataclasses.dataclass
class StateManagerVercelBlob(StateManagerDisk):
    """Disk state manager semantics with Vercel Blob as the disk, cache in front."""

    store: BlobStore = dataclasses.field(default=None)  # pyright: ignore[reportAssignmentType]

    # Optional Runtime Cache in front of Blob, and how long its entries live (seconds).
    cache: StateCache | None = None
    cache_ttl: int = 300

    # Minimum seconds between expiry sweeps on one instance.
    purge_interval: float = 3600.0

    # Log where each client's snapshot came from (cache or blob). Warning level, because
    # Vercel
    # drops INFO from Python Functions.
    debug: bool = False

    _last_version: dict[str, str] = dataclasses.field(default_factory=dict, init=False)
    # Older versions seen while building a snapshot, deleted only after the newest one
    # has been
    # read back successfully (state folder -> pathnames). Never delete a fallback on
    # trust.
    _stale: dict[str, list[str]] = dataclasses.field(default_factory=dict, init=False)
    # client folder -> (monotonic time, snapshot); shared by the substate loads of one
    # cold start.
    _snapshots: dict[str, tuple[float, Snapshot]] = dataclasses.field(
        default_factory=dict,
        init=False,
    )
    _last_purge: float = dataclasses.field(default=0.0, init=False)
    _cache_warned: bool = dataclasses.field(default=False, init=False)

    def _cache_problem(self, message: str) -> None:
        """Log a cache failure at warning level once per instance, then quietly."""
        if self._cache_warned:
            logger.debug(message)
        else:
            self._cache_warned = True
            logger.warning(
                "%s (further cache problems on this instance are logged at debug)",
                message,
            )

    @override
    def __post_init__(self) -> None:
        """Skip the parent's local-directory setup; there is no directory."""
        if self.store is None:
            msg = "StateManagerVercelBlob needs a store"
            raise ValueError(msg)
        # Postpone the first sweep by a full interval so a cold start does not list the
        # store.
        self._last_purge = time.time()

    # ---- naming
    # -----------------------------------------------------------------------------

    @staticmethod
    def _client_hash(token: StateToken[Any]) -> str:
        return md5(token.ident.encode()).hexdigest()  # noqa: S324  # nosec B324

    @staticmethod
    def _state_hash(token: StateToken[Any]) -> str:
        """Hashed the same way Reflex names its disk files."""
        return md5(str(token).encode()).hexdigest()  # noqa: S324  # nosec B324

    @classmethod
    def _client_prefix(cls, token: StateToken[Any]) -> str:
        """Blob folder holding every state of one client."""
        return f"{PREFIX}{cls._client_hash(token)}/"

    @classmethod
    def _token_prefix(cls, token: StateToken[Any]) -> str:
        """Blob folder for one state of one client."""
        return f"{cls._client_prefix(token)}{cls._state_hash(token)}/"

    @classmethod
    def _cache_key(cls, token: StateToken[Any]) -> str:
        return f"{CACHE_TAG}:{cls._client_hash(token)}"

    # ---- snapshot: cache first, Blob as the source of truth
    # -----------------------------------

    @staticmethod
    def _encode(snapshot: Snapshot) -> dict[str, Any]:
        return {
            "v": 1,
            "states": {
                state: {"p": pathname, "d": base64.b64encode(data).decode("ascii")}
                for state, (pathname, data) in snapshot.items()
            },
        }

    @staticmethod
    def _decode(value: dict[str, Any]) -> Snapshot | None:
        """Parse a cached entry; anything unexpected is a miss."""
        try:
            if value.get("v") != 1:
                return None
            return {
                state: (entry["p"], base64.b64decode(entry["d"]))
                for state, entry in value["states"].items()
            }
        except Exception:  # noqa: BLE001
            return None

    def _build_snapshot_sync(self, token: StateToken[Any]) -> Snapshot:
        """Blocking: list the client's folder, then fetch each state's newest blob.

        Older versions are remembered in ``_stale``, not deleted: the newest might be
        unreadable.
        """
        by_state: dict[str, list[BlobInfo]] = {}
        for blob in self.store.list(self._client_prefix(token)):
            by_state.setdefault(blob.pathname.rsplit("/", 2)[-2], []).append(blob)
        snapshot: Snapshot = {}
        for state, versions in by_state.items():
            newest_first = sorted(versions, key=lambda b: b.pathname, reverse=True)
            for blob in newest_first:
                data = self.store.get(blob.pathname)
                if (
                    data is not None
                ):  # None: deleted between list and get; try the next newest
                    snapshot[state] = (blob.pathname, data)
                    older = [v.pathname for v in newest_first[_KEEP_VERSIONS:]]
                    if older:
                        self._stale[f"{self._client_prefix(token)}{state}/"] = older
                    break
        return snapshot

    async def _snapshot(self, token: StateToken[Any]) -> Snapshot:
        """The client's complete snapshot, from memo, then Runtime Cache, then Blob."""
        client = self._client_prefix(token)
        now = time.monotonic()
        memo = self._snapshots.get(client)
        if memo is not None and now - memo[0] <= _SNAPSHOT_MEMO_TTL:
            return memo[1]

        snapshot: Snapshot | None = None
        source = "blob"
        if self.cache is not None:
            try:
                cached = await self.cache.get(self._cache_key(token))
                snapshot = None if cached is None else self._decode(cached)
                source = "cache"
            except Exception:  # noqa: BLE001
                self._cache_problem("Runtime Cache read failed; using Blob")
        if snapshot is None:
            source = "blob"
            snapshot = await run_in_thread(lambda: self._build_snapshot_sync(token))
            await self._cache_store(token, snapshot)
        self._snapshots[client] = (now, snapshot)
        if self.debug:
            logger.warning(
                "blob_state snapshot source=%s client=%s states=%d",
                source,
                self._client_hash(token)[:8],
                len(snapshot),
            )
        return snapshot

    async def _cache_store(self, token: StateToken[Any], snapshot: Snapshot) -> None:
        """Best effort: write the snapshot, or delete the entry (never stale)."""
        if self.cache is None:
            return
        key = self._cache_key(token)
        try:
            value = self._encode(snapshot)
            if len(json.dumps(value)) > _MAX_CACHE_BYTES:
                await self.cache.delete(key)
                return
            await self.cache.set(key, value, self.cache_ttl)
        except Exception:  # noqa: BLE001
            self._cache_problem("Runtime Cache write failed; dropping the entry")
            try:
                await self.cache.delete(key)
            except Exception:  # noqa: BLE001
                self._cache_problem(
                    "Runtime Cache delete failed; TTL will expire the entry",
                )

    async def _cache_record_save(
        self,
        token: StateToken[Any],
        pathname: str,
        data: bytes,
    ) -> None:
        """After Blob has the new version, fold it into the cached snapshot."""
        if self.cache is None:
            return
        key = self._cache_key(token)
        try:
            cached = await self.cache.get(key)
            snapshot = None if cached is None else self._decode(cached)
            if snapshot is None:
                # Unknown completeness: leave absent so the next cold load rebuilds.
                return
            snapshot[self._state_hash(token)] = (pathname, data)
            await self._cache_store(token, snapshot)
        except Exception:  # noqa: BLE001
            self._cache_problem("Runtime Cache update failed; dropping the entry")
            try:
                await self.cache.delete(key)
            except Exception:  # noqa: BLE001
                self._cache_problem(
                    "Runtime Cache delete failed; TTL will expire the entry",
                )

    # ---- Blob
    # ----------------------------------------------------------------------------------

    def _load_sync(self, token: StateToken[TOKEN_TYPE]) -> TOKEN_TYPE | None:
        """Blocking slow path: newest *readable* version of one state, from Blob."""
        versions = sorted(
            self.store.list(self._token_prefix(token)),
            key=lambda b: b.pathname,
            reverse=True,
        )
        for version in versions:
            data = self.store.get(version.pathname)
            if data is None:
                continue
            try:
                state = token.deserialize(data=data)
            except Exception:
                logger.exception("Skipping unreadable state blob %s", version.pathname)
                continue
            stale = [v.pathname for v in versions[_KEEP_VERSIONS:]]
            if stale:
                self._delete_quietly(stale)
            return state
        return None

    def _delete_quietly(self, pathnames: list[str]) -> None:
        """Best-effort cleanup; a failure only leaves extra versions behind."""
        try:
            self.store.delete(pathnames)
        except Exception:
            logger.warning("Could not delete old state blobs", exc_info=True)

    def _save_sync(self, substate_token: StateToken[Any], data: bytes) -> str:
        """Blocking save: write a new version, drop this instance's previous one."""
        prefix = self._token_prefix(substate_token)
        pathname = f"{prefix}{time.time_ns():020d}.pkl"
        self.store.put(pathname, data)
        previous = self._last_version.get(prefix)
        self._last_version[prefix] = pathname
        if previous:
            self._delete_quietly([previous])
        return pathname

    # ---- Reflex's two storage methods
    # ----------------------------------------------------------

    @override
    async def load_state(self, token: StateToken[TOKEN_TYPE]) -> TOKEN_TYPE | None:
        """Load a state from the client's snapshot, falling back to Blob."""
        entry = (await self._snapshot(token)).get(self._state_hash(token))
        if entry is None:
            return None  # the snapshot is complete, so nothing is stored for this state
        try:
            state = token.deserialize(data=entry[1])
        except Exception:
            logger.exception(
                "Unreadable snapshot entry %s; reading Blob directly",
                entry[0],
            )
            return await run_in_thread(lambda: self._load_sync(token))
        if older := self._stale.pop(self._token_prefix(token), None):
            # The newest version is readable, so the older ones are no longer needed.
            await run_in_thread(lambda: self._delete_quietly(older))
        return state

    @override
    async def set_state_for_substate(
        self,
        token: StateToken[TOKEN_TYPE],
        substate: TOKEN_TYPE,
    ) -> None:
        """Save a changed (touched) substate, then recurse into its substates."""
        if token.get_and_reset_touched_state(substate):
            data = token.serialize(substate)
            if data:
                substate_token = token.with_cls(type(substate))
                pathname = await run_in_thread(
                    lambda: self._save_sync(substate_token, data),
                )
                # Blob has it; now update (never replace) what the cache and memo hold.
                self._snapshots.pop(self._client_prefix(substate_token), None)
                await self._cache_record_save(substate_token, pathname, data)

        if isinstance(substate, BaseState):
            base_token = cast("BaseStateToken", token)
            for child in substate.substates.values():
                await self.set_state_for_substate(base_token, child)

    @override
    def _purge_expired_states(self) -> None:
        """Delete state versions not written within the token expiration (throttled)."""
        now = time.time()
        if now - self._last_purge < self.purge_interval:
            return
        self._last_purge = now
        cutoff = datetime.now(tz=UTC) - timedelta(seconds=self.token_expiration)
        try:
            expired = [
                b.pathname for b in self.store.list(PREFIX) if b.uploaded_at < cutoff
            ]
        except Exception:
            logger.warning("Could not list state blobs for expiry", exc_info=True)
            return
        if expired:
            self._delete_quietly(expired)
