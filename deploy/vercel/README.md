# Deploying to Vercel (agent guide)

One Vercel project serves the page and the Reflex WebSocket backend from a single Python
Function (`app.py`). Visitor state lives in Vercel Blob with a Runtime Cache in front, both
**on by default**: nothing to remember. Ported from `SanhedrinTech/bristol-ventures`
`projects/reflex-vercel` (its `NOTES.md` has the long history).

## One command

```bash
export VERCEL_TOKEN="$(infisical secrets get VERCEL_TOKEN --token "$INFISICAL_TOKEN_AI" \
  --projectId "$INFISICAL_PROJECT_ID_AI" --env dev --path /<repo-owner> --plain --silent)"
uv run python scripts/vercel_deploy.py --project <project> --scope <team-slug> \
  [--domain example.com]
```

It links `.vercel/project.json`, connects a private Blob store if none is connected, attaches
the domain and pins `REFLEX_API_URL` when `--domain` is given, runs `vercel deploy --prod`,
and smoke-tests `/ping` plus a WebSocket handshake. Every step is safe to repeat. Never print
the token. `--skip-deploy` stops after setup.

## What each piece does

| Piece | Where | Notes |
| --- | --- | --- |
| Entrypoint | `app.py`, `[tool.vercel] entrypoint = "app:app"` | Sets `/tmp` work dirs and prod mode before importing Reflex. |
| Build | `scripts/vercel_build.py` | Exports the frontend into `frontend_dist/`; bakes the backend URL in. |
| Config | `vercel.json` | `maxDuration` 300 and `includeFiles` for the export and `deploy/`. |
| State | `deploy/vercel/blob_state.py` | Blob is the source of truth; new immutable object per save. |
| Cache | same file | Runtime Cache, default on when `VERCEL` is set; `REFLEX_RUNTIME_CACHE=off` opts out. |
| Static files | `deploy/modal/frontend_files.py` | Shared with Modal: fresh HTML after a redeploy, no slashless redirect. |
| Redis | `REDIS_URL` | If set, Reflex's native Redis manager replaces Blob. Untested here. |

Environment variables (all optional): `REFLEX_RUNTIME_CACHE` (`vercel`|`memory`|`off`),
`RUNTIME_CACHE_TTL_SECONDS` (300), `BLOB_STATE_DEBOUNCE_SECONDS` (0 = write through),
`BLOB_STATE_DEBUG=1` (logs whether each cold load came from cache or blob), `REFLEX_API_URL`
(overrides the baked-in backend URL).

## Custom domain

1. `--domain example.com` adds it to the project and sets `REFLEX_API_URL=https://example.com`
   for production (the frontend bakes its backend URL in at build time, so this must match).
2. DNS, **DNS-only (not proxied)** so Vercel can issue the certificate: apex `A 76.76.21.21`,
   or subdomain `CNAME cname.vercel-dns.com`. With Cloudflare, create the record through the
   API with `proxied: false`. If the zone also serves mail, prefer a subdomain.
3. The script redeploys, so the new URL is in the build. Check `https://<domain>/ping`.

## Verify (do not skip)

- `/ping` 200 and a WebSocket handshake. The path is `/_event/` and needs an `Origin` header;
  without them you get a 403.
- Real browser: run the demo twice, redeploy, reload, run again, expect the count to continue.
  The request text sits in a collapsed element: wait for "attached", not "visible".
- Read logs: `vercel logs --environment production --since 10m --no-follow --limit 300`
  (JSON lines). `BLOB_STATE_DEBUG=1` shows `snapshot source=cache|blob`; the line "Falling back
  to in-memory cache" means the cache is not reaching Vercel.

## Gotchas

- Previews have no Blob store: state is in instance memory. Blob is connected to production
  only.
- New Vercel projects have Deployment Protection on; `vercel curl <url>` bypasses it but also
  creates a bypass secret on the project. Turning protection off is the owner's call.
- A Function filesystem is read-only except `/tmp`; `public/` created at build time is not
  served.
- WebSockets close at the Function's max duration (300 s); clients reconnect, possibly to
  another instance, so durable state must be external.
- Saves are last-writer-wins across instances, and the cache can serve a snapshot up to its TTL
  old if a save lands on an instance that cannot reach it. Set `REFLEX_RUNTIME_CACHE=off` if
  that matters more than saving Blob reads. Untested at scale (#106).
- `app.py` assigns Reflex's private `_state_manager`; recheck after a Reflex upgrade.
- `uv` ignores packages newer than 7 days (`exclude-newer`); a freshly released dependency may
  not resolve.
- Creating a Blob store, removing env vars and disabling protection are owner decisions. The
  script creates a store only when none is connected.

## Related

`DEPLOYMENT.md` (Railway), `deploy/modal/README.md` (Modal), issues #105 to #110.
