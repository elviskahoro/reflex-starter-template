#!/usr/bin/env bash
# Run Bombadil against the /bombadil fixtures.
#   bombadil/run.sh healthy            expect no violations
#   bombadil/run.sh <bug>              expect a violation (counter|notifications|form|leak)
# Env: ORIGIN (default http://localhost:3000), OUT (default $RWX_ARTIFACTS or bombadil-output),
#      TIME_LIMIT (default 1m), SHRINK=1 to also shrink a caught bug's trace, BOMBADIL_ARGS (extra flags, e.g. "--headless --no-sandbox").
set -uo pipefail
mode="${1:?usage: run.sh healthy|counter|notifications|form|leak}"
origin="${ORIGIN:-http://localhost:3000}"
out="${OUT:-${RWX_ARTIFACTS:-bombadil-output}}"
limit="${TIME_LIMIT:-1m}"
extra="${BOMBADIL_ARGS:---headless --no-sandbox}"
mkdir -p "$out"
spec=bombadil/specification.ts

if [ "$mode" = healthy ]; then
  url="$origin/bombadil/"
  # shellcheck disable=SC2086
  bombadil browser test $extra --output-path="$out/healthy" --output-path-overwrite \
    --time-limit="$limit" "$url" "$spec"
  exit $?
fi

url="$origin/bombadil/?bug=$mode"
# shellcheck disable=SC2086
bombadil browser test $extra --output-path="$out/$mode" --output-path-overwrite \
  --exit-on-violation --time-limit="$limit" "$url" "$spec"
rc=$?
if [ "$rc" -eq 0 ]; then
  echo "Bombadil missed the injected '$mode' bug" >&2
  exit 1
fi
echo "caught injected '$mode' bug (exit $rc)"

# Experimental, opt-in (SHRINK=1): shrink the failing trace to a minimal
# reproduction. Best-effort and slow when a violation replays flakily, so capped.
[ "${SHRINK:-0}" = 1 ] || exit 0
# shellcheck disable=SC2086
timeout 5m bombadil browser shrink $extra --trace "$out/$mode" --output-path="$out/$mode-shrunk" \
  --output-path-overwrite "$url" "$spec" || echo "shrink failed (experimental, ignored)"
exit 0
