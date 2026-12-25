#!/usr/bin/env bash
# The same Yardstick target, run against the `switchyard serve` command itself (real clock), for X21 (D-138).
#
#   bash examples/yardstick/run-serve-cli.sh /path/to/yardstick-clone
#
# `switchyard serve` uses the real clock, so the engine sleeps for each fake's declared latency and a
# latency_ms can come out a millisecond or two over. That is why run-demo.sh (the drift-checked demo) uses a
# fake clock, and why this script's output is pasted in NEXT.md but not compared byte for byte.
#
# FAKES ONLY. Canned text, illustrative prices, 127.0.0.1 only. Not deployed. Measures wiring, cost and
# latency numbers, not answer quality (PRD section 9). Writes only under ./yardstick-demo-output/serve-cli/.
set -uo pipefail

YARDSTICK_PIN=49756c3faf1cdb0bf2a161418e76d9274162fa78
if [ $# -ne 1 ]; then
  echo "usage: bash examples/yardstick/run-serve-cli.sh /path/to/yardstick-clone" >&2
  exit 2
fi
YS=$(cd "$1" && pwd) || exit 2
if [ "$(git -C "$YS" rev-parse HEAD 2>/dev/null)" != "$YARDSTICK_PIN" ]; then
  echo "error: $YS is not a Yardstick clone at $YARDSTICK_PIN" >&2
  exit 2
fi
if [ ! -f examples/yardstick/run-serve-cli.sh ]; then
  echo "error: run this from the switchyard repository root" >&2
  exit 2
fi
if uv run --quiet python -c 'import socket, sys; sys.exit(0 if socket.socket().connect_ex(("127.0.0.1", 8600)) == 0 else 1)' 2>/dev/null; then
  echo "error: something is already listening on 127.0.0.1:8600; stop it and run again" >&2
  exit 2
fi
EX=examples/yardstick
OUT=yardstick-demo-output/serve-cli
rm -rf "$OUT"
mkdir -p "$OUT"
quiet() { sed -e '/^warning: The `UV_/d'; }

YS_ENV=()
while IFS= read -r line; do
  case "$line" in ''|'#'*) ;; *) YS_ENV+=("$line") ;; esac
done < "$EX/header-values.txt"

echo "# Yardstick http target against the switchyard serve command (real clock; fakes only)"
echo "Fake providers returning canned text, illustrative prices. Not deployed."
echo "This measures the wiring, cost and latency numbers, not answer quality (PRD section 9)."
echo "Yardstick: shanelabountyai/yardstick at $YARDSTICK_PIN"
echo "$ uv run switchyard serve --catalog fixtures/catalog/illustrative-catalog.yaml --policy fixtures/policy/illustrative-policy.yaml --teams fixtures/teams/illustrative-teams.yaml --data-dir $OUT/data"
uv run --quiet switchyard serve --catalog fixtures/catalog/illustrative-catalog.yaml \
  --policy fixtures/policy/illustrative-policy.yaml --teams fixtures/teams/illustrative-teams.yaml \
  --data-dir "$OUT/data" > "$OUT/serve.log" 2>&1 &
PID=$!
uv run --quiet python - <<'PY' 2>&1 | quiet
import time, urllib.request
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(200):
    try:
        opener.open("http://127.0.0.1:8600/healthz", timeout=1).close()
        break
    except OSError:
        time.sleep(0.1)
else:
    raise SystemExit("gateway did not start")
PY
if [ "${PIPESTATUS[0]}" -ne 0 ] || ! kill -0 "$PID" 2>/dev/null; then
  echo "error: switchyard serve did not start; see $OUT/serve.log" >&2
  exit 2
fi
echo "$ env $(printf '%s ' "${YS_ENV[@]}")uv run --project <yardstick clone> yardstick run -s $EX/suite-reply-draft.yaml --http $EX/switchyard-http-target.yaml --target-name support-reply --no-git -o $OUT/run.json"
env "${YS_ENV[@]}" uv run --quiet --project "$YS" yardstick run -s "$EX/suite-reply-draft.yaml" \
  --http "$EX/switchyard-http-target.yaml" --target-name support-reply --no-git -o "$OUT/run.json" 2>&1 | quiet
RUN_CODE=${PIPESTATUS[0]}
echo "[yardstick run exit $RUN_CODE]"
kill -TERM "$PID" 2>/dev/null
wait "$PID"
CODE=$?
echo "--- switchyard serve output ---"
quiet < "$OUT/serve.log"
echo "--- switchyard serve exit $CODE (stopped with SIGTERM, which ends the process: 143 is expected) ---"
uv run --quiet python -c '
import json, sys
run = json.load(open(sys.argv[1]))
for i in run["items"]:
    o = i["output"]
    latency, cost = o["latency_ms"], o["fields"]["cost_micro"]
    print(i["item_id"], "passed" if i["passed"] else "FAILED", o["fields"]["model"],
          f"latency_ms={latency} (real clock over a fake latency)", f"cost_micro={cost} (illustrative)")
' "$OUT/run.json" 2>&1 | quiet
[ "$RUN_CODE" -eq 0 ] || exit 1
