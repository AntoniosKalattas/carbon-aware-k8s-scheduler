# D. Carbon trace replay (Nov 21, 2026)

If the carbon signal changes and power stays fixed, does `green-scheduler`
follow it, and does `energy-scheduler` ignore it?

Measured: placement, completion, restarts, workload timers, batch time,
scheduler latency metrics. Modeled: energy and emissions, from the synthetic
40/60/80 W power, the fixed 10.5 s runtime, and the made-up `synthetic-demo`
trace. None of the energy/emissions numbers are real measurements.

## Setup

| Item | Value |
|---|---|
| Cluster | `kind-green-six`, Kubernetes v1.37.0 (kind v0.33.0, node image pinned by digest), 1 control plane + 6 workers, all `benchmark=true` (2 per region) |
| Host | i7-9750H laptop (6 cores, 12 threads), Docker 28.3.2 VM with 12 CPUs / 7.65 GiB. An idle 4-node kind cluster (`kind`) was also running on the same VM. |
| Image | `python:3.12.8-slim`, digest `sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0`, preloaded with `crictl pull`. Every Job reported it. |
| Workload | `--limit 300000 --repeats 30` (checksum 779910), `--cpu 1`, 128 MiB, `--input-region italy`, 6 Jobs per batch, `--timeout 120` |
| Scheduler | one `bin/green-scheduler` at `--v=4`, restarted per timestamp with `start.sh kind-green-six --trace ../carbon/demo-trace.csv --at <T>`. `default-scheduler` is the in-cluster one. |
| Trace | `carbon/demo-trace.csv`, SHA-256 `9f44c6d9b398723fe8a2e9c822e93abd93d1c9c4d278432981fa74cfdeb58d24`. No fallbacks at any timestamp. |
| Design | per timestamp: 1 discarded warm-up (carbon), then 3 rounds in rotated order (D,E,C / E,C,D / C,D,E). 27 measured batches (162 Jobs) + 3 warm-ups (18 Jobs). |

Every session, default included, archived the active `carbon-inputs.json`, so
all three policies' modeled emissions use the same carbon values. Before each
batch the driver checked `replay_at` and that the scheduler PID hadn't changed.

## Sessions

Index: `analysis/replay-sessions.json`. Folders are in `results/`.

| Replay time (UTC) | Warm-up (discarded) | Round | Default | Energy | Carbon |
|---|---|---:|---|---|---|
| 00:00 | `20261121T104059Z-f45e8a` | 1 | `20261121T104159Z-61c431` | `20261121T104303Z-4ee867` | `20261121T104356Z-a5c420` |
|  |  | 2 | `20261121T104658Z-a9de31` | `20261121T104450Z-1cb979` | `20261121T104555Z-d3c93e` |
|  |  | 3 | `20261121T104837Z-2b1680` | `20261121T104926Z-577c1f` | `20261121T104746Z-30a36a` |
| 01:00 | `20261121T105039Z-b823a8` | 1 | `20261121T105132Z-e64caf` | `20261121T105228Z-7f1f33` | `20261121T105324Z-9adf92` |
|  |  | 2 | `20261121T105605Z-303175` | `20261121T105416Z-e1b3c8` | `20261121T105511Z-f98cc2` |
|  |  | 3 | `20261121T105753Z-857ce4` | `20261121T105844Z-3d9a51` | `20261121T105703Z-2bc826` |
| 02:00 | `20261121T105949Z-148be0` | 1 | `20261121T110043Z-63ba30` | `20261121T110130Z-7c904e` | `20261121T110220Z-d392be` |
|  |  | 2 | `20261121T110500Z-48e5b2` | `20261121T110316Z-b1c795` | `20261121T110407Z-8723fb` |
|  |  | 3 | `20261121T110646Z-565d69` | `20261121T110734Z-7c65d4` | `20261121T110559Z-d35032` |

## Results

All 30 batches succeeded: 180/180 Jobs, 0 restarts, no timeouts, checksum
779910 in every log. With 1-CPU requests a whole batch always fit in the
preferred region.

3 batches x 6 Jobs per row. Carbon in gCO2e/kWh, C/G/I = Cyprus/Greece/Italy.
From `tables.md` section D.

| Replay time (UTC) | Carbon C/G/I | Policy | Placement C/G/I | Mean batch s | Mean added wait s | Modeled gCO2e/job |
|---|---|---|---|---:|---:|---:|
| 00:00 | 700/350/100 | Default | 6/6/6 | 50.63 | 0.701 | 0.0554 |
| 00:00 | 700/350/100 | Energy-aware | 18/0/0 | 53.04 | 1.001 | 0.0817 |
| 00:00 | 700/350/100 | Carbon-aware | 0/0/18 | 52.38 | 0.102 | 0.0233 |
| 01:00 | 50/400/600 | Default | 6/6/6 | 52.16 | 0.701 | 0.0719 |
| 01:00 | 50/400/600 | Energy-aware | 18/0/0 | 51.62 | 1.001 | 0.0058 |
| 01:00 | 50/400/600 | Carbon-aware | 18/0/0 | 49.15 | 1.001 | 0.0058 |
| 02:00 | 600/50/800 | Default | 6/6/6 | 48.19 | 0.701 | 0.0885 |
| 02:00 | 600/50/800 | Energy-aware | 18/0/0 | 46.61 | 1.001 | 0.0700 |
| 02:00 | 600/50/800 | Carbon-aware | 0/18/0 | 49.18 | 1.001 | 0.0087 |

Carbon sent all 6 Jobs to the expected region every time (Italy, Cyprus,
Greece). The split between the two tied workers in that region varied (6/0,
4/2, 5/1...). Energy always used Cyprus. Default put exactly one Job per worker.

![Replay placement and modeled emissions](figures/replay.png)

## Takeaways

1. Placement follows the replayed signal. Only the trace timestamp changed, and
   carbon moved Italy -> Cyprus -> Greece, matching the lowest watts x carbon
   (8000, 2000, 3000 W·g/kWh).
2. Energy ignores carbon, so its emissions just track Cyprus's value: worst at
   00:00 (0.0817 g/job), tied best at 01:00 (0.0058, same placement as carbon),
   8x carbon at 02:00 (0.0700 vs 0.0087).
3. Against default, carbon's modeled g/job was 58%, 92% and 90% lower at the
   three timestamps. That's a property of the made-up inputs, not a saving.
4. Locality loses. Input was always in Italy, so carbon only got the 0.10 s
   wait at 00:00 and paid 1.00 s otherwise (default: 0.70 s). There's no
   locality term in the score.
5. No timing difference. Mean batch times of 46.6-53.0 s overlap heavily
   (per-condition ranges roughly 44-62 s).

## Scheduler overhead (custom scheduler only)

Drivers: `scripts/run_replay.sh d`, `scripts/scrape_metrics.py`,
`scripts/metrics_deltas.py` (see the green-scheduler README). We scraped
`/metrics` (port 10269, client cert from the kubeconfig) before and after each
measured batch and summed the deltas over the 27 batches. Raw numbers in
`analysis/replay-overhead.json`.

| Metric (delta over measured batches) | `energy-scheduler` | `green-scheduler` |
|---|---:|---:|
| `scheduler_scheduling_attempt_duration_seconds` (result=scheduled): attempts | 54 | 54 |
| Mean per-attempt scheduling latency | 15.5 ms | 15.0 ms |
| `scheduler_framework_extension_point_duration_seconds` (Score): mean | 0.13 ms | 0.16 ms |

The GreenScore entry in `scheduler_plugin_execution_duration_seconds` is
sampled (~10%) with no profile label: 42 samples, ~2.9 µs mean (both profiles).

So ~15 ms per attempt, of which Score is ~1%, and GreenScore a few µs per node.
But the attempt metric includes the bind call, which probably dominates, and
there's no no-GreenScore run here to compare against. `default-scheduler` wasn't
scraped. The [overhead control](overhead-control.md) covers that comparison.

## Limitations

- Made-up inputs: trace, power and the 10.5 s runtime are invented, so the
  emissions only illustrate the objective.
- Shared hardware: all six "regions" are containers on one laptop, next to an
  idle second kind cluster. The data wait is a `sleep`.
- Different host from A-C: CPU work took 41-46 s per Job here vs 10.4-12.2 s
  before, so batch times aren't comparable. Placement doesn't care, since the
  model uses a fixed 10.5 s everywhere.
- Small sample: 3 batches of 6 Jobs per condition, 1 s polling on batch time.
- Ties: both workers in the preferred region score 100, so the split between
  them is arbitrary. Piling a whole batch into one region is a property of this
  simple objective, not something you'd want in production.
