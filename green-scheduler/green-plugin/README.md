# GreenScore scheduler plugin

Score plugin for the Kubernetes 1.37.0 scheduling framework. It adds two
profiles: `energy-scheduler` minimizes modeled job energy, `green-scheduler`
minimizes modeled energy x carbon intensity. `default-scheduler` is untouched.

## Model

Default (synthetic) inputs, made up for the experiments:

| Region label | Job power (W) | Carbon (gCO2e/kWh) |
|---|---:|---:|
| cyprus | 40 | 700 |
| greece | 60 | 350 |
| italy | 80 | 100 |

Runtime is fixed at 10.5 s (the calibrated workload, limit 300000, repeats 30)
on every node. It is not a general runtime predictor.

```
energy (kWh) = watts * seconds / 3,600,000
emissions (gCO2e) = energy * carbon
```

Costs map linearly to scores 0-100, lowest cost gets 100. If all costs are
equal they all get 100. A node with no known region gets 0, so it's still
usable but can tie with the worst region. Inputs are validated at startup and
nothing is fetched during scoring. Default filters stay on; the other score
plugins are disabled.

With these numbers energy prefers Cyprus and carbon prefers Italy. Resource
limits can push pods elsewhere. At small loads the whole batch often lands on
one worker. That's expected from this objective; it isn't meant as a
production policy.

## Build

```bash
go mod tidy
go test ./...
mkdir -p bin
go build -buildvcs=false -o bin/green-scheduler ./cmd/green-scheduler
```

Needs Go 1.26+. The first build pulls the Kubernetes deps and takes a while.
The 33 staging module replaces in go.mod are pinned to v0.37.0 to match
Kubernetes v1.37.0.

## Run

```bash
bash scripts/start.sh            # kind-green (default)
bash scripts/start.sh kind-green-six
```

The context has to already be selected in kubectl. The script copies its
kubeconfig into `.runtime/` (git-ignored, don't share it) and runs the
scheduler on the host against the kind API server, so no image is needed.
Leader election is off, so run only one. Ctrl-C stops it; the default scheduler
keeps running.

Then, in another terminal from `green-scheduler/`:

```bash
python3 scripts/run_baseline.py --context kind-green --scheduler energy-scheduler --runs 1 --jobs 6 --limit 300000 --repeats 30
python3 scripts/run_baseline.py --context kind-green --scheduler green-scheduler --runs 1 --jobs 6 --limit 300000 --repeats 30
```

Check `jobs.csv` in the printed results folder: energy should prefer
`green-worker`, carbon `green-worker3`, if there's room. The scheduler logs at
`--v=4` include every per-node score.

## Carbon replay

`start.sh` passes extra args through to `configure.py`:

```bash
bash scripts/start.sh kind-green-six \
  --trace ../carbon/demo-trace.csv --at 2026-11-11T01:00:00Z
```

This picks a CSV snapshot for that launch, so restart between timestamps.
Archive the generated inputs with
`run_baseline.py --carbon-snapshot green-plugin/.runtime/carbon-inputs.json`.
Details in [carbon/README.md](../carbon/README.md).

## Power profiles

`--power-profile` picks per-job watts:

- `synthetic` (default): the 40/60/80 W above, used in experiments A-D.
- `documented`: SPECpower_ssj2008 full-load power divided by hardware threads.
  Cyprus 1.5352 W (Dell R7525, 2x EPYC 7702), Greece 9.8333 W (Dell R710,
  2x Xeon X5670), Italy 3.7778 W (Dell R730, 2x Xeon E5-2699 v3). Which server
  goes with which region is our assumption.

```bash
bash scripts/start.sh kind-green-six \
  --trace ../carbon/electricitymaps-2024-10-16.csv --at 2024-10-16T12:00:00Z \
  --power-profile documented
```

The profile and SPEC URLs end up in `carbon-inputs.json`.

## baseline-scheduler

`scheduler.json` also defines `baseline-scheduler`: same binary and process,
default plugins, no GreenScore. It's only there for the overhead comparison and
isn't called `default-scheduler` so it doesn't fight the in-cluster one. See
[overhead-control.md](../analysis/overhead-control.md).

## Status

Placement, resource-limit fallback and both worker layouts were checked with
the fixed inputs. Experiments D (synthetic trace) and E (Electricity Maps data,
documented power) ran on the six-worker cluster on Nov 21, 2026, and the carbon
policy matched the expected region in every batch. See
[replay-results.md](../analysis/replay-results.md) and
[real-replay-results.md](../analysis/real-replay-results.md).

Not done: measured per-node power, live carbon data, comparing predicted and
observed energy.

Kubernetes sources the plugin is written against:
- https://github.com/kubernetes/kubernetes/blob/v1.37.0/staging/src/k8s.io/kube-scheduler/framework/interface.go
- https://github.com/kubernetes/kubernetes/blob/v1.37.0/pkg/scheduler/framework/runtime/registry.go
- https://github.com/kubernetes/kubernetes/blob/v1.37.0/go.mod
