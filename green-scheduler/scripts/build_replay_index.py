#!/usr/bin/env python3
"""Build analysis/replay-sessions.json (D) or analysis/real-replay-sessions.json (E)
from run_replay.sh TSVs. analyze_results.py reads these indexes for sections D and E.

Usage:
  python3 scripts/build_replay_index.py d .work/replay-t0000.tsv .work/replay-t0100.tsv .work/replay-t0200.tsv
  python3 scripts/build_replay_index.py e .work/replay-e{00,04,08,12,16,20}.tsv
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

GS = Path(__file__).resolve().parents[1]
RUNNER = ('--workers-per-region 2 --cpu 1 --input-region italy --runs 1 --jobs 6 '
          '--limit 300000 --repeats 30 --timeout {timeout} '
          '--carbon-snapshot green-plugin/.runtime/carbon-inputs.json')


def conditions(tsvs):
    conds = []
    for tsv in tsvs:
        rows = list(csv.reader(open(tsv), delimiter='\t'))
        cond = dict(replay_at=rows[0][1], warmup=None, batches=[])
        for _, _, rnd, policy, session in rows:
            if rnd == 'warmup':
                cond['warmup'] = dict(policy=policy, session=session, note='discarded from statistics')
                snap = json.loads((GS / 'results' / session / 'carbon-inputs.json').read_text())['regions']
                cond['expected_carbon_region'] = min(snap, key=lambda r: snap[r]['watts'] * snap[r]['carbon'])
                cond['expected_energy_region'] = min(snap, key=lambda r: snap[r]['watts'])
            else:
                cond['batches'].append(dict(round=int(rnd), policy=policy, session=session))
        conds.append(cond)
    return conds


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('mode', choices=('d', 'e'))
    p.add_argument('tsvs', nargs='+')
    p.add_argument('--out', type=Path, help='output path (default: the analysis index for the mode)')
    args = p.parse_args()
    mode, tsvs = args.mode, args.tsvs
    if mode == 'd':
        trace = GS / 'carbon/demo-trace.csv'
        index = dict(
            experiment='D. Carbon trace replay',
            trace='green-scheduler/carbon/demo-trace.csv',
            trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),
            cluster='kind-green-six, 2 eligible workers per region',
            runner_args=RUNNER.format(timeout=120),
            policy_order={'1': ['default-scheduler', 'energy-scheduler', 'green-scheduler'],
                          '2': ['energy-scheduler', 'green-scheduler', 'default-scheduler'],
                          '3': ['green-scheduler', 'default-scheduler', 'energy-scheduler']},
            note='Carbon values are synthetic (source synthetic-demo). Session folders are under green-scheduler/results/.',
            conditions=conditions(tsvs))
        out = GS / 'analysis/replay-sessions.json'
    elif mode == 'e':
        trace = GS / 'carbon/electricitymaps-2024-10-16.csv'
        index = dict(
            experiment='E. Real carbon trace replay', day='2024-10-16',
            trace='green-scheduler/carbon/electricitymaps-2024-10-16.csv',
            trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),
            carbon_source='Electricity Maps 2024 hourly, life-cycle gCO2eq/kWh, zones CY/GR/IT (recorded data)',
            power_profile='documented (SPECpower_ssj2008-derived model inputs, not measurements)',
            cluster='kind-green-six, 2 eligible workers per region',
            runner_args=RUNNER.format(timeout=180),
            scheduler_command='bash scripts/start.sh kind-green-six --trace ../carbon/electricitymaps-2024-10-16.csv '
                              '--at <T> --power-profile documented',
            policy_order='2 rounds per timestamp; 00/08/16: (D,E,C),(E,C,D); 04/12/20: (C,D,E),(D,E,C)',
            conditions=conditions(tsvs))
        out = GS / 'analysis/real-replay-sessions.json'
    out = args.out or out
    out.write_text(json.dumps(index, indent=2) + '\n')
    print('wrote', out)


if __name__ == '__main__':
    main()
