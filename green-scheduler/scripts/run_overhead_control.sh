#!/usr/bin/env bash
# Overhead control (analysis/overhead-control.md): one scheduler launch with fixed
# inputs, one discarded warm-up batch per profile, then 5 rotated rounds of
# baseline-scheduler / energy-scheduler / green-scheduler, 30 small Jobs per batch.
# Metrics are scraped before and after every batch.
#
# Usage (from anywhere; requires context kind-green-six and a built bin/green-scheduler):
#   bash green-scheduler/scripts/run_overhead_control.sh
#   python3 green-scheduler/scripts/metrics_deltas.py --tsv "$WORK/overhead.tsv" \
#     --metrics-dir "$WORK/metrics-overhead" --out green-scheduler/analysis/overhead-control.json
# WORK defaults to green-scheduler/.work (override with WORK_DIR).
set -euo pipefail
GS="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${WORK_DIR:-$GS/.work}"; mkdir -p "$WORK"
LOG="$WORK/overhead.tsv"; MDIR="$WORK/metrics-overhead"; mkdir -p "$MDIR"; : > "$LOG"

pkill -f 'bin/green-scheduler' || true   # only one custom scheduler at a time
for i in $(seq 1 30); do pgrep -f 'bin/green-scheduler' >/dev/null || break; sleep 1; done
pgrep -f 'bin/green-scheduler' >/dev/null && { echo "scheduler did not stop" >&2; exit 1; }

cd "$GS/green-plugin"
nohup bash scripts/start.sh kind-green-six > "$WORK/sched-overhead.log" 2>&1 &
for i in $(seq 1 60); do [[ "$(curl -sk https://127.0.0.1:10269/healthz || true)" == ok ]] && break; sleep 1; done
[[ "$(curl -sk https://127.0.0.1:10269/healthz || true)" == ok ]] || { echo "scheduler not healthy" >&2; exit 1; }
head -4 "$WORK/sched-overhead.log"
SCHED_PID=$(pgrep -f 'bin/green-scheduler'); echo "scheduler pid $SCHED_PID"

cd "$GS"
batch() {  # batch <round> <policy>
  local round="$1" policy="$2" out session
  [[ "$(pgrep -f 'bin/green-scheduler')" == "$SCHED_PID" ]] || { echo "scheduler pid changed/died" >&2; exit 1; }
  python3 scripts/scrape_metrics.py green-plugin/.runtime/kubeconfig "$MDIR/r${round}-${policy}-before.txt" >/dev/null
  out=$(python3 scripts/run_baseline.py --context kind-green-six --scheduler "$policy" \
      --workers-per-region 2 --cpu 1 --runs 1 --jobs 30 --limit 10000 --repeats 1 --timeout 120 \
      --carbon-snapshot green-plugin/.runtime/carbon-inputs.json 2>&1) || { echo "$out"; echo "BATCH FAILED: round $round $policy" >&2; exit 2; }
  echo "$out"
  python3 scripts/scrape_metrics.py green-plugin/.runtime/kubeconfig "$MDIR/r${round}-${policy}-after.txt" >/dev/null
  session=$(echo "$out" | sed -n 's#^Results: .*/results/##p')
  printf '%s\t%s\t%s\n' "$round" "$policy" "$session" >> "$LOG"
}

B=baseline-scheduler; E=energy-scheduler; G=green-scheduler
batch warmup $B; batch warmup $E; batch warmup $G
batch 1 $B; batch 1 $E; batch 1 $G
batch 2 $E; batch 2 $G; batch 2 $B
batch 3 $G; batch 3 $B; batch 3 $E
batch 4 $B; batch 4 $E; batch 4 $G
batch 5 $E; batch 5 $G; batch 5 $B
echo "DONE overhead -> $LOG"
