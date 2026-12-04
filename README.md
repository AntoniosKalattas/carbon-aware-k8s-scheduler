# Carbon aware Kubernetes scheduler

CS452 / EPL452 Datacenter Computing project by Antonios Kalattas and Alexandros
Georgiou.

We wrote a Kubernetes scheduler plugin (`GreenScore`, Go, Kubernetes v1.37.0)
that places CPU batch jobs by modeled energy or by modeled energy times carbon
intensity, and compared it against the default scheduler on a kind cluster.
The cluster has three fake regions (Cyprus, Greece, Italy) that are really
containers on one laptop.

Schedulers:

- `default-scheduler`: stock Kubernetes.
- `energy-scheduler`: lowest modeled job energy.
- `green-scheduler`: lowest modeled energy x carbon intensity.

The custom profiles keep the default filters and use GreenScore as their only
score plugin.

## Where things are

- [green-scheduler/README.md](green-scheduler/README.md): cluster setup, running
  the benchmark, and results
- [green-plugin/README.md](green-scheduler/green-plugin/README.md): building and
  starting the scheduler
- [carbon/README.md](green-scheduler/carbon/README.md): carbon trace replay
- [analysis/](green-scheduler/analysis/): tables, figures and write-ups.
  Regenerate with `python3 green-scheduler/scripts/analyze_results.py`
- [results/](green-scheduler/results/): raw session data

Tests:

```bash
python3 -m unittest discover -s green-scheduler/tests -v
cd green-scheduler/green-plugin && go test ./...
```

## Results

The workload counts primes up to 300,000, 30 times (checksum `779910`). It is
single-threaded and requests 128 MiB and 1 or 3 CPUs.

- Latency (Nov 10, 108 Jobs): energy always picked Cyprus and carbon always
  picked Italy, so whichever one matched the input region got the 0.10 s
  modeled wait and the other got 1.00 s. Default spread jobs evenly (0.70 s).
  Batch times overlapped.
- Worker capacity (Nov 11, 48 Jobs, 3-CPU requests): adding a second Italian
  worker kept all six jobs local. Mean batch time dropped 0.515 s (3.4%), but
  the ranges overlap.
- Synthetic carbon replay, experiment D (Nov 21, 162 Jobs): the carbon policy
  moved Italy -> Cyprus -> Greece as the trace changed. Energy stayed in Cyprus.
  See [replay-results.md](green-scheduler/analysis/replay-results.md).
- Recorded carbon replay, experiment E (Nov 21, 216 Jobs): Electricity Maps
  2024-10-16 data plus a SPECpower-based power profile. The carbon policy
  matched the lowest modeled cost every time. Modeled emissions were 32.8% below
  default (energy-only: 10.0% below). See
  [real-replay-results.md](green-scheduler/analysis/real-replay-results.md).
- Overhead (Nov 21, 450 Jobs): GreenScore costs about 140 ns per node. No
  end-to-end latency difference against the same binary without GreenScore.
  See [overhead-control.md](green-scheduler/analysis/overhead-control.md).

Placement and timings are measured. Energy and emissions are modeled from
assumed power and a fixed 10.5 s runtime, so treat them as illustrations of the
objective, not real savings. The Nov 21 runs were on a slower host than the
earlier ones, so their batch times aren't comparable.

Not done: measured per-node power, live carbon data, a real multi-node cluster.

Kubernetes credentials go in `green-scheduler/green-plugin/.runtime/`, which is
git-ignored.
