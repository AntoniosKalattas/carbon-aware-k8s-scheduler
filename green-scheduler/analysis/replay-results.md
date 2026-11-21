# D. Carbon trace replay results (November 21, 2026)

This experiment tested one question: when the carbon intensity signal changes
and the energy profiles stay fixed, does `green-scheduler` placement follow the
signal, and does `energy-scheduler` ignore it?

**Measured:** Pod placement, completion, restarts, workload timers, batch time,
and scheduler latency metrics.
**Modeled:** energy and emissions. They come from the synthetic 40/60/80 W power
profile, the fixed 10.5 s predicted runtime, and the invented `synthetic-demo`
carbon trace. They are not measurements of real hardware or real regions.

## Setup

| Item | Value |
|---|---|
| Cluster | `kind-green-six`, Kubernetes v1.37.0 (kind v0.33.0, node image pinned by digest), 1 control plane and 6 workers. All six workers had `benchmark=true`, giving 2 per region. |
| Host | One Intel Core i7-9750H laptop (6 cores, 12 threads). Docker 28.3.2 VM with 12 CPUs and 7.65 GiB. All "regions" are containers on this one machine. A separate, idle 4-node kind cluster (`kind`) was also running on the same Docker VM. |
| Image | `python:3.12.8-slim`, digest `sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0`, preloaded with `crictl pull` on all six workers. Every Job reported this digest. |
| Workload | `--limit 300000 --repeats 30` (checksum 779910), `--cpu 1`, 128 MiB memory, `--input-region italy`, 6 Jobs per batch, `--timeout 120`. |
| Scheduler | One `bin/green-scheduler` process at a time with `--v=4`, restarted for each timestamp with `start.sh kind-green-six --trace ../carbon/demo-trace.csv --at <T>`. `default-scheduler` is the in-cluster kube-scheduler. |
| Trace | `carbon/demo-trace.csv`, SHA-256 `9f44c6d9b398723fe8a2e9c822e93abd93d1c9c4d278432981fa74cfdeb58d24`. All three regions had status `trace` (no fallback) at every timestamp. |
| Design | For each timestamp: 1 warm-up carbon batch (discarded), then 3 rounds with rotated policy order (D,E,C / E,C,D / C,D,E). That makes 27 measured batches (162 Jobs) and 3 warm-ups (18 Jobs). Each session archives the active scheduler's `carbon-inputs.json`. |

The `carbon-inputs.json` snapshot was archived in every session, including the
default-policy sessions, so all three policies use the same carbon values in the
modeled emissions. Before each batch, the driver checked that the snapshot's
`replay_at` matched the timestamp and that the scheduler process was the same one.

## Sessions

The session index is in `analysis/replay-sessions.json`. Session folders are in `results/`.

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

All 27 measured batches and 3 warm-ups succeeded: 180/180 Jobs `Succeeded`,
0 restarts, no timeouts, and checksum 779910 in every Pod log. No Job waited for
capacity. With 1-CPU requests, all six Jobs of a batch fit within the preferred
region every time.

Each condition has 3 batches of 6 Jobs (18 Jobs). Carbon values are in gCO2e/kWh
(C/G/I = Cyprus/Greece/Italy). The table comes from `scripts/analyze_results.py`
(section D of `tables.md`).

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

Placement per batch:

- **Carbon-aware.** All 6 Jobs went to the expected region at every timestamp:
  Italy at 00:00, Cyprus at 01:00, Greece at 02:00. Across the two equally scored
  workers in that region, the split varied between batches (for example 6/0,
  4/2, 5/1).
- **Energy-aware.** All 6 Jobs went to Cyprus in every batch, regardless of the carbon values.
- **Default.** Exactly one Job per worker (2 per region) in every batch.

![Replay placement and modeled emissions](figures/replay.png)

## What it shows

1. **Placement follows the replayed carbon signal.** With the power profiles and
   workload unchanged, only restarting the scheduler with a new trace timestamp
   moved all carbon-policy Jobs from Italy to Cyprus to Greece. This matches the
   expected preferred regions (lowest watts x carbon: 8000, 2000, and 3000 W·g/kWh).
2. **The energy policy ignores carbon.** It placed every Job in Cyprus at all
   three timestamps. Its modeled emissions therefore depend entirely on Cyprus's
   carbon value: worst of the three policies at 00:00 (0.0817 g/job), tied best
   at 01:00 (0.0058 g/job, same placement as carbon), and 8x the carbon policy at
   02:00 (0.0700 vs 0.0087 g/job).
3. **Modeled emissions, carbon vs default.** Under the synthetic model, the carbon
   policy's modeled gCO2e per job was 58% lower than default at 00:00, 92% lower at
   01:00, and 90% lower at 02:00. These percentages are a property of the invented
   inputs, not a measured saving.
4. **Locality trade-off.** Input data was always in Italy. The carbon policy got
   the 0.10 s local wait only at 00:00. At 01:00 and 02:00 it took the 1.00 s
   remote wait, versus 0.70 s for default. The score has no locality term, so
   carbon wins over locality when the two conflict.
5. **No performance difference was resolved.** Mean batch times (46.6 to 53.0 s)
   overlap heavily across policies (per-condition ranges about 44 to 62 s).
   Policy order rotation does not remove host noise at this sample size.

## Scheduler overhead (measured, custom scheduler only)

The drivers are `scripts/run_replay.sh d`, `scripts/scrape_metrics.py`, and
`scripts/metrics_deltas.py`; see the reproduction section in
`green-scheduler/README.md`. I scraped the custom scheduler's `/metrics` endpoint (port 10269, client-cert
auth from the private kubeconfig) before and after every measured batch, then
summed the histogram deltas over the 27 batches. The raw deltas are in
`analysis/replay-overhead.json`.

| Metric (delta over measured batches) | `energy-scheduler` | `green-scheduler` |
|---|---:|---:|
| `scheduler_scheduling_attempt_duration_seconds` (result=scheduled): attempts | 54 | 54 |
| Mean per-attempt scheduling latency | 15.5 ms | 15.0 ms |
| `scheduler_framework_extension_point_duration_seconds` (Score): mean | 0.13 ms | 0.16 ms |

`scheduler_plugin_execution_duration_seconds` for GreenScore Score is sampled
(about 10% of cycles) and carries no profile label. It recorded 42 samples with
a mean of about 2.9 µs per call (both profiles combined).

Interpretation: each attempt took about 15 ms end to end, and the whole Score
phase was about 1% of that. GreenScore itself is a few microseconds per
node. Two limits apply. First, the attempt metric includes the binding API call
to the kind API server, which likely dominates. Second, there is no run without
GreenScore in the same binary, so this does not isolate GreenScore's marginal
cost. `default-scheduler` runs inside the cluster and was not scraped, so it is
not compared here.

## Limitations

- **Synthetic inputs.** The carbon trace, power profiles, and 10.5 s predicted
  runtime are invented. Modeled emissions illustrate the policy's objective, not
  real savings.
- **Shared hardware.** All six "regions" are containers on one laptop, with an
  idle second kind cluster running alongside. The data-access wait is a modeled
  `sleep`.
- **Different host from experiments A–C.** On this i7-9750H host the CPU workload
  took a mean of 41 to 46 s per Job, versus about 10.4 to 12.2 s in the earlier
  sessions. Replay batch times are therefore not comparable with A–C. Placement
  does not depend on runtime, because the model applies the same fixed 10.5 s to
  every node.
- **Tiny sample.** 3 batches of 6 Jobs per condition, with one-second polling
  resolution on batch time.
- **Ties within a region.** Both workers in the preferred region receive score
  100, so the split between them is arbitrary. Concentrating a whole batch in one
  region is a property of this simple objective, not a production-ready policy.
