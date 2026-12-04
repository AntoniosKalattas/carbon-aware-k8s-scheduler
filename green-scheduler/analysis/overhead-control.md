# Scheduler overhead control (Nov 21, 2026)

How much does GreenScore cost compared with the same scheduler binary and
process without it? Everything here is measured (scheduler metrics and Go
benchmarks) on one laptop. No energy or carbon numbers involved.

## Setup

- Scheduler: one `bin/green-scheduler` process launched once with
  `bash scripts/start.sh kind-green-six` (fixed synthetic inputs, no trace),
  `--v=4`.
- Profiles: `baseline-scheduler` runs the framework defaults with no GreenScore
  (score plugins per the startup log: TaintToleration, NodeAffinity,
  NodeResourcesFit, PodTopologySpread, InterPodAffinity, DynamicResources,
  NodeResourcesBalancedAllocation, ImageLocality). `energy-scheduler` and
  `green-scheduler` disable all default score plugins and use only GreenScore.
  Filters are the same.
- Cluster: `kind-green-six`, 6 eligible workers, Kubernetes v1.37.0. Host
  i7-9750H, Docker VM 12 CPUs / 7.65 GiB, an idle second kind cluster on the
  same VM.
- Workload: 30 Jobs per batch, `--cpu 1 --limit 10000 --repeats 1
  --workers-per-region 2 --timeout 120`, no input region, image digest
  `sha256:2199a628…92a2f0`.
- Design: one discarded warm-up per profile, then 5 rounds x 3 profiles in
  rotated order (B,E,G / E,G,B / G,B,E / B,E,G / E,G,B). 15 batches, 450 Jobs.
- Metrics: `/metrics` on 127.0.0.1:10269 scraped right before and after each
  batch, histogram deltas summed over measured batches. Raw data in
  `overhead-control.json`. Scripts: `scripts/run_overhead_control.sh`,
  `scripts/scrape_metrics.py`, `scripts/metrics_deltas.py`.

All 18 batches (warm-ups included) succeeded: 540/540 Jobs, 0 restarts,
checksum 1229 everywhere, one image digest. Placement per batch: baseline 5 per
worker (10/10/10), energy 22 Cyprus + 8 Greece, green 22 Italy + 8 Greece. The
custom profiles fill both preferred workers (11 pods each) and spill to the
next region.

## Scheduling latency (150 pods per profile)

p50/p95 are interpolated inside coarse exponential buckets, so they're rough.

| Profile | Attempts | Attempt mean | Attempt p50 | Attempt p95 | Score-phase mean | Score-phase p95 |
|---|---:|---:|---:|---:|---:|---:|
| `baseline-scheduler` (no GreenScore) | 150 | 45.2 ms | ~28.7 ms | ~164 ms | 0.158 ms | ~0.35 ms |
| `energy-scheduler` | 150 | 33.7 ms | ~18.5 ms | ~116 ms | 0.117 ms | ~0.20 ms |
| `green-scheduler` | 150 | 27.5 ms | ~21.8 ms | ~63 ms | 0.100 ms | ~0.20 ms |

Per-round attempt means (ms):

| Profile | Round 1 | Round 2 | Round 3 | Round 4 | Round 5 |
|---|---:|---:|---:|---:|---:|
| baseline | 55.4 | 36.0 | 49.8 | 58.5 | 26.6 |
| energy | 26.3 | 32.0 | 23.1 | 63.5 | 23.5 |
| green | 21.2 | 35.0 | 25.4 | 25.7 | 30.4 |

Score-phase mean per round (ms): baseline 0.135-0.194, energy 0.104-0.148,
green 0.088-0.113.

The GreenScore entry in `scheduler_plugin_execution_duration_seconds` is
sampled (~10% of cycles) and has no profile label: 133 samples, mean 2.6 µs,
all in the lowest bucket (<= 10 µs).

Note that `scheduling_attempt_duration_seconds` includes the bind call to the
API server. With 30 pods arriving at once, binding and API queueing dominate.

## Go micro-benchmark

`go test -run '^$' -bench . -benchmem -count 5 ./internal/model/`, same host,
Go 1.27.3. Medians of 5 runs, 0 allocations. Raw output in `overhead-bench.txt`.

| Benchmark | Median |
|---|---:|
| `Score` for one node, energy mode | 148 ns |
| `Score` for one node, carbon mode | 140 ns |
| Score phase over 3 nodes (carbon) | 426 ns |
| Score phase over 6 nodes (carbon) | 871 ns |
| Score phase over 100 nodes (carbon) | 15.2 µs |

`Score` recomputes min/max cost over the 3 regions every call, so it's about
150 ns per node, linear in node count.

## Takeaways

- GreenScore itself is cheap: ~0.14 µs per node in isolation, ~2.6 µs per call
  inside the scheduler. For 6 nodes that's under 0.02 ms per pod against
  attempt latencies in the tens of ms.
- Green being faster than baseline here is noise, not a speed-up. Per-round
  means overlap a lot (21-35 ms vs 27-59 ms), binding dominates the metric, and
  it's 150 attempts on a shared laptop.
- The Score phase was cheaper with GreenScore in every round (0.100 / 0.117 vs
  0.158 ms), because the custom profiles replace the whole default score set
  with one arithmetic plugin. So this compares "GreenScore only" with "default
  score plugins", not "defaults plus GreenScore". The micro-benchmark is what
  isolates GreenScore's own cost.
- The in-cluster `default-scheduler` is a different process inside the control
  plane container and wasn't scraped, so it's not part of this comparison.

## Sessions

| Round | Profile | Session |
|---|---|---|
| warmup | baseline-scheduler | `20261121T120347Z-4546c5` |
| warmup | energy-scheduler | `20261121T120412Z-483580` |
| warmup | green-scheduler | `20261121T120431Z-c4fa38` |
| 1 | baseline-scheduler | `20261121T120453Z-431522` |
| 1 | energy-scheduler | `20261121T120515Z-9ade0b` |
| 1 | green-scheduler | `20261121T120535Z-a50dbc` |
| 2 | energy-scheduler | `20261121T120557Z-ed77de` |
| 2 | green-scheduler | `20261121T120616Z-71589c` |
| 2 | baseline-scheduler | `20261121T120634Z-a22ce6` |
| 3 | green-scheduler | `20261121T120651Z-f9612a` |
| 3 | baseline-scheduler | `20261121T120710Z-f97502` |
| 3 | energy-scheduler | `20261121T120727Z-4cf862` |
| 4 | baseline-scheduler | `20261121T120746Z-344aec` |
| 4 | energy-scheduler | `20261121T120804Z-c2c436` |
| 4 | green-scheduler | `20261121T120823Z-9b165c` |
| 5 | energy-scheduler | `20261121T120840Z-9ec14e` |
| 5 | green-scheduler | `20261121T120858Z-1db350` |
| 5 | baseline-scheduler | `20261121T120922Z-f85326` |
