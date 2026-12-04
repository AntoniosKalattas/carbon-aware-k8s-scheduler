# E. Real carbon trace replay (Nov 21, 2026)

Same design as experiment D, but with recorded Electricity Maps carbon data
instead of the made-up trace, and per-job power derived from published
SPECpower results instead of the invented 40/60/80 W.

What kind of number is what:

| Kind | Values |
|---|---|
| Measured on our cluster | placement, Job completion, restarts, observed data wait, CPU workload time, batch time |
| Recorded data (not ours) | hourly life-cycle carbon intensity from Electricity Maps, 2024-10-16 |
| Documented model inputs | per-job power from SPECpower_ssj2008 results, plus the region -> server mapping, which we picked |
| Modeled | per-job energy and emissions = watts x 10.5 s x carbon. Not measured savings. |

## Data

- Electricity Maps Data Portal, hourly 2024 exports for `CY`, `GR` and `IT`
  (national series), exported 2026-02-10, kept in `carbon/real/` (git-ignored).
- Column: `Carbon intensity gCO₂eq/kWh (Life cycle)`.
- License: ODbL according to secondary sources. TODO: confirm the citation
  text on the portal (see `carbon/README.md`).
- 8,784 rows per zone, none blank. Estimated rows: CY 35, GR 16, IT 26; none on
  the chosen day.
- `carbon/make_trace.py` wrote `carbon/electricitymaps-2024-10-16.csv` (72 rows,
  SHA-256 `6986d35ead8d7ac0495d3edd2c540c53a11c831b5ee62a1e9b66e62de0c02792`).

Why 2024-10-16: out of the 252 days that were complete, had no estimated hours
and had at least two changes in the lowest-carbon region, it ranked first. The
carbon policy's expected pick hits all three regions over the six replay times,
changes three times, and never comes close to a tie (smallest margin 7.3%). By
raw intensity the lowest region flips between Italy and Greece 3 times; Cyprus
is never lowest (582-1,085 g/kWh that day).

## Power

We can't measure per-region power on one laptop. Per-job power for a 1-CPU job
is SPECpower_ssj2008 average active power at 100% load divided by hardware
threads, since `cpu: 1` in Kubernetes is one hyperthread. This ignores idle and
partial load.

| Server class (SPECpower result) | 100% load power | Threads | Per-job W | Energy per 10.5 s job | Region (assumed) |
|---|---:|---:|---:|---:|---|
| Newer: Dell PowerEdge R7525, 2x AMD EPYC 7702 (tested Mar 2020), [power_ssj2008-20200324-01021](https://www.spec.org/power_ssj2008/results/res2020q2/power_ssj2008-20200324-01021.html) | 393 W | 256 | 1.5352 | 0.0045 Wh | Cyprus |
| Mid: Dell PowerEdge R730, 2x Intel Xeon E5-2699 v3 (tested Jan 2015), [power_ssj2008-20150203-00686](https://www.spec.org/power_ssj2008/results/res2015q1/power_ssj2008-20150203-00686.html) | 272 W | 72 | 3.7778 | 0.0110 Wh | Italy |
| Older: Dell PowerEdge R710, 2x Intel Xeon X5670 (tested May 2010), [power_ssj2008-20100504-00259](https://www.spec.org/power_ssj2008/results/res2010q2/power_ssj2008-20100504-00259.html) | 236 W | 24 | 9.8333 | 0.0287 Wh | Greece |

Active-idle power was 72.3, 46.9 and 64.6 W respectively (not used).

Mapping: we tried all six region -> server mappings on the full 2024 data. If
the newest server is in Greece or Italy, that region is almost always both
energy- and carbon-optimal, so the two policies would do the same thing. Only
with the newest server in Cyprus (the dirtiest grid) do they disagree for a
meaningful share of hours, so Cyprus = newest. Of the two remaining options,
Greece = oldest / Italy = mid gave more variation within a day (over 2024 the
carbon-optimal region was Italy 85%, Cyprus 14%, Greece 0.5% of hours). This is
an experimental choice, not a claim about real datacenters.

Enabled with `configure.py --power-profile documented`. The default is still
`synthetic` so A-D reproduce. Each session's `carbon-inputs.json` records
`power_profile: documented` and the SPEC URLs.

## Setup

Same cluster and controls as D: `kind-green-six`, 6 eligible workers,
Kubernetes v1.37.0, i7-9750H laptop with a 12 CPU / 7.65 GiB Docker VM and an
idle second kind cluster, `python:3.12.8-slim` (`sha256:2199a628…92a2f0`)
preloaded.

For each of 00, 04, 08, 12, 16 and 20 UTC:

1. Restart the scheduler: `start.sh kind-green-six --trace
   ../carbon/electricitymaps-2024-10-16.csv --at <T> --power-profile documented`
2. One discarded warm-up batch.
3. 2 rounds x 3 policies, rotated.
4. Batch args: `--cpu 1 --input-region italy --jobs 6 --limit 300000
   --repeats 30 --timeout 180 --carbon-snapshot …`
5. Before every batch, check `replay_at`, trace file, power profile and
   scheduler PID.

36 measured batches, 216 Jobs (12 batches / 72 Jobs per policy), plus 6
warm-ups. Index: `analysis/real-replay-sessions.json`. Scripts:
`scripts/run_replay.sh e`, `scripts/verify_replay.py`.

## Results

All 42 batches succeeded: 252/252 Jobs, 0 restarts, no timeouts, checksum
779910 everywhere, one image digest.

| Replay time (UTC) | LCA C/G/I gCO2eq/kWh | Carbon policy placed (both rounds) | Expected (min watts × carbon) | Energy policy | Default |
|---|---|---|---|---|---|
| 00:00 | 1081 / 261 / 258 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |
| 04:00 | 1053 / 262 / 300 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |
| 08:00 | 589 / 86 / 300 | 12 Greece | Greece | 12 Cyprus | 4/4/4 |
| 12:00 | 648 / 113 / 295 | 12 Cyprus | Cyprus | 12 Cyprus | 4/4/4 |
| 16:00 | 1077 / 296 / 326 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |
| 20:00 | 986 / 285 / 279 | 12 Italy | Italy | 12 Cyprus | 4/4/4 |

All six timestamps pass: carbon matched the modeled optimum in all 12 of its
batches, energy stayed in Cyprus in all 12, default put one Job per worker.

Modeled gCO2e per Job (`tables.md` section E):

| Replay time (UTC) | Default | Energy | Carbon | Mean added wait (s), D / E / C |
|---|---:|---:|---:|---|
| 00:00 | 0.00506 | 0.00484 | 0.00284 | 0.701 / 1.001 / 0.101 |
| 04:00 | 0.00518 | 0.00471 | 0.00331 | 0.701 / 1.001 / 0.101 |
| 08:00 | 0.00280 | 0.00264 | 0.00246 | 0.701 / 1.001 / 1.001 |
| 12:00 | 0.00313 | 0.00290 | 0.00290 | 0.701 / 1.001 / 1.021 |
| 16:00 | 0.00564 | 0.00482 | 0.00359 | 0.701 / 1.001 / 0.101 |
| 20:00 | 0.00522 | 0.00442 | 0.00307 | 0.701 / 1.001 / 0.101 |

Totals over 72 Jobs per policy (modeled):

| Policy | Cumulative modeled gCO2e | gCO2e/Job | vs default |
|---|---:|---:|---:|
| Default | 0.3243 | 0.00450 | |
| Energy-aware | 0.2920 | 0.00406 | -10.0% |
| Carbon-aware | 0.2181 | 0.00303 | -32.8% |

![Real trace replay](figures/real_replay.png)

## Takeaways

1. Placement follows the recorded data: Italy, then Greece at 08:00, Cyprus at
   12:00, back to Italy. Every batch went to the lowest watts x carbon region.
2. It minimizes modeled cost, not raw intensity. Only 3 of 6 picks (00, 08, 20)
   were the cleanest grid. At 04 and 16 it chose Italy over the slightly
   cleaner Greece because Greece has the oldest server. At 12 it chose Cyprus,
   the dirtiest grid, because its per-job power is 6.4x lower than Greece's.
   All of this hinges on the power mapping.
3. Energy stays in Cyprus. Under this mapping that's still 10% below default
   because Cyprus's low power partly makes up for its dirty grid. It matches
   carbon only at 12:00.
4. Carbon's total was 32.8% below default and 25.3% below energy (0.2181 vs
   0.2920 g). The absolute numbers are milligrams per Job since each Job is
   10.5 s on one thread.
5. Locality (measured): with input in Italy, carbon got 0.10 s at the four Italy
   times and 1.00 s at 08 and 12. Two Jobs at 12:00 overshot the 1.00 s sleep
   (1.185 and 1.054 s), so that mean is 1.021 s. Default averaged 0.70 s,
   energy 1.00 s.

## Limitations

- Shared hardware: all "regions" are containers on one laptop next to an idle
  second kind cluster. The data wait is a `sleep` (20 x 5 or 50 ms).
- Power isn't measured. It's derived from SPECpower (full load / threads), and
  the region mapping was chosen to separate the two policies. Another mapping
  changes the winners.
- Emissions use the fixed 10.5 s runtime. Measured CPU time here was 36.8-42.8 s
  per Job (condition means), batches 41.8-49.2 s. Real per-Job energy would be
  different.
- Slower host than A-C (which saw about 10.4-12.2 s CPU per Job), so times
  aren't comparable.
- 12 batches (72 Jobs) per policy from 6 snapshots of one day. Placement was
  deterministic, but we make no timing claims.
- The scheduler holds one snapshot per launch. A real deployment would need
  live updates and would see feed latency. The hourly values are Electricity
  Maps estimates, not direct measurements.

## Sessions

Folders are in `results/`.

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
