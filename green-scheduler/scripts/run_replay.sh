#!/usr/bin/env bash
# One replay timestamp: restart the custom scheduler on a trace snapshot, run a
# discarded warm-up, then rotated rounds of default/energy/green.
#   d: demo-trace.csv, synthetic power, 3 rounds, --timeout 120, scrapes metrics
#   e: electricitymaps-2024-10-16.csv, documented power, 2 rounds, --timeout 180
# Stops on the first failed batch. Writes $WORK_DIR/replay-<tag>.tsv
# (tag, timestamp, round, policy, session). Loops for D and E are in the README.
set -euo pipefail
MODE="${1:?mode d or e}"; shift
TS=""; TAG=""
while (( $# )); do
  case "$1" in
    --at) TS="$2"; shift 2 ;;
    --tag) TAG="$2"; shift 2 ;;
    *) echo "unknown argument $1" >&2; exit 1 ;;
  esac
done
[[ -n "$TS" && -n "$TAG" ]] || { echo "--at and --tag are required" >&2; exit 1; }
case "$MODE" in
  d) TRACE=demo-trace.csv; POWER=synthetic; TIMEOUT=120; SCRAPE=1 ;;
  e) TRACE=electricitymaps-2024-10-16.csv; POWER=documented; TIMEOUT=180; SCRAPE=0 ;;
  *) echo "mode must be d or e" >&2; exit 1 ;;
esac
GS="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${WORK_DIR:-$GS/.work}"; mkdir -p "$WORK"
LOG="$WORK/replay-$TAG.tsv"; : > "$LOG"
MDIR="$WORK/metrics-$TAG"; [[ $SCRAPE == 1 ]] && mkdir -p "$MDIR"

pkill -f 'bin/green-scheduler' || true   # only one custom scheduler at a time
for i in $(seq 1 30); do pgrep -f 'bin/green-scheduler' >/dev/null || break; sleep 1; done
pgrep -f 'bin/green-scheduler' >/dev/null && { echo "scheduler did not stop" >&2; exit 1; }

cd "$GS/green-plugin"
START=(bash scripts/start.sh kind-green-six --trace "../carbon/$TRACE" --at "$TS")
[[ "$POWER" == documented ]] && START+=(--power-profile documented)
nohup "${START[@]}" > "$WORK/sched-$TAG.log" 2>&1 &
for i in $(seq 1 60); do [[ "$(curl -sk https://127.0.0.1:10269/healthz || true)" == ok ]] && break; sleep 1; done
[[ "$(curl -sk https://127.0.0.1:10269/healthz || true)" == ok ]] || { echo "scheduler not healthy" >&2; exit 1; }
head -4 "$WORK/sched-$TAG.log"
SCHED_PID=$(pgrep -f 'bin/green-scheduler'); echo "scheduler pid $SCHED_PID"

check_snapshot() {
  python3 - "$GS/green-plugin/.runtime/carbon-inputs.json" "$TS" "$TRACE" "$POWER" <<'EOF'
import json, sys
from datetime import datetime
d = json.load(open(sys.argv[1]))
want = datetime.fromisoformat(sys.argv[2].replace('Z', '+00:00'))
assert d['mode'] == 'trace' and datetime.fromisoformat(d['replay_at']) == want, d['replay_at']
assert d['trace_file'] == sys.argv[3], d['trace_file']
assert d.get('power_profile', 'synthetic') == sys.argv[4], d.get('power_profile')
assert all(r['status'] == 'trace' for r in d['regions'].values())
EOF
  [[ "$(pgrep -f 'bin/green-scheduler')" == "$SCHED_PID" ]] || { echo "scheduler pid changed/died" >&2; exit 1; }
}

cd "$GS"
batch() {  # batch <round> <policy>
  local round="$1" policy="$2" out session
  check_snapshot
  [[ $SCRAPE == 1 ]] && python3 scripts/scrape_metrics.py green-plugin/.runtime/kubeconfig "$MDIR/r${round}-${policy}-before.txt" >/dev/null
  out=$(python3 scripts/run_baseline.py --context kind-green-six --scheduler "$policy" \
      --workers-per-region 2 --cpu 1 --input-region italy --runs 1 --jobs 6 \
      --limit 300000 --repeats 30 --timeout "$TIMEOUT" \
      --carbon-snapshot green-plugin/.runtime/carbon-inputs.json 2>&1) || { echo "$out"; echo "BATCH FAILED: round $round $policy" >&2; exit 2; }
  echo "$out"
  [[ $SCRAPE == 1 ]] && python3 scripts/scrape_metrics.py green-plugin/.runtime/kubeconfig "$MDIR/r${round}-${policy}-after.txt" >/dev/null
  session=$(echo "$out" | sed -n 's#^Results: .*/results/##p')
  printf '%s\t%s\t%s\t%s\t%s\n' "$TAG" "$TS" "$round" "$policy" "$session" >> "$LOG"
}

D=default-scheduler; E=energy-scheduler; G=green-scheduler
batch warmup $G
if [[ "$MODE" == d ]]; then
  for p in $D $E $G; do batch 1 "$p"; done
  for p in $E $G $D; do batch 2 "$p"; done
  for p in $G $D $E; do batch 3 "$p"; done
else
  case "$TAG" in
    *00|*08|*16) O1="$D $E $G"; O2="$E $G $D" ;;
    *)           O1="$G $D $E"; O2="$D $E $G" ;;
  esac
  for p in $O1; do batch 1 "$p"; done
  for p in $O2; do batch 2 "$p"; done
fi
echo "DONE $TAG -> $LOG"
