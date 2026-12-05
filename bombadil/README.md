# Bombadil

[Bombadil](https://github.com/antithesishq/bombadil) explores the `/bombadil`
fixtures page and checks the properties in `specification.ts`.

## What the spec uses

- **Properties:** invariants (`counterInRange`, `maxNotifications`), guarantees
  (`errorClearsOnSuccess`), liveness (`loadingEnds`, `dataAppearsAfterLoading`,
  via `eventually().within()`), and the `noResourceLeak` extra (DOM growth).
  Default `noHttpErrorCodes` / `noUnhandledPromiseRejections` stay on.
- **Actions:** `weighted()` mix of default clicks/inputs/scroll plus custom
  actions (`fillName`, `notifyBurst`) that reach deep states quickly.
- **Bug injection:** `?bug=counter|notifications|form|leak` breaks one fixture.
  CI requires Bombadil to catch every one, so a spec that loses its teeth fails.
- **Shrinking/reproducing:** with `SHRINK=1` (set for every bug task in CI) `run.sh`
  first checks the violation replays, then shrinks the trace, each capped at
  `SHRINK_TIMEOUT` (default 5m) and never failing the job. `shrink` is
  experimental and depends on replay; flaky replay (websocket timing, real-time
  delays) makes it stall, which is why the replay check logs a warning;
  reproduce with `bombadil browser test --reproduce=<trace> <url> bombadil/specification.ts`.

## Run

```bash
npm install                      # @antithesishq/bombadil (types + CLI)
bombadil/serve.sh                # needs an exported frontend in /srv and caddy; see .rwx/bombadil.yml
bombadil/run.sh healthy          # expect no violations
bombadil/run.sh counter          # expect a violation (also: notifications, form, leak)
bombadil browser inspect bombadil-output/counter
```

Reflex's dev bundle renders too slowly for Bombadil, so test the exported build.

## RWX

`rwx run .rwx/bombadil.yml --wait` runs `bombadil-healthy` plus one
`bombadil-bug-*` task per injected defect, in parallel; traces are artifacts.
It also runs on PRs to `main`. `.rwx/sandbox.yml` is a persistent sandbox with
Chrome and Bombadil installed (`rwx sandbox exec -- <cmd>`).
