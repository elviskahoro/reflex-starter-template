# Deploying to Modal

Two ways to run this app on [Modal](https://modal.com), next to the Railway setup
(`Dockerfile`, `DEPLOYMENT.md`). Each deploys as its own Modal app and scales to zero.
Both run Reflex under Granian with one worker, and keep visitor state in a Modal Dict
(`REFLEX_STATE_DICT`, default `<app_name>-state` from `rxconfig.py`, i.e. `web-state`) so it survives a container replacement.

Install the client once: `uv tool install "modal[api-proxy-support]"`, then `modal token new`.
The Modal client is not an app dependency; do not add it to `pyproject.toml`.

```bash
cd deploy/modal
modal deploy modal_app_server.py   # variant 3: server + front door
modal deploy modal_app_proxy.py    # variant 4: server + proxy
```

## Choosing a variant

| Question | Variant 3 (`modal_app_server.py`) | Variant 4 (`modal_app_proxy.py`) |
| --- | --- | --- |
| Visitors reopen old tabs or bookmarks after a couple of minutes? | No, or always via one shared link | **Yes** |
| Own domain, or one stable address in the browser? | No | **Yes** (proxy is an `asgi_app`; custom domain needs Modal Team/Enterprise; see below) |
| Raw speed, or mostly static pages? | **Yes** (~0.21 s median per request) | No (~0.6 s) |
| Many visitors holding live websockets? | **Yes** | Careful: each websocket holds one proxy call, ~100 per container, 3 containers |
| Internal tool or demo you hand out yourself? | **Yes** | Works, slower for little gain |
| Public site for people you do not control? | Only if the front door link is the only one shared | **Yes** |

- Public-facing and unsure: variant 4. Internal, demo, or latency-sensitive: variant 3.
- Variant 3: share the front door (`*.modal.run`), not the Server (`*.modal.direct`).
  An expired session shows a plain Modal `404 Unknown or expired session`.
  Variant 4: share the proxy address; it starts a new session and retries once.
- Both read and write the same Dict, so a visitor's state follows them between variants.
- No per-visitor state needed: either works; prefer variant 3 and drop `REFLEX_STATE_DICT`.

## Custom domain: pick a path (variant 4 only)

Modal routes a request by its `Host` header. It only accepts its own `*.modal.run` host
or a domain registered on your Modal workspace. So a custom domain needs one of three
things. Pick by plan; do not mix them on one hostname.

| Path | You need | Code to maintain | Extra hop | Status |
| --- | --- | --- | --- | --- |
| **A. Modal native** (`custom_domains=`) | Modal **Team** or Enterprise | none | no | Documented, not yet live-tested |
| **B. Cloudflare Worker** | Any Cloudflare plan (Free works), zone on Cloudflare | `cloudflare_worker.js` | yes | **Verified** (Free: page, websocket, post-expiry request) |
| **C. Cloudflare Origin Rule** (Host override) | Cloudflare **Enterprise** zone | none | yes | **Cannot be tested on Free**: the API answers `not entitled to use the HostHeader override`. Cloudflare docs: Host/SNI/resolve overrides are Enterprise only |

Decision for agents and humans:
1. Modal Team plan available? Use **A**.
2. Else, domain on Cloudflare (any plan)? Use **B**. Paying for Cloudflare Pro/Business
   does not unlock C.
3. Enterprise Cloudflare zone and you want no Worker code? **C** (untested here).
4. None of these? Use the `*.modal.run` address.

### A. Modal native (Team or Enterprise)

1. Register the domain at `modal.com/settings/custom-domains`. Pick the region the proxy
   runs in (see its `*.modal.run` URL, e.g. `us-east`), not `Default`: a mismatch gives a 404
   `invalid function call`.
2. Create the CNAME Modal shows (e.g. `app` -> `cname.us-east.modal.domains`), DNS-only
   (unproxied) so Modal can issue the certificate.
3. `REFLEX_CUSTOM_DOMAINS=app.example.com modal deploy modal_app_proxy.py`.

Skipping step 1 fails the deploy with `Registered domain matching ... not found`.

### B. Cloudflare Worker (works on Free)

One re-runnable command deploys the proxy, then creates the proxied `CNAME`, the Worker
(`cloudflare_worker.js`, `ORIGIN` filled in) and the route `app.<zone>/*`. The Worker
rewrites the URL hostname to the `*.modal.run` host, so `fetch()` sends the `Host` Modal
expects; websocket upgrades pass through.

```bash
export CLOUDFLARE_API_TOKEN=...   # Zone:DNS:Edit, Zone:Read, Workers Scripts:Edit, Workers Routes:Edit
uv run --with "modal[api-proxy-support]" python deploy/modal/deploy_cloudflare_front.py app.example.com
```

Add `--origin <proxy>.modal.run` to skip the Modal deploy. First request takes ~20 s.
The zone must already be on Cloudflare; the token only sees zones it was granted.
The `*.modal.run` address keeps working.

### C. Cloudflare Origin Rule (Enterprise only, untested)

A proxied `CNAME` to the `*.modal.run` host plus an Origin Rule (phase
`http_request_origin`, action `route`) with `host_header` set to that host, and the SNI
override set to match. Needs Enterprise: on Free the API rejects it. Not implemented in
`deploy_cloudflare_front.py`.

- Two apps in one workspace must not share a Dict: change `app_name` in `rxconfig.py`, or set
  `REFLEX_STATE_DICT` when running `modal deploy`. Both variants of one project share the Dict on purpose.

## Backend URL (`REFLEX_API_URL`)

One rule for Modal and Vercel: **the exported frontend needs `REFLEX_API_URL` only when the
backend is not on the page's own https origin.** Reflex bakes `http://localhost:8000` into the
export by default, and its client (`getBackendURL` in `state.js`) rewrites a `localhost`
backend host to the page's hostname, switches to `https`/`wss` and drops the port when the
page is served over https. So a same-origin https deploy works with no variable.
Verified in the pinned Reflex 0.10.1: `reflex_base/.templates/web/utils/state.js`
`getBackendURL` does this for any host in `SAME_DOMAIN_HOSTNAMES`.

- Modal (both variants): the page and backend share one `*.modal.run` / `*.modal.direct` /
  proxy origin over https, so the export sets nothing. Do not add it.
- Vercel: `scripts/vercel_build.py` sets it to the deployment's own origin anyway. That is
  explicit and keeps working if the host is not rewritten (plain http, a non-default port,
  a different origin); an existing `REFLEX_API_URL` still wins, e.g. for a custom domain.
- Set it yourself at export time if the backend lives on another origin or the page is not
  served over https.

Derived from reading Reflex's client source; the Vercel notes' `localhost:8000` finding was
not reproduced here.

## Constraints

- One Granian worker (more needs Redis). Each Server, front door and proxy is capped at 3
  containers; sessions end after 120 s idle. Both variants are public with no login.
- Images target Modal image builder `2026.10` (Debian 13, client >= 1.6.3, Python 3.11+). Set it
  under the workspace/environment image builder settings in Modal; images rebuild on next deploy.
- `server_entry.py` assigns Reflex's private `_state_manager` (no public hook). Re-check
  after a Reflex upgrade; `tests/test_modal_state.py` should catch a break.
- A Dict value is limited to 100 MiB (Modal recommends < 5 MiB), entries expire after
  7 days idle, and concurrent saves of one visitor are last-writer-wins.
- Cold starts measured at ~10 s (variant 3) and ~18 s (variant 4), mostly Modal.
- `modal_app_proxy.py` repeats `modal_app_server.py`'s image on purpose (Modal does not
  mount sibling modules); change both together.
- The images are built from the repo root and its `uv.lock`; the export lands in `/srv`,
  the app in `/app`.
- Not verified: memory snapshots with Granian, many simultaneous
  websockets on the proxy, real-device browsers.

## Backend URL rule (issue #109)

One rule for every deploy target: **the exported frontend must reach the backend on its
own origin.** Reflex bakes `api_url` (default `http://localhost:8000`) into the export.
Reflex's `getBackendURL` (`.templates/web/utils/state.js`) rewrites a `localhost`-style
host to the page's hostname at runtime and, on https, drops the port, so a same-origin
https deploy works with the default and needs no `REFLEX_API_URL`. That rewrite is why
the Modal image runs a plain `reflex export --frontend-only`.

Modal serves frontend and backend from one https origin (variant 3 via `server_entry.py`, variant 4 via the proxy), so it relies on the rewrite.

Set `REFLEX_API_URL` at build time only when the backend is NOT at the page's
origin (different host or port). The checked behaviour comes from Reflex 0.6.x source;
re-check `state.js` after a Reflex upgrade (pinned 0.10.1 not inspected here).

## Custom domain (variant 4)

Findings from reading the code (issue #108). No live deploy was made: that needs a
Modal Team/Enterprise workspace and a CNAME on a zone we control (e.g. a subdomain of
`elvis.email`, Cloudflare DNS, DNS-only/unproxied so Modal can issue the certificate).

- Modal side: `REFLEX_CUSTOM_DOMAINS=app.example.com modal deploy modal_app_proxy.py`
  passes `custom_domains=` to `@modal.asgi_app`. Free/Starter plans cannot use it.
- Host handling: `proxy_core.HOP_BY_HOP` drops the visitor's `Host` header before the
  upstream call, so the custom hostname never reaches the Server and cannot break
  routing there. Variant 3 has no such hook (Server URLs are `*.modal.direct`).
- Open item: confirm in a real deploy that Reflex's baked-in API URL and the websocket
  Origin check accept the custom hostname.

## Sandbox and agent notes

1. Plain `modal` fails with a `python-socks` ImportError behind an HTTP proxy; use the
   `api-proxy-support` extra.
2. Allow-list `api.modal.com`, `modal.com`, then each deployed host exactly
   (`*.modal.run`, `*.modal.direct`), or checks return `000` or a proxy 403.
3. Non-interactive login: `script -qc "modal token new --no-verify" /tmp/modal-login.log </dev/null >/dev/null 2>&1 &`,
   read the `https://modal.com/token-flow/...` link from the log, hand it to the account
   owner, confirm with `modal profile current`. Never print or commit `~/.modal.toml`.
4. `modal app stop <app> --yes` needs `--yes` when non-interactive. "No changes detected"
   on redeploy is normal; old containers can answer for a few minutes after a deploy.
5. Verify in a real browser, not only `curl`: open the app, wait ~7 s for the websocket,
   change some state, replace the Server container, reload, expect the state back. For
   variant 4, also let the 120 s session expire and return on the same address.
   Playwright's Chromium needs `proxy: { server: process.env.HTTPS_PROXY }` in a sandbox.
   `scripts/verify_modal_state.py` automates this on the index page (the `/bombadil` page
   resets its state on every load, so it cannot show restoration):
   `uv run scripts/verify_modal_state.py <url> <app-name> [--expire]`. Use the proxy address
   or the variant 3 front door (`https://<workspace>--<app>-front-door.<region>.modal.run`);
   the `*.modal.direct` Server address answers 401. Verified on `elviskahoro`'s workspace:
   both variants restore state after a container replacement, and the proxy after expiry.

## Tests

`uv run pytest -q` runs `tests/test_modal_state.py`, `tests/test_frontend_files.py` and
`tests/test_proxy_core.py` (pytest's `pythonpath` includes this folder).

## Type checking

pyrefly covers `deploy/modal` (see `pyrefly.toml`). pyright does not: its strict mode
flags Modal's untyped decorators. The one `_state_manager` assignment keeps its inline ignore.

## Hosting

The template's reference deployments live in the repo owner's Modal workspace, without a
custom domain.

## Concurrent saves of one visitor across containers

A Modal Dict has no compare-and-set, so two containers saving the same visitor
are last-writer-wins. `tests/test_modal_state.py` reproduces a move between
containers: container A caches the visitor's state, B saves a newer one, and A
saves from its stale cache. Outcome: one increment is lost (the count ends one
lower than the number of events), but the stored entry is always one writer's
complete state, never a mix, and later containers continue from it. Sticky
Sessions make this rare; it is not prevented.
