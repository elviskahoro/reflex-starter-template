
<!-- entire-agent:begin -->
Read .entire/agent-guide.md for this repository's workflow, source inspection, and verification guidance.
@.entire/agent-guide.md
<!-- entire-agent:end -->

## Working issues and labels

Canonical protocol: https://github.com/elviskahoro/oss-hq/blob/main/AGENT-LABELS.md

| Label | Meaning |
| --- | --- |
| `status::in_progress` | Claimed and being worked on by an agent. Do not pick up. |
| `status::blocked` | Waiting on another issue in this repo ("blocked by #N"). |
| `status::blocked-external` | Waiting on something outside the repo (another repo, upstream, a vendor). |
| `status::deferred` | Parked on purpose; revisit date is in a comment. |
| `needs-human` | A person must decide. Agents must not pick up. |
| `gas-city` | Routed to Gas City. Conductor dispatch must not pick up. |
| `stale-claim` | Claim has no recent heartbeat; reclaimable. |

### Picking up work

- **1.** Never pick up an issue labeled `needs-human`, `status::in_progress`,
  `status::blocked`, `status::blocked-external`, `status::deferred`, or `gas-city`.
- **2.** An issue labeled `stale-claim` may be reclaimed. Re-claim it and comment that
  you took over.

### Claiming (required before any work)

- **3.** When you start an issue, claim it first: add `status::in_progress`, assign
  yourself, and leave a one-line "starting" comment.
- **4.** If `status::in_progress` is already present, stop. Two agents must never work
  one issue.
- **5.** Re-read the labels right after claiming. If another agent claimed at the same
  moment, back off.
- **6.** For long-running work, comment periodically so the claim does not become a
  `stale-claim`. (Heartbeat interval and what sets `stale-claim` are not yet
  defined.)

### Releasing

- **7.** When done, put `Closes #N` in the PR body and remove `status::in_progress` once
  the PR is open. Merge closes the issue.
- **8.** If you abandon or fail, remove `status::in_progress` and comment what happened
  and what remains. Never leave a dead claim.
- **9.** If you need a decision you cannot make, remove `status::in_progress`, add
  `needs-human`, and comment the exact question. Do not guess. Never remove
  `needs-human` yourself.

### Blocked and deferred

- **10.** Blocked by another issue in this repo: add `status::blocked`, comment
  "blocked by #N", and release the claim.
- **11.** Blocked by something outside the repo: add `status::blocked-external`, comment
  what you are waiting on, and release the claim.
- **12.** Never set `status::deferred` yourself. Only a human parks work.

### Visibility

- **13.** gh-dash hides issues labeled `status::*` and `gas-city`, so label hygiene
  decides what humans see.

## Never run anything locally: use an RWX sandbox

Do not run pytest, tach, trunk, pyright/pyrefly, bun, reflex or any other
build/test/lint command on the local machine. Everything runs in RWX
(`.rwx/sandbox.yml` has Python, uv, `.venv`, bun, Chrome, Bombadil). Local
changes (including uncommitted ones) are patched in before each command.

1. Export the token (see below), then run in the persistent sandbox. The first
   `exec` creates it if missing (check with `rwx sandbox list`):
   `rwx sandbox exec -- uv run pytest -q`
   Other tools: `rwx sandbox exec -- uv run tach check`, `rwx sandbox stop|reset`.
2. For full CI-equivalent confirmation use pipelines:
   `rwx run .rwx/tests.yml --wait` (stage new files with `git add` first).
3. Keep the RWX skill current: `rwx skill status`, then
   `rwx skill update --symlink claude`. If it skips a locally modified
   `.agents/skills/rwx/SKILL.md`, use `--force` and re-append the repo-specific
   notes kept at the bottom of that file.
4. Docs: https://www.rwx.com/docs/sandboxes, or `rwx docs search "<query>"`.

## RWX CLI

Full guide: `rwx` skill in `.agents/skills/rwx/`. Auth: tokens are injected as
`RWX_ACCESS_TOKEN_<WORKSPACE>` / `RWC_ACCESS_TOKEN_<WORKSPACE>`; the CLI reads only
`RWX_ACCESS_TOKEN`, so export the one matching the repo owner (never print it):

```bash
OWNER=$(git remote get-url origin | sed -E 's#.*[:/]([^/]+)/[^/]+(\.git)?$#\1#' | tr a-z A-Z)
export RWX_ACCESS_TOKEN="$(printenv "RWX_ACCESS_TOKEN_$OWNER" || printenv "RWC_ACCESS_TOKEN_$OWNER")"
```

- `rwx run .rwx/<file>.yml --wait` runs a pipeline on your local changes (no push
  needed); `--target <task>`, `--init key=value`, `--json`.
- `rwx results <run-id>`, `rwx logs <task-id>`, `rwx artifacts`, `rwx runs list`.
- `rwx run .rwx/pyright.yml --wait` / `pyrefly.yml` for type checks without a `.venv`.
- `rwx sandbox exec -- <cmd>`, `rwx lint .rwx/<file>.yml`, `rwx docs search|pull`.

## RWX PR previews

`.rwx/preview.yml` defines the preview app (see the `rwx-reflex-preview` skill in
`.agents/skills/`). Validate with `rwx lint .rwx/preview.yml`; test with
`rwx run .rwx/preview.yml --init pull-request-number=0 --wait`. Previews are
private: access them with the `X-RWX-Access-Token` header (RWX docs). Only use
behavior documented in the RWX docs or `rwx --help`. Known open issue: the
frontend's baked-in `localhost:8000` API URL is patched in the build step
(undocumented workaround, WebSocket events unverified).

## Roborev and Pullfrog (RWX)

`.rwx/roborev.yml` (dispatch-only) and `.rwx/pullfrog.yml` (PR gate) are thin
wrappers over the `elviskahoro/roborev` and `elviskahoro/pullfrog` packages.
They read secret `AI_GATEWAY_API_KEY` and var `GATEWAY_MODELS` (primary model first,
outage fallbacks after; avoid `nemotron-3.5-lightning-free` and `beam-free`) from the `code-review` RWX vault. Run roborev only via
`rwx run .rwx/roborev.yml --wait`; never install roborev or pi locally.
Pullfrog is CI-only: it runs as the PR gate and is never run by hand (no
`rwx run .rwx/pullfrog.yml`). To get a verdict, push and read the PR check
(`gh pr checks`, `rwx logs`).

## Build & Test

```bash
uv sync --group dev          # install locked deps into .venv
uv run pytest -q             # smoke tests (`network`-marked tests deselected)
uv run tach check            # module boundaries
uv run tach check-external   # declared vs imported dependencies
uv run python scripts/check_frontend.py  # JS deps vs reflex.lock (needs bun; ~1 min)
trunk check --all            # lint (run uv sync first: pyright/pyrefly use .venv)
```

## Deploying

Railway: `DEPLOYMENT.md`. Modal (two variants, with a decision guide and sandbox
notes): `deploy/modal/README.md`. Read it before choosing or deploying a variant.

## Modal credentials (agents)

Modal tokens live in Infisical, not in the environment. Project: `$INFISICAL_PROJECT_ID_AI`,
env `dev`, folder named after the repo owner (the owner's Modal workspace hosts the reference
deployments; no custom domain). Other folders hold other workspaces' tokens, so do
not use them. Never print the values:

```bash
export MODAL_TOKEN_ID="$(infisical secrets get MODAL_TOKEN_ID --token "$INFISICAL_TOKEN_AI" \
  --projectId "$INFISICAL_PROJECT_ID_AI" --env dev --path /<repo-owner> --plain --silent)"
export MODAL_TOKEN_SECRET="$(infisical secrets get MODAL_TOKEN_SECRET --token "$INFISICAL_TOKEN_AI" \
  --projectId "$INFISICAL_PROJECT_ID_AI" --env dev --path /<repo-owner> --plain --silent)"
```

Then `uv run --with "modal>=1.6.3" modal deploy deploy/modal/<variant>.py`.

## Custom domain on Modal (pick by plan)

Three paths, chosen by plan: **A** Modal native `custom_domains=` (Modal Team), **B**
Cloudflare Worker (any Cloudflare plan, verified), **C** Cloudflare Origin Rule Host
override (Cloudflare Enterprise only; the API rejects it on Free/Pro/Business). Table,
decision steps and commands: `deploy/modal/README.md`, "Custom domain: pick a path".
Path B: `deploy/modal/deploy_cloudflare_front.py <host>`; needs `CLOUDFLARE_API_TOKEN`
(not in Infisical yet; ask the user). Never print it.

## Auth (WorkOS or Clerk)

Full guide: `AUTH.md`. How it fits together:

- `AUTH_PROVIDER` (`workos` default, or `clerk`) is read once at import in
  `web/components/auth/__init__.py`. Set it before `reflex run` / `reflex export`;
  the Clerk frontend is baked into the export. An unknown value raises.
- Pages import only from `web.components.auth` (`Identity`,
  `identity_from_cookie_header`, `routes`, `PROVIDER`, `clerk_react`). Never import
  `workos.py` or `clerk.py` directly: tach interfaces forbid it. A new provider is a new
  module there plus a branch in `__init__.py`.
- `web/pages/account/` renders `/account` and `/logged-out` per provider;
  `AccountState.load` reads the session cookie from the websocket handshake headers
  and verifies it on the server. Never trust identity from client state.
- The auth routes (`/auth/login`, `/auth/callback`, `/auth/logout`) are registered in
  `app.py` (Vercel entrypoint), so plain `reflex run` returns 404 for them.
- WorkOS needs `WORKOS_API_KEY`, `WORKOS_CLIENT_ID`, `WORKOS_COOKIE_PASSWORD` (a Fernet
  key). Clerk needs `CLERK_SECRET_KEY`, `CLERK_PUBLISHABLE_KEY`. Values live in the
  environment, never in git; ask the user for keys and never print them.
- Server-route links need full-page navigation (`rx.call_script("window.location.assign(...)")`);
  Reflex's client router 404s plain `<a href="/auth/...">`.
- Offline tests: `tests/test_auth.py` (no keys). Live sign-in needs provider keys and a
  browser; say so rather than claiming it was tested.
- Agent credentials (machine tokens, user-scoped tokens, audit events): `AUTH.md`,
  "For agents".

## Conventions

- Layers are `web.web` -> `web.pages.*` -> `web.components.*`, enforced by
  `tach.toml`; new modules need an explicit entry there.
- `tach check-external` is its own task in `.rwx/trunk-check.yml`, not a Trunk
  linter: Trunk lints from a sandbox holding only the diff, which makes every
  dependency look unused.
- `uv` ignores packages published in the last 7 days (`[tool.uv] exclude-newer`);
  pyrefly/pyright/tach pins must match between `pyproject.toml` and
  `.trunk/trunk.yaml`.
- RWX: a green run is not proof a step worked. Read task logs (`rwx logs`) for
  steps that talk to third parties.
- Use non-interactive flags (`-y`, `-f`, `trunk ... --ci < /dev/null`) in
  scripted commands.

## Git workflow

- Commit only when the user explicitly asks; show what will be committed first.
- Do not push to the remote unless explicitly asked.
- Ask before using any escape hatch that bypasses a check (skip flags,
  `--no-verify`, lint/type ignores).

## CI logic (Dagger)

pytest and `tach` run through `ci/` (plain Dagger SDK program, see `ci/README.md`):
`ci/run.sh test|tach|all`. Dagger needs Docker, so it cannot run in Conductor
cloud sandboxes; validate with `rwx run .rwx/tests.yml --wait` (stage new files
with `git add` first).
