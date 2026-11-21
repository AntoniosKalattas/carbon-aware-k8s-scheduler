# E. Real carbon trace replay results (November 21, 2026)

This experiment repeats experiment D's design with **recorded** carbon intensity
data instead of the invented `synthetic-demo` trace. It also replaces the
invented 40/60/80 W powers with **documented** per-job power derived from
published SPECpower results.

What each kind of value is:

| Kind | Values |
|---|---|
| **Measured** on this cluster | Pod placement, Job completion, restarts, observed data-access wait, CPU workload time, batch time. |
| **Recorded data** (not measured by us) | Hourly life-cycle carbon intensity from Electricity Maps for 2024-10-16. |
| **Documented model inputs** (not measurements of the kind workers) | Per-job power derived from SPECpower_ssj2008 results, and the region → server-class mapping, which is our assumption. |
| **Modeled** | Per-job energy and emissions = documented watts × 10.5 s predicted runtime × recorded carbon intensity. These are not measured savings. |

## Data source

- **Source.** Electricity Maps Data Portal, hourly 2024 exports for zones `CY`
  (Cyprus), `GR` (Greece), and `IT` (Italy, national series). The export snapshot
  files dated 2026-02-10 are in `carbon/real/`.
- **Column.** `Carbon intensity gCO₂eq/kWh (Life cycle)` (LCA).
- **Citation and license.** As noted in `carbon/README.md`, secondary sources
  describe the data as Open Database License (ODbL). The portal's own citation
  text could not be fetched automatically (HTTP 403), so confirm the wording on
  the portal before submission.
- **Coverage.** 8,784 hourly rows per zone, none blank. Estimated rows: CY 35,
  GR 16, IT 26. The chosen day contains none.
- **Trace.** `carbon/make_trace.py` wrote `carbon/electricitymaps-2024-10-16.csv`
  (72 rows, SHA-256 `6986d35ead8d7ac0495d3edd2c540c53a11c831b5ee62a1e9b66e62de0c02792`).

### Chosen day: 2024-10-16

The script considered only days where all 24 hours were present for all three
zones, none was estimated, and the lowest-carbon region changed at least twice.
252 days qualified. 2024-10-16 ranked first because the carbon policy's expected
choice covers all three regions across the six replay times, changes three
times, and is never a near-tie (smallest margin 7.3%). On that day the lowest
raw LCA intensity alternates between Italy and Greece (3 changes). Cyprus is
never the lowest; it ranges 582–1,085 g/kWh that day.

## Power assumptions (documented model inputs)

We cannot measure per-region power on one laptop. Per-job power for a 1-CPU job
is the SPECpower_ssj2008 **average active power at 100% target load divided by
hardware threads**, because a Kubernetes `cpu: 1` request is one hyperthread.
This attributes a full-load per-thread share and ignores idle and partial-load
behavior. That is a simplification.

| Server class (SPECpower result) | 100% load power | Threads | Per-job W | Energy per 10.5 s job | Region (assumed) |
|---|---:|---:|---:|---:|---|
| Newer: Dell PowerEdge R7525, 2x AMD EPYC 7702 (tested Mar 2020) — [power_ssj2008-20200324-01021](https://www.spec.org/power_ssj2008/results/res2020q2/power_ssj2008-20200324-01021.html) | 393 W | 256 | 1.5352 | 0.0045 Wh | Cyprus |
| Mid: Dell PowerEdge R730, 2x Intel Xeon E5-2699 v3 (tested Jan 2015) — [power_ssj2008-20150203-00686](https://www.spec.org/power_ssj2008/results/res2015q1/power_ssj2008-20150203-00686.html) | 272 W | 72 | 3.7778 | 0.0110 Wh | Italy |
| Older: Dell PowerEdge R710, 2x Intel Xeon X5670 (tested May 2010) — [power_ssj2008-20100504-00259](https://www.spec.org/power_ssj2008/results/res2010q2/power_ssj2008-20100504-00259.html) | 236 W | 24 | 9.8333 | 0.0287 Wh | Greece |

The documented active-idle powers were 72.3 W, 46.9 W, and 64.6 W respectively.
They are not used in the per-job value.

**Mapping assumption.** We evaluated all six region → server mappings on the
full 2024 data. If the newest server is in Greece or Italy, that region is both
energy-optimal and (almost always) carbon-optimal, so the two policies would
coincide. Only with the newest server in Cyprus, the highest-carbon grid, do the
energy-optimal and carbon-optimal regions differ for a meaningful share of hours.
The real data supports that contrast, so Cyprus = newest. Of the two remaining
mappings, Greece = oldest and Italy = mid gave more within-day variation in the
carbon policy's choice: across 2024, carbon-optimal was Italy 85%, Cyprus 14%,
and Greece 0.5% of hours. The mapping is an experimental assumption, not a claim
about real datacenters in these countries.

Configuration: `configure.py --power-profile documented`. The default stays
`synthetic`, so experiments A–D remain reproducible. Each session's
`carbon-inputs.json` records `power_profile: documented` and the SPEC source URLs.

## Setup

The setup is the same cluster and controls as experiment D:

- **Cluster:** `kind-green-six`, 6 eligible workers (2 per region), Kubernetes v1.37.0.
- **Host:** i7-9750H laptop, Docker VM with 12 CPUs / 7.65 GiB, plus an idle second kind cluster.
- **Image:** `python:3.12.8-slim`, digest `sha256:2199a628…92a2f0`, preloaded on all workers.

For each of 00:00, 04:00, 08:00, 12:00, 16:00, and 20:00 UTC:

1. Restart the scheduler with
   `start.sh kind-green-six --trace ../carbon/electricitymaps-2024-10-16.csv --at <T> --power-profile documented`.
2. Run one discarded warm-up batch.
3. Run 2 rounds × 3 policies with rotated order.
4. Use the batch settings `--cpu 1 --input-region italy --jobs 6 --limit 300000 --repeats 30 --timeout 180 --carbon-snapshot …`.
5. Before every batch, check that `replay_at`, the trace file, the power profile, and the scheduler process ID were unchanged.

Totals: **36 measured batches, 216 Jobs** (12 batches and 72 Jobs per policy),
plus 6 warm-ups (36 Jobs). The session index is `analysis/real-replay-sessions.json`.
Driver: `scripts/run_replay.sh e`; checks: `scripts/verify_replay.py`; see the
reproduction section in `green-scheduler/README.md`.

## Results

All 42 batches succeeded: 252/252 Jobs `Succeeded`, 0 restarts, no timeouts,
checksum 779910 in every log, and one image digest.

| Replay time (UTC) | LCA C/G/I gCO2eq/kWh | Carbon policy placed (both rounds) | Expected (min watts × carbon) | Energy policy | Default |
|---|---|---|---|---|---|
| 00:00 | 1081 / 261 / 258 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |
| 04:00 | 1053 / 262 / 300 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |
| 08:00 | 589 / 86 / 300 | 12 Greece | Greece | 12 Cyprus | 4/4/4 |
| 12:00 | 648 / 113 / 295 | 12 Cyprus | Cyprus | 12 Cyprus | 4/4/4 |
| 16:00 | 1077 / 296 / 326 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |
| 20:00 | 986 / 285 / 279 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |

**Pass/fail: all six timestamps passed.** The carbon policy matched the modeled
optimum in all 12 of its batches. The energy policy stayed in Cyprus in all 12.
Default placed exactly one Job per worker in every batch.

Modeled gCO2e per Job (from `tables.md` section E):

| Replay time (UTC) | Default | Energy | Carbon | Mean added wait (s), D / E / C |
|---|---:|---:|---:|---|
| 00:00 | 0.00506 | 0.00484 | 0.00284 | 0.701 / 1.001 / 0.101 |
| 04:00 | 0.00518 | 0.00471 | 0.00331 | 0.701 / 1.001 / 0.101 |
| 08:00 | 0.00280 | 0.00264 | 0.00246 | 0.701 / 1.001 / 1.001 |
| 12:00 | 0.00313 | 0.00290 | 0.00290 | 0.701 / 1.001 / 1.021 |
| 16:00 | 0.00564 | 0.00482 | 0.00359 | 0.701 / 1.001 / 0.101 |
| 20:00 | 0.00522 | 0.00442 | 0.00307 | 0.701 / 1.001 / 0.101 |

Cumulative over all measured Jobs (72 per policy, modeled):

| Policy | Cumulative modeled gCO2e | gCO2e/Job | vs default |
|---|---:|---:|---:|
| Default | 0.3243 | 0.00450 | — |
| Energy-aware | 0.2920 | 0.00406 | −10.0% |
| Carbon-aware | 0.2181 | 0.00303 | −32.8% |

![Real trace replay](figures/real_replay.png)

## What it shows

1. **Placement follows recorded carbon data.** Restarting the scheduler at each
   replay time moved the carbon policy across all three regions over the day
   (Italy → Greece at 08:00 → Cyprus at 12:00 → Italy). Every batch matched the
   region with the lowest documented-watts × recorded-carbon cost.
2. **The policy minimizes modeled cost, not raw intensity.** The carbon policy
   chose the lowest-intensity grid at only 3 of 6 times (00:00, 08:00, 20:00).
   At 04:00 and 16:00 it chose Italy, although Greece's intensity was lower,
   because Greece is mapped to the oldest, highest-power server. At 12:00 it
   chose Cyprus, the highest-intensity grid, because Cyprus's documented
   per-job power is 6.4× lower than Greece's. These choices depend entirely on
   the power mapping assumption.
3. **The energy policy ignores carbon.** It stayed in Cyprus throughout. Under
   this mapping it still models 10% below default, because Cyprus's low per-job
   power partly offsets its high intensity. It coincides with the carbon policy
   only at 12:00.
4. **Modeled emissions.** The carbon policy's cumulative modeled emissions were
   32.8% below default and 25.3% below energy (0.2181 vs 0.2920 g). The absolute
   amounts are tiny (milligrams per Job) because the Jobs are 10.5 s of one
   CPU thread.
5. **Locality trade-off (measured wait).** With input in Italy, the carbon policy
   had the 0.10 s local wait at the four Italy timestamps and 1.00 s at 08:00
   and 12:00. Two Jobs at 12:00 overshot the 1.00 s modeled sleep (1.185 s and
   1.054 s observed), which raises that mean to 1.021 s. Default averaged
   0.70 s; energy always 1.00 s.

## Limitations

- **Shared hardware.** All "regions" are containers on one laptop, with an idle
  second kind cluster on the same Docker VM. The data-access wait is a modeled
  `sleep` (5 ms or 50 ms RTT × 20).
- **Modeled power.** Per-job power is derived from public SPECpower results
  (full-load power ÷ threads), not measured. The region → server mapping is an
  assumption chosen to separate the energy and carbon objectives. A different
  mapping changes which region wins (see "Mapping assumption").
- **Modeled emissions.** Emissions use the fixed 10.5 s predicted runtime. On
  this host the measured CPU workload took 36.8–42.8 s per Job (condition means)
  and batches took 41.8–49.2 s. Measured runtime does not enter the model, and
  real per-Job energy would differ.
- **Slower host than A–C.** Batch and CPU times are not comparable with
  experiments A–C, which measured about 10.4–12.2 s of CPU per Job.
- **Sample size.** Each policy has 12 measured batches (72 Jobs): 2 per timestamp,
  6 timestamps from one day. Placement was deterministic, but no statistical
  claim about timing differences is made.
- **One day, six snapshots.** The scheduler holds a fixed snapshot per launch.
  Real deployment would need live updates and the data latency of a real-time
  feed. Hourly LCA values are recorded estimates by Electricity Maps, not direct
  measurements.

## Sessions

Session folders are in `results/`.

| Replay time (UTC) | Warm-up (discarded) | Round | Default | Energy | Carbon |
|---|---|---:|---|---|---|
| 00:00 | `20261121T121026Z-058c6b` | 1 | `20261121T121135Z-5be719` | `20261121T121225Z-3d795f` | `20261121T121313Z-7b784a` |
|  |  | 2 | `20261121T121526Z-4dc8dc` | `20261121T121357Z-67a565` | `20261121T121441Z-bdcb49` |
| 04:00 | `20261121T121619Z-d6e8d2` | 1 | `20261121T121759Z-6d78bf` | `20261121T121846Z-f6b118` | `20261121T121708Z-84ec7a` |
|  |  | 2 | `20261121T121936Z-bdb762` | `20261121T122025Z-3a4ffc` | `20261121T122113Z-2d8420` |
| 08:00 | `20261121T122203Z-3ca1c3` | 1 | `20261121T122251Z-b01209` | `20261121T122336Z-b9cb49` | `20261121T122424Z-2391ad` |
|  |  | 2 | `20261121T122644Z-fbe474` | `20261121T122510Z-562ce5` | `20261121T122556Z-0fbd6c` |
| 12:00 | `20261121T122736Z-e10f30` | 1 | `20261121T122909Z-d9097c` | `20261121T122955Z-0a5ff6` | `20261121T122823Z-ebad1f` |
|  |  | 2 | `20261121T123041Z-117574` | `20261121T123126Z-e44ce2` | `20261121T123213Z-ee94fd` |
| 16:00 | `20261121T123303Z-f32128` | 1 | `20261121T123349Z-1bd860` | `20261121T123434Z-3e5213` | `20261121T123519Z-bcefb2` |
|  |  | 2 | `20261121T123733Z-dccfd0` | `20261121T123604Z-fef695` | `20261121T123649Z-ec3798` |
| 20:00 | `20261121T123819Z-60cc31` | 1 | `20261121T123951Z-c77f7f` | `20261121T124036Z-5fe0ac` | `20261121T123906Z-a88a44` |
|  |  | 2 | `20261121T124123Z-68145f` | `20261121T124208Z-c1eae0` | `20261121T124258Z-834a1b` |
