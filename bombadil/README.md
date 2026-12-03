# Bombadil

[Bombadil](https://github.com/antithesishq/bombadil) explores the app and checks
the properties in `specification.ts` against the `/bombadil` fixtures page.

```bash
npm install                    # installs @antithesishq/bombadil
# terminal 1: serve the app on :3000 with a working backend; the easiest way
                               # is the RWX pipeline or sandbox (see below). Locally, `uv run reflex run`
                               # works but its dev bundle may be too slow for Bombadil.
npm run bombadil               # terminal 2: healthy app, expect no violations
npm run bombadil:buggy         # injects ?bug=counter, expect a violation
bunx bombadil browser inspect bombadil-output   # or: npx bombadil ...
```

Fixtures and their properties: counter (range 0..3), notifications (max 5), form
(error clears), async load (spinner ends). `?bug=counter|notifications|form`
enables a deliberate defect per fixture.

## RWX

- `rwx run .rwx/bombadil.yml --wait` exports the app, serves it behind Caddy, runs
  Bombadil against the healthy page (must find no violations), then against
  `?bug=counter` (must find one, proving the spec catches bugs). Traces land in
  the task artifacts; view with `bombadil browser inspect <trace>`. It also runs
  on pull requests to `main` as the `bombadil` status check.
- `.rwx/sandbox.yml` is a persistent sandbox with Chrome and Bombadil installed
  (`rwx sandbox exec -- <cmd>`). The app is not started for you there.
- Use `--headless --no-sandbox` in containers. Reflex's dev bundle renders too
  slowly for Bombadil, so test the exported build.
