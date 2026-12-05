# Verifying the Vercel deploy in a real browser

Runbook for issue #105 (sibling of the Modal check in #94). `curl` only proves
`/ping`, the page and a WebSocket handshake; state and assets need a browser.

1. Open the deployed URL in a real browser with DevTools > Network open
   (preserve log on). Wait a few seconds for the WebSocket to connect.
2. Change state (click the counter a few times) and reload: the value stays.
3. Redeploy (`vercel deploy --prod` or push to the production branch), then
   reload without clearing storage. The counter must come back: state lives in
   Vercel Blob (`blob_state.py`), not in process memory.
4. In the Network tab, confirm no failed (4xx/5xx/blocked) requests for
   `/_next`, `/_static`, `/assets` or the `/_event` WebSocket.

## Results

| Date | Target | Browser | Outcome |
| --- | --- | --- | --- |
| #102 | https://elvis.email | Chrome (desktop) | Two runs, redeploy, reload, third run: counter kept (3); no failed requests. |

Not yet verified: Safari, Firefox and mobile devices. Add a row per run; do
not record a browser here that was not actually tested.
