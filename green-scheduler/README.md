# Benchmark, cluster setup and results

Benchmark workload, experiment runner, kind configs, the Go plugin, carbon
replay inputs and saved results. The three policies are described in the
[top-level README](../README.md).

## Workload

`workloads/cpu_benchmark.py` counts primes from 2 to `--limit` by trial
division, `--repeats` times. We used `--limit 300000 --repeats 30` (checksum
`779910`). Single process, single thread, stdlib only.

Each Job has one Pod, no retries (`backoffLimit: 0`, `restartPolicy: Never`),
128 MiB memory request/limit, and `--cpu` CPUs (default 1). Asking for 3 CPUs
only changes what fits on a node; the workload still uses one core. Workers are
picked by the `benchmark=true` label and `--scheduler` sets the policy.

With `--input-region`, the job first sleeps to fake 20 serial data requests:
5 ms RTT in the same region, 50 ms otherwise, so 0.10 s or 1.00 s total. The
worker's region comes from its node name (downward API). The CPU timer starts
after the sleep and both times are logged.

## Cluster setup

Needs Docker, kind, kubectl, Python 3, and Go for the plugin. Commands run from
this directory.

Three workers:

```bash
kind create cluster --name green --config cluster/kind-config.yaml
kubectl --context kind-green wait --for=condition=Ready nodes --all --timeout=180s
kubectl config use-context kind-green
kubectl label node green-worker green-worker2 green-worker3 benchmark=true --overwrite
```

Six workers (two per region):

```bash
kind create cluster --name green-six --config cluster/kind-config-six.yaml
kubectl --context kind-green-six wait --for=condition=Ready nodes --all --timeout=180s
kubectl config use-context kind-green-six
kubectl get nodes -L region,benchmark
```

Only workers 1-3 start with `benchmark=true`. For two eligible workers per
region:

```bash
kubectl label nodes green-six-worker4 green-six-worker5 green-six-worker6 benchmark=true --overwrite
```

Set them back to `false` to go back to one per region. The runner checks for
exactly `3 * --workers-per-region` eligible workers (and the per-region counts
in latency mode). All kind workers share the host's CPU and memory.

### Preload the image

`kind load docker-image` failed on our Mac, so pull straight into each worker:

```bash
for node in green-six-worker{,2,3,4,5,6}; do
  docker exec "$node" crictl pull docker.io/library/python:3.12.8-slim || break
done
```

Our runs used digest
`sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0`.
Use the same image for every policy in a comparison (`--image` to override).

## Running

Start the [custom scheduler](green-plugin/README.md) in another terminal and
leave it running for all policies. The runner refuses to start if the current
kubectl context doesn't match `--context`.

Smoke test (checksum `1229`):

```bash
python3 scripts/run_baseline.py --context kind-green --runs 1 --jobs 3 --limit 10000 --repeats 1
```

Full six-worker run:

```bash
python3 scripts/run_baseline.py --context kind-green-six \
  --scheduler green-scheduler --input-region italy --workers-per-region 2 \
  --runs 1 --jobs 6 --cpu 3 --limit 300000 --repeats 30 --timeout 60
```

For fair comparisons: preload images, warm up, rotate policy order, and keep
workload args and resources identical. The runner exits non-zero if a batch
fails or times out. Job deadline defaults to 600 s. `--keep` keeps the
namespaces around for debugging. For carbon replay (`--carbon-snapshot`) see
[carbon/README.md](carbon/README.md).

## Results layout

Each `results/<session>/` has:

- `settings.json` (runner args) and `nodes.json` (eligible nodes)
- `jobs.csv`: placement, status, timestamps, image IDs, restarts
- `batches.csv`: success count, batch time, throughput, timeout flag
- `run-N/`: submitted manifests, Job/Pod/event JSON, pod logs
- `carbon-inputs.json` if `--carbon-snapshot` was given

For the Nov 21 sessions (D, E, overhead control) the big Kubernetes dumps
(`nodes.json` and each `run-N/` `jobs.json`, `pods.json`, `events.json`,
`submitted.json`) are in `results-archive/*-k8s-dumps.tar.gz` instead of loose
files (25.6 MB raw, 1.2 MB packed). Summaries and pod logs are still loose. To
restore, from `green-scheduler/`:

```bash
for a in results-archive/*.tar.gz; do tar -xzf "$a" -C results; done
```

`analyze_results.py` only reads the summaries.

Latency-mode CSVs also have modeled/observed wait, CPU workload time and
process CPU time. `observed_batch_seconds` includes submission, API calls and
one-second polling, so use the workload timers for CPU time and wait.

## Nov 10: latency

Three batches of six 1-CPU Jobs per policy and input region, 108 Jobs total,
policy order rotated. Energy put everything in Cyprus, carbon put everything in
Italy, default put two per region.

| Input region | Policy | Mean modeled wait per Job | Mean observed batch time |
|---|---|---:|---:|
| Italy | Default | 0.70 s | 17.187 s |
| Italy | Energy | 1.00 s | 16.857 s |
| Italy | Carbon | 0.10 s | 16.351 s |
| Cyprus | Default | 0.70 s | 16.941 s |
| Cyprus | Energy | 0.10 s | 16.463 s |
| Cyprus | Carbon | 1.00 s | 16.386 s |

Observed waits matched the modeled ones. Too few batches to say anything about
batch time.

Sessions: `20261110T141507Z-91dc96` to `20261110T142005Z-55560e`. Earlier ones
that day are pilots. `20261110T142307Z-1cf77e` is a later 3-CPU pilot.

## Nov 11: eligible workers per region

Six-worker cluster, carbon scheduler, Italy input, six 3-CPU Jobs per batch.
One vs two eligible workers per region, four paired rounds with alternating
order. All 48 Jobs succeeded, zero restarts, same image digest.

| Eligible workers per region | Placement per batch | Mean observed wait per Job | Mean CPU workload elapsed time | Mean workload elapsed time including wait | Mean observed batch time |
|---|---|---:|---:|---:|---:|
| 1 | 3 Italy, 3 Greece | 0.550 s | 10.403 s | 10.953 s | 15.189 s |
| 2 | 3 on each Italian worker | 0.100 s | 10.420 s | 10.521 s | 14.674 s |

Only three 3-CPU pods fit on a ten-CPU worker, so with one Italian worker half
the batch spilled to Greece. Workload time dropped 0.433 s and batch time
0.515 s (3.39%), but the batch ranges overlap (15.181-15.198 s vs
14.130-15.220 s).

| Round | One eligible worker per region | Two eligible workers per region |
|---|---|---|
| 1 | `20261111T133101Z-633ffe` | `20261111T133117Z-d986ae` |
| 2 | `20261111T133147Z-831424` | `20261111T133132Z-c3f4b4` |
| 3 | `20261111T133203Z-e90cab` | `20261111T133219Z-26b001` |
| 4 | `20261111T133251Z-526518` | `20261111T133235Z-7368e2` |

The 13:29 sessions are pilots.

## Reproducing D, E and the overhead control

These scripts ran the Nov 21 experiments. They restart the custom scheduler
themselves, check before every batch that the scheduler PID and carbon snapshot
haven't changed, and stop on the first failed batch. Run from the repo root on
`kind-green-six` with all six workers eligible, the image preloaded and
`green-plugin/bin/green-scheduler` built. Scratch output (TSVs, metric scrapes,
scheduler logs) goes to `green-scheduler/.work/` (git-ignored, override with
`WORK_DIR`).

- `scripts/run_replay.sh d|e --at <T> --tag <tag>`: one replay timestamp, a
  warm-up then rotated rounds. `d` = demo trace, synthetic power, 3 rounds,
  metric scrapes. `e` = Electricity Maps trace, documented power, 2 rounds.
- `scripts/run_overhead_control.sh`: warm-ups plus 5 rotated rounds of
  baseline/energy/green, 30 Jobs per batch, metrics scraped around each batch.
- `scripts/scrape_metrics.py <kubeconfig> <out>`: scrapes
  `https://127.0.0.1:10269/metrics` using the kubeconfig's client cert (written
  to a temp dir and deleted right after).
- `scripts/metrics_deltas.py`: per-profile histogram deltas (count, mean,
  approx p50/p95) from the before/after scrapes.
- `scripts/verify_replay.py <tsv>...`: per-batch pass/fail on success,
  restarts, checksum, digest, snapshot time and placement.
- `scripts/build_replay_index.py d|e <tsv>...`: writes
  `analysis/replay-sessions.json` or `analysis/real-replay-sessions.json`.

```bash
W=green-scheduler/.work
# D (synthetic demo trace)
for t in 0000:00 0100:01 0200:02; do
  bash green-scheduler/scripts/run_replay.sh d --at 2026-11-11T${t#*:}:00:00Z --tag t${t%:*} || break
done
python3 green-scheduler/scripts/verify_replay.py $W/replay-t0{000,100,200}.tsv
python3 green-scheduler/scripts/build_replay_index.py d $W/replay-t0{000,100,200}.tsv
python3 green-scheduler/scripts/metrics_deltas.py \
  --tsv $W/replay-t0000.tsv --metrics-dir $W/metrics-t0000 \
  --tsv $W/replay-t0100.tsv --metrics-dir $W/metrics-t0100 \
  --tsv $W/replay-t0200.tsv --metrics-dir $W/metrics-t0200 --out $W/replay-overhead.json

# E (Electricity Maps 2024-10-16, documented power)
python3 green-scheduler/carbon/make_trace.py --day 2024-10-16
for h in 00 04 08 12 16 20; do
  bash green-scheduler/scripts/run_replay.sh e --at 2024-10-16T$h:00:00Z --tag e$h || break
done
python3 green-scheduler/scripts/verify_replay.py $W/replay-e{00,04,08,12,16,20}.tsv
python3 green-scheduler/scripts/build_replay_index.py e $W/replay-e{00,04,08,12,16,20}.tsv

# overhead control
bash green-scheduler/scripts/run_overhead_control.sh
python3 green-scheduler/scripts/metrics_deltas.py --tsv $W/overhead.tsv \
  --metrics-dir $W/metrics-overhead --out $W/overhead-control.json
(cd green-scheduler/green-plugin && go test -run '^$' -bench . -benchmem -count 5 ./internal/model/)

python3 green-scheduler/scripts/analyze_results.py
pkill -f bin/green-scheduler
```

`build_replay_index.py` overwrites the committed indexes unless you pass
`--out`. New runs get new session IDs. Placement should reproduce; timings
depend on the machine. The original runs used earlier copies of these scripts
that kept their scratch files outside the repo. Run against those saved
files, these scripts produce the same `replay-sessions.json`,
`real-replay-sessions.json`, `overhead-control.json`, and the same counts and
means as `replay-overhead.json`.

## Tests

```bash
python3 -m unittest discover -s green-scheduler/tests -v   # from repo root
cd green-scheduler/green-plugin && go test ./...
```
