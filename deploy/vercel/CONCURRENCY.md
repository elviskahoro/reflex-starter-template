# Vercel state notes

`vercel_dict.reflex_state` keeps Reflex client state in Vercel Blob, optionally fronted by Runtime Cache.
Concurrency behaviour, as pinned by `tests/test_blob_state.py` (issue #106):

- **Blob saves are last-writer-wins.** Two Function instances that load one visitor from the
  same base and save at the same time both succeed. The newest blob wins and the other update is
  lost (two bumps from count 1 end at 2). Nothing is corrupted: each save is a new immutable
  blob, and loads read the newest. Reflex's per-token lock only serializes events inside one
  instance; a WebSocket is pinned to one instance, so overlap needs a reconnect that lands on
  another instance while the old one is still saving.
- **Non-overlapping saves never lose updates.** A cold instance always starts from the latest
  blob.
- **Runtime Cache can be stale for up to `cache_ttl` (300 s default).** A save on an instance
  that cannot reach the cache updates only Blob; other instances keep serving the old snapshot
  until the entry expires. After expiry, or with the cache off, loads are current. This is why
  `REFLEX_RUNTIME_CACHE=off` disables it (on by default on Vercel).

These are measured on the directory-backed store with interleaved asyncio instances, not live
Vercel instances; Blob list/put timing on Vercel can only widen the overlap window.
