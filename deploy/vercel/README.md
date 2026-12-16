# Verifying the Vercel deploy in a real browser

Runbook for issue #105 (sibling of the Modal check in #94). `curl` only proves
`/ping`, the page and a WebSocket handshake; state and assets need a browser.

1. Open the deployed URL in a real browser with DevTools > Network open
   (preserve log on). Wait a few seconds for the WebSocket to connect.
2. Change state (click the counter a few times) and reload: the value stays.
3. Redeploy (`vercel deploy --prod` or push to the production branch), then
   reload without clearing storage. The counter must come back: state lives in
   Vercel Blob (`vercel_dict.reflex_state` (PyPI `vercel-dict`)), not in process memory.
4. In the Network tab, confirm no failed (4xx/5xx/blocked) requests for
   `/_next`, `/_static`, `/assets` or the `/_event` WebSocket.

## Backend URL rule (issue #109)

One rule for every deploy target: **the exported frontend must reach the backend on its
own origin.** Reflex bakes `api_url` (default `http://localhost:8000`) into the export.
Reflex's `getBackendURL` (`.templates/web/utils/state.js`) rewrites a `localhost`-style
host to the page's hostname at runtime and, on https, drops the port, so a same-origin
https deploy works with the default and needs no `REFLEX_API_URL`. That rewrite is why
the Modal image runs a plain `reflex export --frontend-only`.

Vercel is also same-origin, but `scripts/vercel_build.py` sets `REFLEX_API_URL` per deployment (production domain or the preview's `VERCEL_URL`; an explicit project env var wins) so the URL is explicit and never depends on the runtime rewrite.

Set `REFLEX_API_URL` at build time only when the backend is NOT at the page's
origin (different host or port). The checked behaviour comes from Reflex 0.6.x source;
re-check `state.js` after a Reflex upgrade (pinned 0.10.1 not inspected here).

## Results

| Date | Target | Browser | Outcome |
| --- | --- | --- | --- |
| #102 | https://elvis.email | Chrome (desktop) | Two runs, redeploy, reload, third run: counter kept (3); no failed requests. |

Not yet verified: Safari, Firefox and mobile devices. Add a row per run; do
not record a browser here that was not actually tested.
