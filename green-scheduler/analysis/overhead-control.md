# Scheduler overhead control (November 21, 2026)

Question: what does GreenScore cost compared with the **same scheduler binary
and process** running without GreenScore?

Everything below is **measured** on this one laptop: scheduler metrics and Go
micro-benchmarks. No energy or carbon values are involved.

## Setup

| Item | Value |
|---|---|
| Scheduler | One `bin/green-scheduler` process, `bash scripts/start.sh kind-green-six` (fixed synthetic inputs, no trace), `--v=4`, launched once for all batches. |
| Profiles | `baseline-scheduler`: framework default plugins, no overrides, no GreenScore. Its score-capable plugins per the startup log are TaintToleration, NodeAffinity, NodeResourcesFit, PodTopologySpread, InterPodAffinity, DynamicResources, NodeResourcesBalancedAllocation, and ImageLocality. `energy-scheduler` and `green-scheduler`: all default Score plugins disabled, GreenScore as the only Score plugin. Filters are identical. |
| Cluster | `kind-green-six`, 6 eligible workers (2 per region), Kubernetes v1.37.0; host i7-9750H, Docker VM 12 CPUs / 7.65 GiB; an idle second kind cluster on the same VM. |
| Workload | 30 Jobs per batch, `--cpu 1 --limit 10000 --repeats 1 --workers-per-region 2 --timeout 120`, no input region, image digest `sha256:2199a628…92a2f0`. |
| Design | One discarded warm-up batch per profile, then 5 rounds x 3 profiles with rotated order (B,E,G / E,G,B / G,B,E / B,E,G / E,G,B): 15 measured batches, 450 Jobs. |
| Metrics | `/metrics` on 127.0.0.1:10269 (client-certificate auth decoded from the private kubeconfig into a temporary directory and deleted after each scrape, the same method as experiment D). Scripts: `scripts/run_overhead_control.sh`, `scripts/scrape_metrics.py`, `scripts/metrics_deltas.py`. Scraped immediately before and after every batch; histogram deltas summed over the measured batches. Raw deltas and cumulative buckets are in `overhead-control.json`. |

All 18 batches (including warm-ups) succeeded: 540/540 Jobs, 0 restarts, checksum
1229 in every log, and one image digest. Placement per batch:

- **baseline:** 5 Jobs per worker (10/10/10).
- **energy:** 22 Cyprus and 8 Greece.
- **green:** 22 Italy and 8 Greece.

The custom profiles fill the two preferred workers (11 one-CPU Pods each) and then spill to the next-best region.

## End-to-end results (measured, 150 scheduled Pods per profile)

p50 and p95 are approximate: they are linearly interpolated inside the
histogram buckets, whose bounds are coarse (exponential).

| Profile | Attempts | Attempt mean | Attempt p50 | Attempt p95 | Score-phase mean | Score-phase p95 |
|---|---:|---:|---:|---:|---:|---:|
| `baseline-scheduler` (no GreenScore) | 150 | 45.2 ms | ~28.7 ms | ~164 ms | 0.158 ms | ~0.35 ms |
| `energy-scheduler` | 150 | 33.7 ms | ~18.5 ms | ~116 ms | 0.117 ms | ~0.20 ms |
| `green-scheduler` | 150 | 27.5 ms | ~21.8 ms | ~63 ms | 0.100 ms | ~0.20 ms |

Per-round attempt means (ms) show the noise:

| Profile | Round 1 | Round 2 | Round 3 | Round 4 | Round 5 |
|---|---:|---:|---:|---:|---:|
| baseline | 55.4 | 36.0 | 49.8 | 58.5 | 26.6 |
| energy | 26.3 | 32.0 | 23.1 | 63.5 | 23.5 |
| green | 21.2 | 35.0 | 25.4 | 25.7 | 30.4 |

Score-phase mean per round (ms): baseline 0.135–0.194, energy 0.104–0.148, green 0.088–0.113.

`scheduler_plugin_execution_duration_seconds` for GreenScore Score is sampled
(about 10% of cycles) and has no profile label. It recorded 133 samples with a
mean of 2.6 µs. All 133 fell in the lowest bucket (≤ 10 µs), so a percentile
cannot be resolved below 10 µs.

`scheduling_attempt_duration_seconds` covers the scheduling algorithm **and the
binding call** to the kind API server. 30 Pods arrive at once, so binding and
API-server queueing dominate it.

## Go micro-benchmark (measured, `analysis/overhead-bench.txt`)

`go test -run '^$' -bench . -benchmem -count 5 ./internal/model/`, on the same
host and Go 1.27.3. Values are medians of 5 runs; there were 0 allocations in every case.

| Benchmark | Median |
|---|---:|
| `Score` for one node, energy mode | 148 ns |
| `Score` for one node, carbon mode | 140 ns |
| Score phase over 3 nodes (carbon) | 426 ns |
| Score phase over 6 nodes (carbon) | 871 ns |
| Score phase over 100 nodes (carbon) | 15.2 µs |

`Score` recomputes the min and max cost over the 3 configured regions on every
call, so cost grows linearly with node count: about 150 ns per node.

## Interpretation

- **Marginal cost of GreenScore itself is microseconds or less.** In isolation
  it costs about 0.14 µs per node (micro-benchmark), or about 2.6 µs per call
  inside the scheduler (sampled metric, including framework wrapping). For the
  6 nodes here that is under 0.02 ms per Pod, against attempt latencies of
  tens of milliseconds.
- **Green minus baseline is negative here, and that is not a "speed-up" claim.**
  Mean attempt latency was 27.5 ms (green) vs 45.2 ms (baseline), and p95 was
  about 63 vs 164 ms. But per-round means overlap heavily (21–35 ms vs 27–59 ms)
  and binding dominates the metric. With 150 attempts per profile on a shared
  laptop, the end-to-end difference is not resolved and should be read as noise.
- **The Score phase was consistently cheaper with GreenScore.** It averaged
  0.100 ms (green) and 0.117 ms (energy) vs 0.158 ms (baseline), and was lower
  in every round. This is expected: the custom profiles replace the default
  Score plugins with one arithmetic plugin. So this control compares "GreenScore
  only" with "the default Score set", not "default set plus GreenScore". The
  GreenScore-only cost is what the micro-benchmark isolates.
- **Not compared:** the in-cluster `default-scheduler` (a different binary and
  process, inside the control-plane container) was not scraped, so it is not
  compared here.

## Sessions

The 30-Job sessions are in `results/`.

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
