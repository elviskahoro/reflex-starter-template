#!/usr/bin/env bash
# Run Bombadil against the /bombadil fixtures.
#   bombadil/run.sh healthy            expect no violations
#   bombadil/run.sh <bug>              expect a violation (counter|notifications|form|leak)
# Env: ORIGIN (default http://localhost:3000),
#      OUT (default $RWX_ARTIFACTS or bombadil-output),
#      TIME_LIMIT (default 1m), ATTEMPTS (bug modes, default 3), SHRINK=1 to also shrink a caught bug's trace,
#      BOMBADIL_ARGS (extra flags, default "--headless --no-sandbox").
set -uo pipefail
mode="${1:?usage: run.sh healthy|counter|notifications|form|leak}"
origin="${ORIGIN:-http://localhost:3000}"
out="${OUT:-${RWX_ARTIFACTS:-bombadil-output}}"
limit="${TIME_LIMIT:-1m}"
read -r -a extra <<<"${BOMBADIL_ARGS:---headless --no-sandbox}"
mkdir -p "${out}"
spec=bombadil/specification.ts

if [[ ${mode} == healthy ]]; then
	bombadil browser test "${extra[@]}" --output-path="${out}/healthy" \
		--output-path-overwrite --time-limit="${limit}" "${origin}/bombadil/" "${spec}"
	exit $?
fi

url="${origin}/bombadil/?bug=${mode}"
# Decision (#116): retry instead of committed traces. Replaying a trace with
# --reproduce would pin the exact page/DOM and rot on every fixture or spec
# edit, and a trace is only as stable as Bombadil's replay. Catches take 11-193
# actions, so a miss is rare and independent per attempt: ATTEMPTS fresh random
# runs make a false red negligible while still failing when the spec is toothless.
attempts="${ATTEMPTS:-3}"
rc=0
for ((i = 1; i <= attempts; i++)); do
	bombadil browser test "${extra[@]}" --output-path="${out}/${mode}" \
		--output-path-overwrite --exit-on-violation --time-limit="${limit}" "${url}" "${spec}"
	rc=$?
	[[ ${rc} -ne 0 ]] && break
	echo "attempt ${i}/${attempts}: injected '${mode}' bug not caught" >&2
done
if [[ ${rc} -eq 0 ]]; then
	echo "Bombadil missed the injected '${mode}' bug in ${attempts} attempts" >&2
	exit 1
fi
echo "caught injected '${mode}' bug (exit ${rc})"

# Experimental, opt-in (SHRINK=1): shrink the failing trace to a minimal
# reproduction. Best-effort and slow when a violation replays flakily, so capped.
[[ ${SHRINK:-0} == 1 ]] || exit 0
timeout 5m bombadil browser shrink "${extra[@]}" --trace "${out}/${mode}" \
	--output-path="${out}/${mode}-shrunk" --output-path-overwrite "${url}" "${spec}" ||
	echo "shrink failed (experimental, ignored)"
exit 0
