# Carbon aware Kubernetes scheduler

CS452 / EPL452 Datacenter Computing project by Antonios Kalattas and Alexandros
Georgiou. The project evaluates how energy and carbon objectives change the
placement of independent CPU batch jobs and their estimated environmental cost.

The prototype uses Kubernetes v1.37.0 in kind and a Go Scheduling Framework
plugin named `GreenScore`. Three policies run the same benchmark:

| Scheduler | Placement objective |
|---|---|
| `default-scheduler` | Standard Kubernetes scheduling |
| `energy-scheduler` | Lowest modeled job energy among feasible workers |
| `green-scheduler` | Lowest modeled job energy multiplied by carbon intensity |

Default resource feasibility filters remain enabled. The two custom profiles
use GreenScore as their sole Score plugin. Region labels represent Cyprus,
Greece, and Italy on containers sharing one laptop's physical resources.

## Start here

- [Cluster setup, benchmark commands, and measured results](green-scheduler/README.md)
- [Build and start the Go scheduler](green-scheduler/green-plugin/README.md)
- [Replay carbon intensity CSV snapshots](green-scheduler/carbon/README.md)
- [Raw experiment evidence](green-scheduler/results/)
- [Aggregated tables and figures](green-scheduler/analysis/tables.md), regenerate with `python3 green-scheduler/scripts/analyze_results.py`
- [Full project guide (PDF)](docs/project-guide.pdf)

From the repository root, check the Python components with:

```bash
python3 -m unittest discover -s green-scheduler/tests -v
```

## Verified experiments

The fixed-work workload counts primes through 300,000 by trial division and
repeats that calculation 30 times. Its checksum is `779910`. Jobs request
128 MiB of memory and use either one CPU for the latency comparison or three
CPUs for the reservation-capacity comparison. The process remains single-threaded.

On November 10, 2026, latency experiments compared all three policies with input
data assigned to Italy or Cyprus. Three batches of six Jobs per condition
completed successfully, totaling 108 Jobs. The simulated data stage modeled 20
serial requests with 5 ms local RTT or 50 ms remote RTT. Observed added waits
matched the prescribed 0.10 s local and 1.00 s remote delays.

On November 11, 2026, eight batches compared one versus two eligible workers per
region within the same six-worker kind cluster. All 48 Jobs succeeded.

| Eligible workers per region | Placement per six-job batch | Mean added wait | Mean CPU workload elapsed time | Mean observed batch time |
|---|---|---:|---:|---:|
| 1 | 3 Italy, 3 Greece | 0.550 s | 10.403 s | 15.189 s |
| 2 | 3 on each Italian worker | 0.100 s | 10.420 s | 14.674 s |

The three-CPU requests made at most three benchmark Pods fit concurrently on
one ten-CPU worker. Adding a second eligible Italian worker allowed all six
Jobs to remain near their simulated input. The mean observed batch reduction
was 0.515 s (3.39%), with overlapping ranges and roughly one-second polling
resolution. See the detailed README for methods and session identifiers.

On November 21, 2026, the carbon trace replay ran on the six-worker cluster with
all six workers eligible, one-CPU Jobs, and Italy input. It used
`demo-trace.csv` at 00:00, 01:00, and 02:00 UTC, with 3 rotated rounds of all
three policies per timestamp. All 27 batches (162 Jobs) and 3 warm-ups succeeded
with zero restarts and checksum `779910`.

| Replay time (UTC) | Synthetic carbon C/G/I (gCO2e/kWh) | Default placement C/G/I | Energy placement | Carbon placement | Modeled gCO2e/job, default / energy / carbon |
|---|---|---|---|---|---|
| 00:00 | 700/350/100 | 6/6/6 | 18 Cyprus | 18 Italy | 0.0554 / 0.0817 / 0.0233 |
| 01:00 | 50/400/600 | 6/6/6 | 18 Cyprus | 18 Cyprus | 0.0719 / 0.0058 / 0.0058 |
| 02:00 | 600/50/800 | 6/6/6 | 18 Cyprus | 18 Greece | 0.0885 / 0.0700 / 0.0087 |

The carbon policy's measured placement followed the replayed signal at every
timestamp. The energy policy stayed in Cyprus throughout. Emissions are modeled
from the synthetic trace and power profile, not measured. These runs used a
slower host than the earlier experiments (about 41 to 46 s of CPU work per Job),
so their batch times are not comparable with the tables above. Scheduler metrics
showed about 15 ms per scheduling attempt for both custom profiles, with the
Score phase averaging 0.13 to 0.16 ms. See
[the replay results](green-scheduler/analysis/replay-results.md) for sessions,
the overhead caveats, and limitations.

Also on November 21, 2026, an overhead control compared `baseline-scheduler` with
the GreenScore profiles. `baseline-scheduler` is the same binary and process with
the default plugins and no GreenScore. The design was 5 rotated rounds of
30-Job batches per profile, 450 measured Jobs, all succeeded. Mean scheduling
attempt latency (approximate p95) was 45.2 ms (~164 ms) for baseline and
27.5 ms (~63 ms) for green. Per-round means overlapped heavily and the metric
includes the binding call, so no end-to-end difference is resolved. The Score
phase averaged 0.158 ms for baseline vs 0.100 ms for green, because the custom
profiles replace the default Score plugins. A Go micro-benchmark puts GreenScore
at about 140 ns per node. See
[overhead control](green-scheduler/analysis/overhead-control.md).

Experiment E replaced the synthetic trace with **recorded** Electricity Maps 2024
hourly life-cycle carbon intensity (CY, GR, IT) for 2024-10-16. It also replaced
the invented powers with a **documented** per-job power profile derived from
SPECpower_ssj2008 results. That profile assumes newest-generation servers in
Cyprus, mid-generation in Italy, and oldest in Greece. Six replay times ran
(00:00 to 20:00 UTC, every 4 h), each with 2 rotated rounds of all three
policies: 36 batches and 216 Jobs, plus 6 warm-ups, all succeeded with zero
restarts and checksum `779910`.

The carbon policy placed every Job in the region with the lowest modeled
watts × carbon cost: Italy, Italy, Greece, Cyprus, Italy, Italy. That was the
lowest-intensity grid at only 3 of the 6 times, because the documented power
mapping shifts the choice. The energy policy stayed in Cyprus.

| Policy (72 Jobs each) | Cumulative modeled gCO2e | vs default |
|---|---:|---:|
| Default | 0.3243 | — |
| Energy-aware | 0.2920 | −10.0% |
| Carbon-aware | 0.2181 | −32.8% |

These emissions are modeled from recorded carbon data and documented, not
measured, power. See
[real replay results](green-scheduler/analysis/real-replay-results.md) for the
data citation, power sources, mapping assumption, and limitations.

## Carbon replay and interpretation

The scheduler supports repeatable CSV snapshots selected at an explicit trace
timestamp. A new snapshot is selected at scheduler startup for each replay
condition. The included demonstration trace is labeled `synthetic-demo` and
changes the preferred carbon region across three timestamps. Recorded datasets
can use the same schema with their actual source recorded in each row.

Modeled power, carbon values, and the fixed 10.5 s predicted runtime are explicit
experimental assumptions. Measured outputs cover placement, workload timings,
completion, and restarts. The delay stage uses `sleep` to represent serial data
access latency. Estimated energy and emissions depend on the chosen model.

Further work includes measured per-node power, live (rather than replayed)
carbon input collection, and a real multi-node cluster. Keep Kubernetes credentials in the ignored
`green-scheduler/green-plugin/.runtime/` directory.
