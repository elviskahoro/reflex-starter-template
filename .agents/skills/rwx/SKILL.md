---
name: rwx
metadata:
  version: "0.2.0"
description: >-
  Used to create, modify, or understand an RWX CI/CD config or any other file in
  a `.rwx` directory. TRIGGER when: the user asks about RWX; wants to create or
  modify an RWX config; says things like "CI failed", "CI is red", or "tests are
  failing in CI"; asks "what's failing on my PR / branch / commit?"; wants to 
  run tests or build steps in a sandbox; wants to debug test failures, check a 
  run status, fetch logs/artifacts, or start a run loop.
argument-hint: [optional description, e.g. "CI pipeline with tests and deploy"]
allowed-tools:
  Bash(rwx lint *), Bash(rwx docs *), Bash(rwx logs *), Bash(rwx artifacts *),
  Bash(rwx results *), Bash(rwx whoami), Bash(rwx * --help)
---

# Using RWX

Ensure the user is signed in and on the latest version of the RWX CLI before
getting started: `rwx whoami`

## RWX Run Definition Syntax

When working with RWX, it is extremely important to use the reference
documentation. Run the following command to pull the reference documentation.
The output is already constrained in size, and it is very important to not
truncate the output of this command.

`rwx docs pull /migrating/rwx-reference`

If you encounter a question not covered by these references, use
`rwx docs search "<query>"` to find the relevant documentation page, then
`rwx docs pull` the result.

## Executing Runs

If the user chooses, you can kick off an actual run on RWX:

`rwx run .rwx/<file>.yml --wait`

When the run finishes, results will be shown, and you can iterate until the run
passes.

You do not need to commit or push to invoke a run with RWX, even if the run
definition references a commit sha. RWX will automatically patch the git clone
with the local contents.

## Check CI / run results or status of a branch

If you have been asked to check on run failures or CI failures, or if you have
been asked to check the current run status of the current branch or a given
branch:

`rwx results -h`

## Sandboxes

If the user mentions using a sandbox:

`rwx sandbox exec -- <command>`

## Generate or Modify RWX Config

You may have been tasked with creating, modifying, or understanding/explaining
an RWX CI/CD config for this project. Use the same aforementioned documentation.

When making changes, you can run validation on the config:

```bash
rwx lint .rwx/<name>.yml
```

# Repo-specific notes (preserved across skill updates)

## Auth: injected tokens, one per RWX workspace

Env vars `RWX_ACCESS_TOKEN_<WORKSPACE>` or `RWC_ACCESS_TOKEN_<WORKSPACE>` are injected, each scoped to one RWX workspace. List names only, never values:

```bash
env | grep -E '^RW[XC]_ACCESS_TOKEN_' | cut -d= -f1
```

The CLI reads only `RWX_ACCESS_TOKEN` (or `--access-token`). Export the token whose suffix matches the repo owner (uppercased owner from `git remote`, here `ELVISKAHORO`). Never print it:

```bash
OWNER=$(git remote get-url origin | sed -E 's#.*[:/]([^/]+)/[^/]+(\.git)?$#\1#' | tr a-z A-Z)
export RWX_ACCESS_TOKEN="$(printenv "RWX_ACCESS_TOKEN_$OWNER" || printenv "RWC_ACCESS_TOKEN_$OWNER")"
rwx whoami   # confirm organization
```

Run IDs, task IDs and logs resolve only under the workspace that owns them. If a lookup returns not-found or unauthorized, try the other workspace's token. On a laptop, `rwx login` works instead.

## Pipelines (`.rwx/`)

| File | GitHub trigger | Purpose |
| --- | --- | --- |
| `tests.yml` | PR/push | pytest smoke tests |
| `bombadil.yml` | PR | Bombadil property tests vs `/bombadil` fixtures |
| `sandbox.yml` | none (sandbox) | persistent sandbox with Chrome + Bombadil |
| `trunk-check.yml` | PR/push | lint (Trunk), `tach check-external` |
| `frontend.yml` | PR/push | JS deps vs `reflex.lock` |
| `reflex-build.yml` | PR/push to `main`, push to `trunk-merge/*` | Reflex export build |
| `preview.yml` | pull request | PR preview app |
| `smoke-nightly.yml` | push to `main` + cloud schedule | nightly smoke |
| `pyright.yml`, `pyrefly.yml` | none (manual) | on-demand type checks |

Every file has an `on.cli` trigger, so all can be started locally.

## Run a pipeline with local changes

`rwx run` sends a git patch; no commit or push needed for the changes themselves:

- Base: closest ancestor of local `HEAD` already on `origin` (`event.git.sha`) — resolves even when the branch itself was never pushed. Resolution fails only when the branch shares no commits with `origin` (or no remote is configured); the error surfaces when the run starts, not at clone — push once in that case.
- Patch: unpushed commits, staged, unstaged and untracked files. `.gitignore`d files are excluded; Git LFS changes error out (documented in `rwx run --help`).
- `RWX_DISABLE_GIT_PATCH=1` (any non-empty value) disables patching; `RWX_GIT_REMOTE` changes the remote it patches against (default `origin`). See `rwx docs pull /docs/cli-reference/environment-variables`.

```bash
rwx run .rwx/tests.yml --wait --fail-fast
rwx run .rwx/tests.yml --target <task-key> --wait     # one task plus dependencies
rwx run .rwx/pyright.yml --wait --init paths="web/foo.py web/bar.py"
rwx run .rwx/pyrefly.yml --wait
rwx run .rwx/tests.yml --title "wip: my change" --json
```

Keep `commit-sha: ${{ event.git.sha }}` in the `cli` trigger and `ref: ${{ init.commit-sha }}` on `git/clone`; that wiring makes the patch apply. Use pyright/pyrefly runs when there is no local `.venv` or memory is tight.

## Results, logs, artifacts

```bash
rwx runs list
rwx results <run-id>                              # status and failures (also: rwx results -h for branch/commit lookup)
rwx logs <task-id>
rwx logs <run-id> --task <task-key> --output /tmp/logs
rwx artifacts --help
rwx retry --help ; rwx cancel --help ; rwx debug --help ; rwx ssh --help
```

`rwx run` prints the run URL and ID; `--json` for parsing. A green run is not proof a step worked: read logs for steps that talk to third parties. "CI is red" means: `rwx results` for the branch, then `rwx logs` for the failing task.

## Deploy an app (preview)

A task with `app: {endpoint, port}` is served at `https://<endpoint>--<workspace>.rwx.run`. Local changes are included (see above). Details for this repo: `rwx-reflex-preview` skill.

```bash
rwx run .rwx/preview.yml --init pull-request-number=0 --wait   # deploy; local cli runs need the PR number passed
rwx apps share pr-0 --expires-in 7d                            # private apps: shareable link
rwx apps disable pr-0 ; rwx apps enable pr-0
```

Verify the link with `curl -sL -o /dev/null -w "%{http_code}"`; a 200 does not prove backend events work.

## Sandboxes (inner loop)

Persistent cloud environments built from run definitions; local changes sync up before each command and back after. Iterate with `rwx sandbox exec -- <targeted tests>`, then confirm with a full `rwx run ... --wait`. Create `.rwx/sandbox.yml` with `rwx sandbox init`.

## Full logs

Logs are extracted by default — use `rwx logs <task-id> --json --output /tmp/logs` and grep the downloaded files (e.g. for `ERROR`) rather than pasting logs into context.

## Container images

`image` tasks write config to `$RWX_IMAGE/` (`command`, `user`); push with `rwx image push <task-id> --to <tag>`. Keep push credentials out of the image by pushing from a separate run. See `rwx docs search "build container images"`.

## Running Claude Code on RWX to open a PR

Reference: `rwx-cloud/calculator-demo` `.rwx/claude.yml`. Tasks: `code` (`git/clone`, `preserve-git-dir: true`), node install, `claude-code` (`npm install -g @anthropic-ai/claude-code`, bypass-permissions settings), `claude` (`cache: false`, `timeout: 30m`, runs `claude --dangerously-skip-permissions -p "$prompt"`, writes `claude-result`, `pr-title`, `pr-description` to `$RWX_VALUES/`), then `github/create-pull-request` with a GitHub app token. Keep `CLAUDE_CODE_OAUTH_TOKEN` in a vault, never in the repo; bypassing permissions is only reasonable because RWX tasks are sandboxed. Pin versions and check for newer ones.

## Other commands

- Sandboxes: `rwx sandbox exec -- <command>` (also `init`, `list`, `start`, `stop`, `reset`).
- Preview apps: `rwx apps --help`. Secrets and vars: `rwx vaults --help`. Crons: `rwx crons --help`. Dispatch workflows: `rwx dispatch --help`.
- Package/base-image versions: `rwx resolve`, `rwx update`.

## Create or modify configs

1. Pull the reference in full, without truncating: `rwx docs pull /migrating/rwx-reference`.
2. For anything else: `rwx docs search "<query>"`, then `rwx docs pull <path>` (e.g. `/docs/cli-triggers`, `/docs/cli-reference/rwx-run`). Use these, not WebFetch.
3. Edit, then validate: `rwx lint .rwx/<name>.yml`.
4. Prefer RWX packages, DAG parallelism and content-based caching.
5. Migrating GitHub Actions: upstream skills at https://github.com/rwx-cloud/skills (`migrate-from-gha`, `review-gha-migration`).

Only rely on behavior documented in RWX docs or `rwx --help`.
