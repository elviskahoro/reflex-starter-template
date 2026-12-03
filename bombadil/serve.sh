#!/usr/bin/env bash
# Serve the exported app (Caddy on :3000) with the Reflex backend on :8000 and
# wait until /bombadil/ answers. Needs /srv (frontend export) and caddy; see
# .rwx/bombadil.yml. Logs: reflex.log, caddy.log.
set -uo pipefail
export PORT=3000 REFLEX_ENV=prod
.venv/bin/reflex run --env prod --backend-only --backend-port 8000 > reflex.log 2>&1 &
caddy run --config Caddyfile --adapter caddyfile > caddy.log 2>&1 &
for _ in $(seq 1 120); do
  curl -fs -o /dev/null http://localhost:3000/bombadil/ && exit 0
  sleep 2
done
cat reflex.log caddy.log >&2
exit 1
