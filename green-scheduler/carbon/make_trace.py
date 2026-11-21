#!/usr/bin/env python3
"""Convert Electricity Maps hourly CSVs (CY, GR, IT) into the replay trace schema.

Output columns: timestamp,region,carbon_gco2_per_kwh,source (UTC, regions
cyprus/greece/italy). By default the life-cycle (LCA) carbon intensity column is
used. Without --day, a day is chosen automatically:

  1. all 24 hours present for all three zones, none flagged "Data estimated";
  2. the region with the lowest carbon intensity changes at least twice in the day;
  3. among those, prefer days where the carbon policy's winner (lowest documented
     watts x carbon, see green-plugin/scripts/configure.py) at the six replay
     times 00/04/08/12/16/20 UTC covers the most regions, changes most often,
     and has the widest margin over the runner-up (fewest near-ties).

Usage:
  python3 carbon/make_trace.py                 # choose a day, write the trace
  python3 carbon/make_trace.py --day 2024-10-16
"""
import argparse
import csv
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ZONES = {'CY': 'cyprus', 'GR': 'greece', 'IT': 'italy'}
COLUMNS = {
    'lifecycle': 'Carbon intensity gCO₂eq/kWh (Life cycle)',
    'direct': 'Carbon intensity gCO₂eq/kWh (direct)',
}
REPLAY_HOURS = (0, 4, 8, 12, 16, 20)


def load_zone(path, column):
    """Return (zone_id, {utc datetime: (value, estimated)}) for one Electricity Maps CSV."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        missing = {'Datetime (UTC)', 'Zone id', column, 'Data estimated'} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f'{path}: missing columns {sorted(missing)}')
        zone, series = None, {}
        for line, row in enumerate(reader, start=2):
            zone = zone or row['Zone id']
            if row['Zone id'] != zone:
                raise ValueError(f'{path}:{line}: mixed zones {zone} and {row["Zone id"]}')
            when = datetime.fromisoformat(row['Datetime (UTC)']).replace(tzinfo=timezone.utc)
            if when in series:
                raise ValueError(f'{path}:{line}: duplicate hour {when}')
            value = row[column].strip()
            if value:
                series[when] = (float(value), row['Data estimated'].strip().lower() == 'true')
    if zone not in ZONES:
        raise ValueError(f'{path}: unsupported zone {zone!r}')
    return zone, series


def load_all(paths, column):
    data = {}
    for path in paths:
        zone, series = load_zone(path, column)
        if zone in data:
            raise ValueError(f'duplicate zone {zone}')
        data[zone] = series
    if set(data) != set(ZONES):
        raise ValueError(f'need CY, GR and IT; got {sorted(data)}')
    return data


def day_hours(day):
    start = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
    return [start.replace(hour=h) for h in range(24)]


def complete(data, day):
    return all(h in data[z] and not data[z][h][1] for z in data for h in day_hours(day))


def lowest_changes(data, day):
    seq = [min(data, key=lambda z: data[z][h][0]) for h in day_hours(day)]
    return sum(a != b for a, b in zip(seq, seq[1:]))


def policy_winners(data, day, watts):
    """Carbon-policy winner and margin to runner-up at each replay hour."""
    out = []
    for hour in REPLAY_HOURS:
        h = day_hours(day)[hour]
        costs = sorted((watts[ZONES[z]] * data[z][h][0], z) for z in data)
        out.append((costs[0][1], costs[1][0] / costs[0][0] - 1))
    return out


def documented_watts():
    spec = importlib.util.spec_from_file_location(
        'configure', HERE.parent / 'green-plugin/scripts/configure.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.POWER_PROFILES['documented']


def choose_day(data, watts):
    days = sorted({h.date().isoformat() for h in data['CY']})
    ranked = []
    for day in days:
        if not complete(data, day) or lowest_changes(data, day) < 2:
            continue
        winners = policy_winners(data, day, watts)
        seq = [w for w, _ in winners]
        ranked.append((len(set(seq)), sum(a != b for a, b in zip(seq, seq[1:])),
                       min(m for _, m in winners), day))
    if not ranked:
        raise ValueError('no complete day where the lowest-carbon region changes twice')
    ranked.sort(key=lambda r: (-r[0], -r[1], -r[2], r[3]))
    return ranked[0][3], len(ranked)


def trace_rows(data, day, column_key):
    rows = []
    for h in day_hours(day):
        for zone, region in ZONES.items():
            rows.append(dict(timestamp=h.strftime('%Y-%m-%dT%H:%M:%SZ'), region=region,
                             carbon_gco2_per_kwh=f'{data[zone][h][0]:g}',
                             source=f'Electricity Maps 2024 hourly zone {zone} '
                                    f'carbon intensity gCO2eq/kWh ({column_key})'))
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--input-dir', type=Path, default=HERE / 'real')
    p.add_argument('--column', choices=sorted(COLUMNS), default='lifecycle')
    p.add_argument('--day', help='UTC day YYYY-MM-DD; chosen automatically if omitted')
    p.add_argument('--out-dir', type=Path, default=HERE)
    args = p.parse_args(argv)
    paths = sorted(args.input_dir.glob('*-2024-hourly.csv'))
    data = load_all(paths, COLUMNS[args.column])
    watts = documented_watts()
    if args.day:
        day = args.day
        if not complete(data, day):
            p.error(f'{day} is not complete (or has estimated hours) for all zones')
        print(f'Using requested day {day}')
    else:
        day, n = choose_day(data, watts)
        print(f'Chose {day} out of {n} complete days where the lowest-carbon region changes >= 2 times')
    print(f'  lowest-carbon region changes {lowest_changes(data, day)} times over 24 h')
    for hour, (winner, margin) in zip(REPLAY_HOURS, policy_winners(data, day, watts)):
        h = day_hours(day)[hour]
        vals = ' '.join(f'{ZONES[z]}={data[z][h][0]:g}' for z in ZONES)
        print(f'  {hour:02d}:00 {vals}  documented-power winner {ZONES[winner]} (margin {margin:.1%})')
    out = args.out_dir / f'electricitymaps-2024-{day[5:]}.csv'
    with out.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['timestamp', 'region', 'carbon_gco2_per_kwh', 'source'],
                                lineterminator='\n')
        writer.writeheader()
        writer.writerows(trace_rows(data, day, args.column))
    print(f'Wrote {out}')
    return out


if __name__ == '__main__':
    main()
