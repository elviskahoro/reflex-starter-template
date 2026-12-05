#!/usr/bin/env bash
# One-command local run, inside the RWX sandbox (Chrome, Bombadil, bun, uv):
#   rwx sandbox exec -- bombadil/local.sh [healthy|counter|notifications|form|leak]
# Exports the frontend, patches the API URL, serves it with Caddy, runs Bombadil.
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-healthy}"
uv sync --frozen
export REFLEX_ENV=prod
uv run reflex init
uv run reflex export --frontend-only
sudo mkdir -p /srv
sudo unzip -qo frontend.zip -d /srv
rm -f frontend.zip
f=$(grep -rl 'localhost:8000' /srv/assets | head -1)
printf '%s\n' \
	'const o=location.origin,w=o.replace(/^http/,"ws");' \
	'var e={PING:o+"/ping",EVENT:w+"/_event",UPLOAD:o+"/_upload",AUTH_CODESPACE:o+"/auth-codespace",HEALTH:o+"/_health",ALL_ROUTES:o+"/_all_routes",TRANSPORT:"websocket",TEST_MODE:!1};export{e as t};' |
	sudo tee "${f}" >/dev/null
command -v caddy >/dev/null || { sudo apt-get update && sudo apt-get install -y --no-install-recommends caddy unzip; }
bombadil/serve.sh
bombadil/run.sh "${mode}"
