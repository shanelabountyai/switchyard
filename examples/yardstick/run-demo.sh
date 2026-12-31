#!/usr/bin/env bash
# Yardstick gating a Switchyard route change, on fakes (D-137). Closes Phase 2 X21 (PHASE-2-PLAN.md).
#
#   bash examples/yardstick/run-demo.sh /path/to/yardstick-clone > transcript.txt
#
# Run from the switchyard repository root. The Yardstick clone must be at the pinned commit below; the
# script refuses any other, or one with uncommitted changes (exit 2). In this repository it writes only under
# ./yardstick-demo-output/ (git-ignored). It starts the gateway on 127.0.0.1:8600 twice, once per policy, and
# stops it after each run. It applies no policy anywhere: it reports whether a change would pass the gates.
#
# FAKES ONLY. The providers return canned text and the prices are illustrative, so this measures the wiring,
# cost and latency numbers, not answer quality (PRD section 9). Nothing is deployed. No API key, no live model
# call. The gateway and every request to it stay on 127.0.0.1. The one use of the network: `uv run --project`
# installs Yardstick's own packages into its clone (.venv) if they are not there yet.
set -uo pipefail

YARDSTICK_PIN=49756c3faf1cdb0bf2a161418e76d9274162fa78
if [ $# -ne 1 ]; then
  echo "usage: bash examples/yardstick/run-demo.sh /path/to/yardstick-clone" >&2
  exit 2
fi
YS=$(cd "$1" && pwd) || exit 2
if [ "$(git -C "$YS" rev-parse HEAD 2>/dev/null)" != "$YARDSTICK_PIN" ]; then
  echo "error: $YS is not a Yardstick clone at $YARDSTICK_PIN" >&2
  exit 2
fi
if [ -n "$(git -C "$YS" status --porcelain --untracked-files=no)" ]; then
  echo "error: $YS has uncommitted changes to tracked files; use a clean clone at the pinned commit" >&2
  exit 2
fi
if [ ! -f examples/yardstick/run-demo.sh ]; then
  echo "error: run this from the switchyard repository root" >&2
  exit 2
fi

EX=examples/yardstick
OUT=yardstick-demo-output
OLD=fixtures/policy-diff/illustrative-policy-cheaper.yaml   # support-reply on tiers [economy, standard]
NEW=fixtures/policy/illustrative-policy.yaml                # support-reply on tiers [standard, premium]
rm -rf "$OUT"
mkdir -p "$OUT"

# Never leave a gateway behind: stop it on any exit, including Ctrl-C and TERM (D-144). Yardstick has a
# 30-second timeout per request (timeout_s in the target); there is no timeout on the whole run.
GATEWAY_PID=
cleanup() {
  if [ -n "$GATEWAY_PID" ]; then
    kill -TERM "$GATEWAY_PID" 2>/dev/null
    wait "$GATEWAY_PID" 2>/dev/null
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# uv prints its own deprecation warnings on some machines; they are not part of the demo.
quiet() { sed -e '/^warning: The `UV_/d'; }

step() {  # step "title" command...: print the command, its output and its exit code; keep the output in LAST
  local title=$1
  shift
  printf '\n## %s\n$ %s\n' "$title" "$*"
  "$@" 2>&1 | quiet | tee "$LAST"
  local code=${PIPESTATUS[0]}
  printf '[exit %s]\n' "$code"
  CODES+=("$code")
  return 0
}
CODES=()
LAST=$OUT/last-step.txt
PROBLEMS=()

must_say() {  # must_say "text": the last step's output has this line start, or this is not the demo's result
  grep -q "^$1" "$LAST" || PROBLEMS+=("no line starting '$1' in step ${#CODES[@]}")
}

must_have_six() {  # must_have_six RUN_FILE: every suite item was answered (an empty run proves nothing)
  uv run --quiet python -c 'import json, sys
sys.exit(0 if len(json.load(open(sys.argv[1]))["items"]) == 6 else 1)' "$1" 2>/dev/null \
    || PROBLEMS+=("$1 does not hold six items")
}

port_busy() {  # exit 0 if something already accepts connections on 127.0.0.1:8600
  uv run --quiet python -c '
import socket, sys
s = socket.socket()
sys.exit(0 if s.connect_ex(("127.0.0.1", 8600)) == 0 else 1)
' 2>/dev/null
}

# The four routing header values, for the Yardstick process only (D-135).
YS_ENV=()
while IFS= read -r line; do
  case "$line" in ''|'#'*) ;; *) YS_ENV+=("$line") ;; esac
done < "$EX/header-values.txt"
yardstick() { env "${YS_ENV[@]}" uv run --quiet --project "$YS" yardstick "$@"; }

start_gateway() {  # start_gateway NAME POLICY
  if port_busy; then
    echo "error: something is already listening on 127.0.0.1:8600; stop it and run again" >&2
    exit 2
  fi
  uv run --quiet python "$EX/serve_fake_clock.py" --policy "$2" --data-dir "$OUT/gateway-$1" \
    > "$OUT/gateway-$1.log" 2>&1 &
  GATEWAY_PID=$!
  uv run --quiet python - <<'PY' 2>&1 | quiet
import json, time, urllib.request
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(200):
    try:
        with opener.open("http://127.0.0.1:8600/healthz", timeout=1) as r:
            print("gateway ready:", json.loads(r.read()))
            break
    except OSError:
        time.sleep(0.1)
else:
    raise SystemExit("gateway did not start")
PY
  if [ "${PIPESTATUS[0]}" -ne 0 ] || ! kill -0 "$GATEWAY_PID" 2>/dev/null; then
    echo "error: the $1 gateway did not start; see $OUT/gateway-$1.log" >&2
    exit 2
  fi
}

stop_gateway() {  # stop_gateway NAME
  kill -TERM "$GATEWAY_PID" 2>/dev/null
  wait "$GATEWAY_PID"
  local code=$?
  GATEWAY_PID=
  if [ ! -f "$OUT/gateway-$1/traces.jsonl" ] || [ ! -f "$OUT/gateway-$1/ledger.jsonl" ]; then
    echo "error: the $1 gateway wrote no trace or ledger file; see $OUT/gateway-$1.log" >&2
    exit 2
  fi
  printf -- '--- gateway log (%s) ---\n' "$1"
  quiet < "$OUT/gateway-$1.log"
  printf -- '--- gateway exit %s; %s trace lines, %s ledger lines ---\n' "$code" \
    "$(wc -l < "$OUT/gateway-$1/traces.jsonl" | tr -d ' ')" "$(wc -l < "$OUT/gateway-$1/ledger.jsonl" | tr -d ' ')"
}

cost_line() {  # the run file's integer µUSD costs, summed (fields.cost_micro; Yardstick's cost metric is unmapped, D-136)
  uv run --quiet python -c '
import json, sys
run = json.load(open(sys.argv[1]))
costs = [i["output"]["fields"]["cost_micro"] for i in run["items"]]
models = sorted({i["output"]["fields"]["model"] for i in run["items"]})
print(f"{sys.argv[1]}: models {models}; cost_micro per item {costs}; total {sum(costs)} µUSD (illustrative)")
' "$1" 2>&1 | quiet
}

echo "# Yardstick gating a Switchyard route change (fakes only)"
echo "Fake providers returning canned text, illustrative prices. Not deployed."
echo "This measures the wiring, cost and latency numbers, not answer quality (PRD section 9)."
echo "Yardstick: shanelabountyai/yardstick at $YARDSTICK_PIN"
echo "Gateway: switchyard.server.serve.serve on 127.0.0.1:8600 with a fake clock (D-138)"
echo "Below, \`yardstick\` means: env $(printf '%s ' "${YS_ENV[@]}")uv run --quiet --project <yardstick clone> yardstick"

step "1. The route change: support-reply moves from [economy, standard] to [standard, premium] (exit 1 = a route changed)" \
  uv run --quiet switchyard policy diff "$OLD" "$NEW" \
  --catalog fixtures/catalog/illustrative-catalog.yaml --requests fixtures/policy-diff/illustrative-requests.yaml

printf '\n## 2. Gateway with the OLD policy (%s)\n' "$OLD"
start_gateway old "$OLD"
step "2a. Run the suite through it" \
  yardstick run -s "$EX/suite-reply-draft.yaml" --http "$EX/switchyard-http-target.yaml" \
  --target-name support-reply --no-git --fixed-clock 2026-12-24T00:00:00Z -o "$OUT/runs/old.json"
stop_gateway old
cost_line "$OUT/runs/old.json"
must_have_six "$OUT/runs/old.json"

step "3. Pin the old route's run as the baseline" \
  yardstick baseline pin "$OUT/runs/old.json" --baselines-dir "$OUT/baselines"

printf '\n## 4. Gateway with the NEW policy (%s)\n' "$NEW"
start_gateway new "$NEW"
step "4a. Run the same suite through it" \
  yardstick run -s "$EX/suite-reply-draft.yaml" --http "$EX/switchyard-http-target.yaml" \
  --target-name support-reply --no-git --fixed-clock 2026-12-24T00:00:00Z -o "$OUT/runs/new.json"
stop_gateway new
cost_line "$OUT/runs/new.json"
must_have_six "$OUT/runs/new.json"

step "5. Compare old and new" yardstick compare "$OUT/runs/old.json" "$OUT/runs/new.json"

step "6. Gate 1 (wiring, p95 latency ceiling 3000 ms): expected to pass" \
  yardstick gate "$OUT/runs/new.json" -c "$EX/gate-wiring.yaml" --baselines-dir "$OUT/baselines"
must_say "gate PASSED"

step "7. Gate 2 (p95 latency may rise at most 100 ms over the baseline): expected to fail" \
  yardstick gate "$OUT/runs/new.json" -c "$EX/gate-latency-rise.yaml" --baselines-dir "$OUT/baselines"
must_say "FAIL    latency_p95_ms"
must_say "gate FAILED"

# Every step must give its expected exit code, or the transcript above is not the demo (stderr only, so a
# good run's transcript is unchanged): policy diff 1, run 0, pin 0, run 0, compare 0, gate 0, gate 1.
if [ "${CODES[*]}" != "1 0 0 0 0 0 1" ]; then
  echo "error: exit codes ${CODES[*]}, expected 1 0 0 0 0 0 1; this is not the demo's result" >&2
  exit 1
fi
# An uncaught exception also exits 1, so gate 2 must have said why it failed (D-143).
if [ "${#PROBLEMS[@]}" -ne 0 ]; then
  printf 'error: %s; this is not the demo'"'"'s result\n' "${PROBLEMS[@]}" >&2
  exit 1
fi
echo
echo "Done. Run files and baselines are under $OUT/. Fakes only: no claim about answer quality."
