#!/usr/bin/env python3
"""Verify replay sessions listed in run_replay.sh TSVs (experiments D and E).

For every session: 6/6 Jobs Succeeded, 0 restarts, no timeout, checksum 779910 in
every Pod log, the expected image digest, and an archived snapshot whose
replay_at matches. Placement: green-scheduler must place all Jobs in the region
with the lowest watts x carbon in the session's own carbon-inputs.json, and
energy-scheduler in the region with the lowest watts.

Usage: python3 scripts/verify_replay.py <replay-tag.tsv> [...]
Exits 1 if any problem is found.
"""
import csv
import glob
import json
import sys
from collections import Counter
from pathlib import Path

RES = Path(__file__).resolve().parents[1] / 'results'
DIGEST = 'sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0'
CHECKSUM = 779910
JOBS = 6


def check(ts, policy, session):
    d = RES / session
    jobs = list(csv.DictReader(open(d / 'jobs.csv')))
    batch = list(csv.DictReader(open(d / 'batches.csv')))[0]
    snap = json.load(open(d / 'carbon-inputs.json'))
    reg = snap['regions']
    carbon_opt = min(reg, key=lambda r: reg[r]['watts'] * reg[r]['carbon'])
    energy_opt = min(reg, key=lambda r: reg[r]['watts'])
    place = Counter(j['region'] for j in jobs)
    checks = []
    for log in glob.glob(str(d / 'run-1' / 'cpu-*.log')):
        try:
            checks.append(json.load(open(log))['checksum'])
        except (ValueError, KeyError, OSError):
            checks.append(None)
    problems = []
    succ = sum(j['phase'] == 'Succeeded' for j in jobs)
    if succ != JOBS or len(jobs) != JOBS:
        problems.append(f'succeeded {succ}/{len(jobs)}')
    if sum(int(j['restarts']) for j in jobs):
        problems.append('restarts')
    if batch['timed_out'] != 'False':
        problems.append('timed out')
    if checks != [CHECKSUM] * JOBS:
        problems.append(f'checksums {checks}')
    if {j['image_id'].split('@')[-1] for j in jobs} != {DIGEST}:
        problems.append('image digest')
    if snap['replay_at'][:16] != ts.replace('Z', '')[:16]:
        problems.append(f"snapshot replay_at {snap['replay_at']}")
    if policy == 'green-scheduler' and set(place) != {carbon_opt}:
        problems.append(f'carbon placement != {carbon_opt}')
    if policy == 'energy-scheduler' and set(place) != {energy_opt}:
        problems.append(f'energy placement != {energy_opt}')
    return place, carbon_opt, float(batch['observed_batch_seconds']), problems


def main():
    ok = True
    for tsv in sys.argv[1:]:
        for tag, ts, rnd, policy, session in csv.reader(open(tsv), delimiter='\t'):
            place, opt, secs, problems = check(ts, policy, session)
            ok &= not problems
            print(f"{tag} {rnd:>6} {policy:18} {session} "
                  f"C/G/I={place['cyprus']}/{place['greece']}/{place['italy']} carbon-opt={opt} "
                  f"batch={secs:.1f}s {'OK' if not problems else 'PROBLEM: ' + '; '.join(problems)}")
    print('ALL OK' if ok else 'PROBLEMS FOUND')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
