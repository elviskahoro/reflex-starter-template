# Bombadil

[Bombadil](https://github.com/antithesishq/bombadil) explores the `/bombadil`
fixtures page and checks the properties in `specification.ts`.

## What the spec uses

- **Properties:** invariants (`counterInRange`, `maxNotifications`), guarantees
  (`errorClearsOnSuccess`), liveness (`loadingEnds`, `dataAppearsAfterLoading`,
  via `eventually().within()`), and the `noResourceLeak` extra (DOM growth).
  Default `noHttpErrorCodes` / `noUnhandledPromiseRejections` stay on;
  `noUncaughtExceptions` / `noConsoleErrors` are re-implemented to ignore only
  Reflex's known SSR hydration messages (`KNOWN_NOISE`).
- **Actions:** `weighted()` mix of default clicks/inputs/scroll plus custom
  actions (`fillName`, `notifyBurst`) that reach deep states quickly.
- **Bug injection:** `?bug=counter|notifications|form|leak` breaks one fixture.
  CI requires Bombadil to catch every one, so a spec that loses its teeth fails.
  Each bug run retries up to `ATTEMPTS` (default 3) fresh random explorations
  rather than replaying committed traces (which rot on any fixture/spec edit),
  so a rare unlucky miss does not turn CI red.
- **Shrinking/reproducing:** with `SHRINK=1` (set for every bug task in CI) `run.sh`
  first checks the violation replays, then shrinks the trace, each capped at
  `SHRINK_TIMEOUT` (default 5m) and never failing the job. `shrink` is
  experimental and depends on replay; flaky replay (websocket timing, real-time
  delays) makes it stall, which is why the replay check logs a warning;
  reproduce with `bombadil browser test --reproduce=<trace> <url> bombadil/specification.ts`.

## Run (one command)

```bash
rwx sandbox exec -- bombadil/local.sh [healthy|counter|notifications|form|leak]
```

`local.sh` exports the frontend, serves it with Caddy, and runs Bombadil.
Chrome is a pinned Chrome for Testing build (version and sha256 in
`.rwx/bombadil.yml` and `.rwx/sandbox.yml`; bump both together).

## Run (manual steps)

```bash
npm install                      # @antithesishq/bombadil (types + CLI)
bombadil/serve.sh                # needs an exported frontend in /srv and caddy; see .rwx/bombadil.yml
bombadil/run.sh healthy          # expect no violations
bombadil/run.sh index            # real index page (/), default properties/actions
bombadil/run.sh account          # signed-out /account page (specification-account.ts)
bombadil/run.sh counter          # expect a violation (also: notifications, form, leak)
bombadil browser inspect bombadil-output/counter
```

Reflex's dev bundle renders too slowly for Bombadil, so test the exported build.

## RWX

`rwx run .rwx/bombadil.yml --wait` runs `bombadil-healthy`, `bombadil-index` (the real `/` page, `specification-index.ts`), `bombadil-account` (the signed-out `/account` page, `specification-account.ts`) plus one
`bombadil-bug-*` task per injected defect, in parallel; traces are artifacts.
It also runs on PRs to `main`. `.rwx/sandbox.yml` is a persistent sandbox with
Chrome and Bombadil installed (`rwx sandbox exec -- <cmd>`).
