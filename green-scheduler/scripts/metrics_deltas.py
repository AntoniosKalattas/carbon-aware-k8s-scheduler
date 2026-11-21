#!/usr/bin/env python3
"""Scheduler latency histogram deltas (sum, count, buckets) per profile from before/after scrapes.

Used for experiment D (replay-overhead.json) and the overhead control
(overhead-control.json). Each measured batch has <prefix>r<round>-<policy>-before.txt
and -after.txt written by scrape_metrics.py; warm-up batches are excluded.

Usage:
  python3 scripts/metrics_deltas.py --tsv <driver tsv> [--tsv ...] --metrics-dir <dir> [--metrics-dir ...] --out <json>

Each --tsv pairs with the --metrics-dir at the same position. TSV rows are
"round<TAB>policy<TAB>session" (overhead driver) or
"tag<TAB>timestamp<TAB>round<TAB>policy<TAB>session" (replay driver).
Percentiles are linearly interpolated inside the histogram bucket that contains
them (approximate). scheduling_attempt_duration includes the binding call.
"""
import argparse
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path

LINE = re.compile(r'^(\w+)\{([^}]*)\}\s+(\S+)$')
METRICS = {
    'attempt': ('scheduler_scheduling_attempt_duration_seconds', {'result': 'scheduled'}, 'profile'),
    'score_phase': ('scheduler_framework_extension_point_duration_seconds',
                    {'extension_point': 'Score', 'status': 'Success'}, 'profile'),
    'greenscore_plugin': ('scheduler_plugin_execution_duration_seconds',
                          {'plugin': 'GreenScore', 'extension_point': 'Score', 'status': 'Success'}, None),
}


def parse(path):
    out = defaultdict(float)  # (metric, group, kind, le) -> value
    for line in open(path):
        m = LINE.match(line.strip())
        if not m:
            continue
        name, labels, value = m.groups()
        lab = dict(re.findall(r'(\w+)="([^"]*)"', labels))
        for key, (base, filt, group_label) in METRICS.items():
            if not all(lab.get(k) == v for k, v in filt.items()):
                continue
            group = lab.get(group_label, '?') if group_label else 'all'
            if name == base + '_sum':
                out[(key, group, 'sum', None)] += float(value)
            elif name == base + '_count':
                out[(key, group, 'count', None)] += float(value)
            elif name == base + '_bucket':
                out[(key, group, 'bucket', float(lab['le']))] += float(value)
    return out


def percentile(buckets, q):
    """buckets: sorted [(le, cumulative count)]; returns seconds or None."""
    total = buckets[-1][1] if buckets else 0
    if total == 0:
        return None
    target = q * total
    prev_le, prev_c = 0.0, 0.0
    for le, c in buckets:
        if c >= target:
            if math.isinf(le):
                return prev_le
            frac = (target - prev_c) / (c - prev_c) if c > prev_c else 0
            return prev_le + frac * (le - prev_le)
        prev_le, prev_c = le, c
    return None


def rows(tsv):
    for r in csv.reader(open(tsv), delimiter='\t'):
        if len(r) == 3:
            yield dict(round=r[0], policy=r[1], session=r[2])
        else:
            yield dict(tag=r[0], replay_at=r[1], round=r[2], policy=r[3], session=r[4])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--tsv', action='append', required=True)
    p.add_argument('--metrics-dir', action='append', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    args = p.parse_args()
    if len(args.tsv) != len(args.metrics_dir):
        p.error('give one --metrics-dir per --tsv')
    totals = defaultdict(float)
    per_batch = []
    for tsv, mdir in zip(args.tsv, args.metrics_dir):
        for row in rows(tsv):
            if row['round'] == 'warmup':
                continue
            stem = f"r{row['round']}-{row['policy']}"
            before, after = parse(mdir / f'{stem}-before.txt'), parse(mdir / f'{stem}-after.txt')
            delta = {k: after.get(k, 0) - before.get(k, 0) for k in set(after) | set(before)}
            for k, v in delta.items():
                totals[k] += v
            out = dict(row)
            for key in METRICS:
                for group in {k[1] for k in delta if k[0] == key}:
                    c = delta.get((key, group, 'count', None), 0)
                    if c:
                        out[f'{key}|{group}'] = dict(count=c, sum_s=delta[(key, group, 'sum', None)])
            per_batch.append(out)
    summary = {}
    for key in METRICS:
        for group in sorted({k[1] for k in totals if k[0] == key}):
            c = totals.get((key, group, 'count', None), 0)
            if not c:
                continue
            s = totals[(key, group, 'sum', None)]
            buckets = sorted((k[3], v) for k, v in totals.items()
                             if k[0] == key and k[1] == group and k[2] == 'bucket')
            p50, p95 = percentile(buckets, 0.5), percentile(buckets, 0.95)
            summary[f'{key}|{group}'] = dict(
                count=c, mean_ms=s / c * 1000,
                p50_ms=None if p50 is None else p50 * 1000,
                p95_ms=None if p95 is None else p95 * 1000,
                buckets_le_seconds_cumulative=[[le if math.isfinite(le) else '+Inf', v] for le, v in buckets])
    args.out.write_text(json.dumps(dict(
        note='Deltas of scheduler histograms between scrapes taken immediately before and after each '
             'measured batch (warm-ups excluded). Percentiles are approximate (linear interpolation within '
             'histogram buckets). scheduling_attempt_duration includes the binding call.',
        summary=summary, per_batch=per_batch), indent=2) + '\n')
    for k, v in summary.items():
        p50 = 'n/a' if v['p50_ms'] is None else f"{v['p50_ms']:.3f}"
        p95 = 'n/a' if v['p95_ms'] is None else f"{v['p95_ms']:.3f}"
        print(f"{k:45s} n={v['count']:5.0f} mean={v['mean_ms']:.4f} ms p50~{p50} p95~{p95}")


if __name__ == '__main__':
    main()
