# Carbon trace replay

Before the scheduler starts, `configure.py` picks a fixed carbon snapshot from a
CSV at a timestamp you give it, so a batch doesn't depend on the wall clock. To
test another timestamp, restart the scheduler with the new `--at` and rerun the
same workload.

## Trace format

UTF-8 CSV with these columns (extra columns are ignored):

```csv
timestamp,region,carbon_gco2_per_kwh,source
2026-11-11T00:00:00Z,cyprus,700,synthetic-demo
2026-11-11T00:00:00Z,greece,350,synthetic-demo
2026-11-11T00:00:00Z,italy,100,synthetic-demo
```

- `timestamp`: ISO 8601 with `Z` or a UTC offset
- `region`: `cyprus`, `greece` or `italy`
- `carbon_gco2_per_kwh`: finite, >= 0
- `source`: where the number came from

Rows can be in any order. Duplicate region/timestamp pairs, bad values, missing
columns, empty files and unknown regions make the config step fail.

`demo-trace.csv` is made up (`synthetic-demo`). It has three timestamps chosen
so the carbon-preferred region changes while power stays at 40/60/80 W:

| Nov 11, 2026 UTC | Cyprus | Greece | Italy | Carbon policy picks |
|---|---:|---:|---:|---|
| 00:00 | 700 | 350 | 100 | Italy |
| 01:00 | 50 | 400 | 600 | Cyprus |
| 02:00 | 600 | 50 | 800 | Greece |

Energy-only always picks Cyprus. Resource limits can still change placement.

## Recorded data (experiment E)

Raw Electricity Maps exports go in `real/`, which is git-ignored; download them
from the Electricity Maps portal if you want to regenerate. We used the 2024
hourly files for `CY`, `GR` and `IT` (national series), exported 2026-02-10.
Each has 8,784 rows, none blank. Rows flagged `Data estimated`: CY 35, GR 16,
IT 26.

`make_trace.py` converts them to the format above using the life-cycle column
(`Carbon intensity gCO₂eq/kWh (Life cycle)`; `--column direct` for direct
emissions). Timestamps come from `Datetime (UTC)`.

```bash
python3 carbon/make_trace.py                  # picks a day
python3 carbon/make_trace.py --day 2024-10-16
```

Without `--day` it only considers days with all 24 hours for all three zones,
no estimated hours, and at least two changes in the lowest-carbon region. It
then ranks them by how much the carbon policy's pick (documented power) moves
around at 00/04/08/12/16/20 UTC, preferring big margins. It picked 2024-10-16
out of 252 days. That day the lowest-intensity region flips between Italy and
Greece 3 times (Cyprus is never lowest), and the expected carbon picks are
Italy, Italy, Greece, Cyprus, Italy, Italy, closest margin 7.3% at 08:00.
The result is `electricitymaps-2024-10-16.csv`.

### Attribution

Carbon intensity data: Electricity Maps Data Portal, hourly historical data for
CY, GR and IT, 2024, life-cycle intensity.
https://www.electricitymaps.com/data-portal (methodology:
https://www.electricitymaps.com/data/methodology).

License is ODbL according to
https://www.earth.org.uk/db.bibliography/single/EMdata.bib and
https://developers.thegreenwebfoundation.org/co2js/data/electricity-maps/.
TODO: copy the exact citation/license text from the portal before
redistributing the data or the derived trace.

```bibtex
@dataset{EMdata,
  author    = {{Electricity Maps}},
  title     = {Electricity Maps Data Portal: Granular historical electricity data},
  url       = {https://www.electricitymaps.com/data-portal/},
  copyright = {Open Database License (ODbL)}
}
```

## Selection and fallback

For each region we take the latest reading at or before `--at`. It's used if
it's at most `--max-age-minutes` old (default 60, inclusive).

If a region has no past reading or it's too old, it falls back to the fixed
values (Cyprus 700, Greece 350, Italy 100) and the provenance says
`fallback_missing` or `fallback_stale`, with the old reading's age and source
when there is one. A broken trace file stops startup.

Runtime is always 10.5 s. Power is 40/60/80 W unless `--power-profile
documented` is passed. The snapshot is baked into the scheduler config for
that launch.

## Running a replay

From `green-scheduler/`, make all six workers eligible:

```bash
kubectl config use-context kind-green-six
kubectl --context kind-green-six label nodes -l region benchmark=true --overwrite
```

Stop any running custom scheduler, then from `green-plugin/`:

```bash
bash scripts/start.sh kind-green-six \
  --trace ../carbon/demo-trace.csv --at 2026-11-11T01:00:00Z
```

It prints the carbon values it picked. In another terminal from
`green-scheduler/`:

```bash
python3 scripts/run_baseline.py --context kind-green-six \
  --scheduler green-scheduler --workers-per-region 2 --cpu 3 \
  --input-region italy --runs 1 --jobs 6 --limit 300000 --repeats 30 \
  --carbon-snapshot green-plugin/.runtime/carbon-inputs.json
```

At 01:00 you'd expect three Jobs on each Cyprus worker if there's CPU free.
Restart with 00:00 and 02:00 for Italy and Greece.

Our Nov 21 runs used `--cpu 1` instead so capacity wasn't a factor. All 9
carbon batches landed in the expected region, energy always went to Cyprus, and
default put two per region. The `--cpu 3` variant hasn't been run with a trace.
See [replay-results.md](../analysis/replay-results.md).

When comparing policies, run all three at the same timestamp, rotate the order,
and pass the same snapshot to all of them so even default's modeled emissions
use the same numbers.

## Provenance

`configure.py` writes two files to `.runtime/`:

- `scheduler.json`: scheduler profiles and kubeconfig path
- `carbon-inputs.json`: replay time, trace SHA-256, power, effective carbon
  values, sources, sample times, ages, fallback status, predicted runtime

`--carbon-snapshot` copies only `carbon-inputs.json` into the results folder.
It's on you to pass the one that matches the running scheduler. That file is
fine to share; the rest of `.runtime/` (kubeconfig) isn't.

If you add another recorded trace, note the provider and units, map its zones
to regions explicitly, and keep the source data or a stable link to it.

## Tests

```bash
python3 -m unittest discover -s green-scheduler/tests -v
```

These cover snapshot selection, unsorted and future readings, timezone offsets,
stale/missing fallback, bad input, and archiving the snapshot.
