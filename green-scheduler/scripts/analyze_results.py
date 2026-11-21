#!/usr/bin/env python3
"""Aggregate every saved experiment session into tables, JSON and figures.

Reads green-scheduler/results/*/ (settings.json, jobs.csv, batches.csv) and
writes green-scheduler/analysis/ (summary.json, tables.md, figures/*.png).
Energy and emissions use the same synthetic model as the scheduler plugin.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, pstdev

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / 'results'
OUT = ROOT / 'analysis'
(OUT / 'figures').mkdir(parents=True, exist_ok=True)

WATTS = {'cyprus': 40, 'greece': 60, 'italy': 80}
CARBON = {'cyprus': 700, 'greece': 350, 'italy': 100}
SECONDS = 10.5
REGIONS = ('cyprus', 'greece', 'italy')
POLICIES = ('default-scheduler', 'energy-scheduler', 'green-scheduler')
LABEL = {'default-scheduler': 'Default', 'energy-scheduler': 'Energy-aware',
         'green-scheduler': 'Carbon-aware'}
COLOR = {'default-scheduler': '#7a8793', 'energy-scheduler': '#e0a030',
         'green-scheduler': '#2e8b57'}


def energy_wh(region):
    return WATTS[region] * SECONDS / 3600


def emissions_g(region):
    return energy_wh(region) / 1000 * CARBON[region]


def load(session):
    d = RES / session
    settings = json.loads((d / 'settings.json').read_text())
    jobs = list(csv.DictReader((d / 'jobs.csv').open()))
    batches = list(csv.DictReader((d / 'batches.csv').open()))
    return settings, jobs, batches


def sessions():
    for d in sorted(RES.iterdir()):
        if (d / 'jobs.csv').exists() and (d / 'settings.json').exists():
            yield d.name


def summarize(names):
    """Pool several sessions of one condition into a single summary dict."""
    place, batch_t, tput, restarts, ok, total = Counter(), [], [], 0, 0, 0
    wait, cpu, c2s = [], [], []
    for n in names:
        _, jobs, batches = load(n)
        for j in jobs:
            place[j['region']] += 1
            restarts += int(j['restarts'])
            total += 1
            ok += j['phase'] == 'Succeeded'
            if j.get('observed_wait_seconds'):
                wait.append(float(j['observed_wait_seconds']))
                cpu.append(float(j['cpu_workload_wall_seconds']))
            c2s.append(float(j['creation_to_scheduled_seconds'] or 0))
        for b in batches:
            batch_t.append(float(b['observed_batch_seconds']))
            tput.append(float(b['successful_jobs_per_second']))
    n_jobs = sum(place.values())
    e = sum(energy_wh(r) * c for r, c in place.items())
    g = sum(emissions_g(r) * c for r, c in place.items())
    out = dict(sessions=len(names), batches=len(batch_t), jobs=n_jobs, succeeded=ok,
               restarts=restarts, placement={r: place.get(r, 0) for r in REGIONS},
               batch_mean=mean(batch_t), batch_min=min(batch_t), batch_max=max(batch_t),
               batch_sd=pstdev(batch_t) if len(batch_t) > 1 else 0.0,
               throughput=mean(tput), energy_wh_per_job=e / n_jobs,
               emissions_g_per_job=g / n_jobs, creation_to_scheduled_max=max(c2s))
    if wait:
        out.update(wait_mean=mean(wait), cpu_mean=mean(cpu))
    return out


def snapshot_emissions_g(session, jobs):
    """Modeled gCO2e per job using the session's own archived carbon snapshot."""
    snap = json.loads((RES / session / 'carbon-inputs.json').read_text())
    secs = snap['predicted_seconds']
    regions = snap['regions']
    total = sum(regions[j['region']]['watts'] * secs / 3.6e6 * regions[j['region']]['carbon']
                for j in jobs)
    return total / len(jobs), {r: regions[r]['carbon'] for r in REGIONS}


def replay_summary(index):
    """Per replay timestamp and policy: pooled summary plus snapshot-based emissions."""
    out = {}
    for cond in index['conditions']:
        at = cond['replay_at']
        by_policy = defaultdict(list)
        for b in cond['batches']:
            by_policy[b['policy']].append(b['session'])
        cell = {}
        for p in POLICIES:
            names = by_policy[p]
            s = summarize(names)
            per_job, carbon = [], None
            for n in names:
                jobs = load(n)[1]
                g, c = snapshot_emissions_g(n, jobs)
                if carbon is not None and c != carbon:
                    raise SystemExit(f'{n}: carbon snapshot differs within replay condition {at}')
                carbon = c
                per_job += [g] * len(jobs)
            s['emissions_g_per_job'] = mean(per_job)
            s['carbon_inputs'] = carbon
            s['session_ids'] = names
            nodes = Counter(j['node'] for n in names for j in load(n)[1])
            s['nodes'] = dict(sorted(nodes.items()))
            cell[p] = s
        out[at] = dict(expected_carbon_region=cond['expected_carbon_region'],
                       warmup=cond.get('warmup'), policies=cell)
    return out


def main():
    all_s = {n: load(n)[0] for n in sessions()}
    summary = {'model': dict(watts=WATTS, carbon=CARBON, predicted_seconds=SECONDS)}

    # A. Baseline: five batches of six jobs per policy, input-free (Nov 6).
    base = {'default-scheduler': ['20261106T144448Z-6b4b2d'],
            'energy-scheduler': ['20261106T123616Z-da01f0'],
            'green-scheduler': ['20261106T123834Z-18d148']}
    base_first_default = ['20261106T121056Z-cfc0a9']
    summary['baseline'] = {p: summarize(v) for p, v in base.items()}
    summary['baseline_default_first_run'] = summarize(base_first_default)

    # B. Latency: three rounds x 3 policies x 2 input regions (Nov 10 14:15-14:20).
    lat_ids = [n for n, s in all_s.items()
               if '20261110T141507Z-91dc96' <= n <= '20261110T142005Z-55560e'
               and s.get('input_region') and not s.get('cpu')]
    groups = defaultdict(list)
    for n in lat_ids:
        groups[(all_s[n]['input_region'], all_s[n]['scheduler'])].append(n)
    summary['latency'] = {f'{r}|{p}': summarize(v) for (r, p), v in sorted(groups.items())}

    # C. Worker capacity: 1 vs 2 eligible workers per region (Nov 11 paired rounds).
    cap = defaultdict(list)
    for n in ['20261111T133101Z-633ffe', '20261111T133147Z-831424',
              '20261111T133203Z-e90cab', '20261111T133251Z-526518']:
        cap[1].append(n)
    for n in ['20261111T133117Z-d986ae', '20261111T133132Z-c3f4b4',
              '20261111T133219Z-26b001', '20261111T133235Z-7368e2']:
        cap[2].append(n)
    summary['capacity'] = {str(k): summarize(v) for k, v in cap.items()}
    nodes = Counter()
    for n in cap[2]:
        for j in load(n)[1]:
            nodes[j['node']] += 1
    summary['capacity_two_worker_nodes'] = dict(nodes)

    # D. Carbon trace replay: sessions listed in analysis/replay-sessions.json.
    # Emissions use each session's archived carbon-inputs.json, not the fixed CARBON.
    replay_index = OUT / 'replay-sessions.json'
    if replay_index.exists():
        summary['replay'] = replay_summary(json.loads(replay_index.read_text()))

    # E. Real carbon trace replay (Electricity Maps 2024, documented power profile).
    # Same per-session snapshot accounting as D; watts come from each snapshot too.
    real_index_path = OUT / 'real-replay-sessions.json'
    if real_index_path.exists():
        real_index = json.loads(real_index_path.read_text())
        real = replay_summary(real_index)
        totals = {}
        for p in POLICIES:
            jobs = sum(c['policies'][p]['jobs'] for c in real.values())
            grams = sum(c['policies'][p]['emissions_g_per_job'] * c['policies'][p]['jobs'] for c in real.values())
            totals[p] = dict(jobs=jobs, total_g=grams, g_per_job=grams / jobs)
        for p in POLICIES:
            base = totals['default-scheduler']['total_g']
            totals[p]['pct_vs_default'] = 100 * (totals[p]['total_g'] - base) / base
        summary['real_replay'] = dict(trace=real_index['trace'], day=real_index['day'],
                                      conditions=real, cumulative=totals)

    (OUT / 'summary.json').write_text(json.dumps(summary, indent=2))

    # ---- tables ----
    md = ['# Aggregated results (generated by scripts/analyze_results.py)\n']
    md.append('## A. Baseline, 5 batches x 6 jobs per policy\n')
    md.append('| Policy | Cyprus/Greece/Italy | Mean batch s | Throughput jobs/s | Energy Wh (30 jobs) | Emissions gCO2e (30 jobs) |')
    md.append('|---|---|---:|---:|---:|---:|')
    for p in POLICIES:
        s = summary['baseline'][p]
        pl = '/'.join(str(s['placement'][r]) for r in REGIONS)
        md.append(f"| {LABEL[p]} | {pl} | {s['batch_mean']:.2f} | {s['throughput']:.3f} | "
                  f"{s['energy_wh_per_job']*s['jobs']:.2f} | {s['emissions_g_per_job']*s['jobs']:.4f} |")
    md.append('\n## B. Latency (input data in one region)\n')
    md.append('| Input | Policy | Placement C/G/I | Mean wait s | Mean CPU s | Mean batch s | gCO2e/job |')
    md.append('|---|---|---|---:|---:|---:|---:|')
    for key, s in summary['latency'].items():
        r, p = key.split('|')
        pl = '/'.join(str(s['placement'][x]) for x in REGIONS)
        md.append(f"| {r} | {LABEL[p]} | {pl} | {s['wait_mean']:.3f} | {s['cpu_mean']:.2f} | "
                  f"{s['batch_mean']:.2f} | {s['emissions_g_per_job']:.4f} |")
    md.append('\n## C. Eligible workers per region (carbon policy, Italy input, 3-CPU jobs)\n')
    md.append('| Workers/region | Placement C/G/I | Mean wait s | Mean CPU s | Mean batch s | min-max batch s |')
    md.append('|---|---|---:|---:|---:|---|')
    for k, s in summary['capacity'].items():
        pl = '/'.join(str(s['placement'][x]) for x in REGIONS)
        md.append(f"| {k} | {pl} | {s['wait_mean']:.3f} | {s['cpu_mean']:.2f} | "
                  f"{s['batch_mean']:.2f} | {s['batch_min']:.2f}-{s['batch_max']:.2f} |")
    if 'replay' in summary:
        md.append('\n## D. Carbon trace replay (demo-trace.csv, Italy input, 1-CPU jobs, 2 workers/region)\n')
        md.append('Modeled emissions use the carbon values archived in each session\'s carbon-inputs.json '
                  '(synthetic trace), with the fixed 40/60/80 W and 10.5 s model.\n')
        md.append('| Replay time (UTC) | Carbon C/G/I gCO2e/kWh | Policy | Placement C/G/I | Mean batch s | '
                  'Mean wait s | gCO2e/job (modeled) |')
        md.append('|---|---|---|---|---:|---:|---:|')
        for at, cond in summary['replay'].items():
            for p in POLICIES:
                s = cond['policies'][p]
                ci = '/'.join(f"{s['carbon_inputs'][x]:g}" for x in REGIONS)
                pl = '/'.join(str(s['placement'][x]) for x in REGIONS)
                md.append(f"| {at[11:16]} | {ci} | {LABEL[p]} | {pl} | {s['batch_mean']:.2f} | "
                          f"{s['wait_mean']:.3f} | {s['emissions_g_per_job']:.4f} |")
    if 'real_replay' in summary:
        rr = summary['real_replay']
        md.append('\n## E. Real carbon trace replay (Electricity Maps 2024 LCA, documented power, Italy input, '
                  '1-CPU jobs, 2 workers/region)\n')
        md.append('Carbon values are recorded Electricity Maps data (life-cycle gCO2eq/kWh) archived in each '
                  'session\'s carbon-inputs.json. Watts are documented SPECpower-derived model inputs '
                  '(not measured). Emissions are modeled.\n')
        md.append('| Replay time (UTC) | Carbon C/G/I gCO2e/kWh | Policy | Placement C/G/I | Mean wait s | '
                  'gCO2e/job (modeled) |')
        md.append('|---|---|---|---|---:|---:|')
        for at, cond in rr['conditions'].items():
            for p in POLICIES:
                s = cond['policies'][p]
                ci = '/'.join(f"{s['carbon_inputs'][x]:g}" for x in REGIONS)
                pl = '/'.join(str(s['placement'][x]) for x in REGIONS)
                md.append(f"| {at[11:16]} | {ci} | {LABEL[p]} | {pl} | {s['wait_mean']:.3f} | "
                          f"{s['emissions_g_per_job']:.5f} |")
        md.append('\n| Policy | Jobs | Cumulative modeled gCO2e | gCO2e/job | vs default |')
        md.append('|---|---:|---:|---:|---:|')
        for p in POLICIES:
            t = rr['cumulative'][p]
            md.append(f"| {LABEL[p]} | {t['jobs']} | {t['total_g']:.4f} | {t['g_per_job']:.5f} | "
                      f"{t['pct_vs_default']:+.1f}% |")
    (OUT / 'tables.md').write_text('\n'.join(md) + '\n')

    # ---- figures ----
    plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})

    # Fig 1: placement per policy
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    bottoms = [0] * 3
    rc = {'cyprus': '#c8553d', 'greece': '#5b8fb9', 'italy': '#6aa84f'}
    for r in REGIONS:
        vals = [summary['baseline'][p]['placement'][r] / summary['baseline'][p]['jobs'] * 30 for p in POLICIES]
        ax.bar([LABEL[p] for p in POLICIES], vals, bottom=bottoms, label=r.title(), color=rc[r])
        bottoms = [b + v for b, v in zip(bottoms, vals)]
    ax.set_ylabel('Jobs per 30'); ax.legend(frameon=False, ncol=3, loc='upper center',
                                           bbox_to_anchor=(0.5, 1.14))
    fig.tight_layout(); fig.savefig(OUT / 'figures/placement.png', dpi=200); plt.close(fig)

    # Fig 2: modeled energy vs emissions
    fig, axs = plt.subplots(1, 2, figsize=(6.6, 3.0))
    for ax, key, title, unit in [(axs[0], 'energy_wh_per_job', 'Modeled energy', 'Wh / 30 jobs'),
                                 (axs[1], 'emissions_g_per_job', 'Modeled emissions', 'gCO2e / 30 jobs')]:
        vals = [summary['baseline'][p][key] * 30 for p in POLICIES]
        ax.bar([LABEL[p].replace('-aware', '') for p in POLICIES], vals,
               color=[COLOR[p] for p in POLICIES])
        for i, v in enumerate(vals):
            ax.text(i, v, f'{v:.2f}', ha='center', va='bottom', fontsize=8)
        ax.set_title(title, fontsize=10); ax.set_ylabel(unit)
    fig.tight_layout(); fig.savefig(OUT / 'figures/energy_emissions.png', dpi=200); plt.close(fig)

    # Fig 3: latency wait + batch
    fig, axs = plt.subplots(1, 2, figsize=(6.8, 3.0), sharey=False)
    for ax, region in zip(axs, ('italy', 'cyprus')):
        vals = [summary['latency'][f'{region}|{p}']['wait_mean'] for p in POLICIES]
        ax.bar([LABEL[p].replace('-aware', '') for p in POLICIES], vals,
               color=[COLOR[p] for p in POLICIES])
        for i, v in enumerate(vals):
            ax.text(i, v, f'{v:.2f}', ha='center', va='bottom', fontsize=8)
        ax.set_title(f'Input data in {region.title()}', fontsize=10)
        ax.set_ylabel('Mean added wait per job (s)')
    fig.tight_layout(); fig.savefig(OUT / 'figures/latency_wait.png', dpi=200); plt.close(fig)

    # Fig 4: capacity
    fig, ax = plt.subplots(figsize=(5.2, 3.0))
    labs = ['1 worker / region', '2 workers / region']
    vals = [summary['capacity'][k]['batch_mean'] for k in ('1', '2')]
    errs = [[v - summary['capacity'][k]['batch_min'] for v, k in zip(vals, ('1', '2'))],
            [summary['capacity'][k]['batch_max'] - v for v, k in zip(vals, ('1', '2'))]]
    ax.bar(labs, vals, yerr=errs, capsize=4, color=['#7a8793', '#2e8b57'])
    ax.set_ylim(13, 16); ax.set_ylabel('Mean observed batch time (s)\n(bars: min-max)')
    fig.tight_layout(); fig.savefig(OUT / 'figures/capacity.png', dpi=200); plt.close(fig)

    # Fig 5: trade-off (emissions vs added wait) for the latency grid
    fig, ax = plt.subplots(figsize=(5.4, 3.4))
    for key, s in summary['latency'].items():
        r, p = key.split('|')
        ax.scatter(s['wait_mean'], s['emissions_g_per_job'], s=70, color=COLOR[p],
                   marker='o' if r == 'italy' else 's', edgecolor='k', linewidth=0.5)
    for p in POLICIES:
        ax.scatter([], [], color=COLOR[p], label=LABEL[p])
    ax.scatter([], [], marker='o', color='w', edgecolor='k', label='input: Italy')
    ax.scatter([], [], marker='s', color='w', edgecolor='k', label='input: Cyprus')
    ax.set_xlabel('Mean added data-access wait per job (s)')
    ax.set_ylabel('Modeled emissions (gCO2e / job)')
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(OUT / 'figures/tradeoff.png', dpi=200); plt.close(fig)

    # Fig 6: carbon replay - modeled emissions and placement per timestamp/policy
    if 'replay' in summary:
        times = list(summary['replay'])
        tlabels = [t[11:16] + ' UTC' for t in times]
        fig, axs = plt.subplots(1, 2, figsize=(9.6, 3.4), gridspec_kw={'width_ratios': [1, 1.25]})
        width = 0.26
        ax = axs[0]
        for k, p in enumerate(POLICIES):
            vals = [summary['replay'][t]['policies'][p]['emissions_g_per_job'] for t in times]
            xs = [i + (k - 1) * width for i in range(len(times))]
            ax.bar(xs, vals, width, color=COLOR[p], label=LABEL[p])
            for x, v in zip(xs, vals):
                ax.text(x, v, f'{v:.3f}', ha='center', va='bottom', fontsize=6.5)
        ax.set_xticks(range(len(times)), tlabels)
        ax.set_ylabel('Modeled gCO2e per job\n(synthetic trace)')
        ax.set_title('Modeled emissions', fontsize=10)
        top = max(summary['replay'][t]['policies'][p]['emissions_g_per_job'] for t in times for p in POLICIES)
        ax.set_ylim(0, top * 1.45)
        ax.legend(frameon=False, fontsize=8, ncol=3, loc='upper center')
        ax = axs[1]
        rc = {'cyprus': '#c8553d', 'greece': '#5b8fb9', 'italy': '#6aa84f'}
        xs, xl, bottoms = [], [], []
        for i, t in enumerate(times):
            for k, p in enumerate(POLICIES):
                xs.append(i * 3.6 + k)
                xl.append(LABEL[p].replace('-aware', '')[:3] + '.')
        bottoms = [0] * len(xs)
        for r in REGIONS:
            vals = [summary['replay'][t]['policies'][p]['placement'][r]
                    for t in times for p in POLICIES]
            ax.bar(xs, vals, 0.85, bottom=bottoms, color=rc[r], label=r.title())
            bottoms = [b + v for b, v in zip(bottoms, vals)]
        ax.set_xticks(xs, xl, fontsize=7.5)
        for i, tl in enumerate(tlabels):
            ax.text(i * 3.6 + 1, max(bottoms) * 1.04, tl, ha='center', fontsize=8.5)
        ax.set_ylim(0, max(bottoms) * 1.15)
        ax.set_ylabel('Jobs (3 batches x 6)')
        ax.set_title('Measured placement', fontsize=10, pad=14)
        ax.legend(frameon=False, ncol=3, fontsize=8, loc='upper center', bbox_to_anchor=(0.5, -0.12))
        fig.tight_layout(); fig.savefig(OUT / 'figures/replay.png', dpi=200); plt.close(fig)

    # Fig 7: real trace - carbon intensity over the day with chosen region, and cumulative emissions
    if 'real_replay' in summary:
        rr = summary['real_replay']
        rc = {'cyprus': '#c8553d', 'greece': '#5b8fb9', 'italy': '#6aa84f'}
        series = defaultdict(list)
        with (ROOT.parent / rr['trace']).open() as f:
            for row in csv.DictReader(f):
                series[row['region']].append((int(row['timestamp'][11:13]), float(row['carbon_gco2_per_kwh'])))
        fig, axs = plt.subplots(1, 2, figsize=(10, 3.6), gridspec_kw={'width_ratios': [1.6, 1]})
        ax = axs[0]
        for r in REGIONS:
            xs, ys = zip(*sorted(series[r]))
            ax.plot(xs, ys, color=rc[r], label=r.title(), lw=1.6)
        top = max(v for r in REGIONS for _, v in series[r])
        for at, cond in rr['conditions'].items():
            hour = int(at[11:13])
            place = cond['policies']['green-scheduler']['placement']
            chosen = max(place, key=place.get)
            ax.axvline(hour, color='#bbbbbb', lw=0.6, zorder=0)
            ax.scatter([hour], [top * 1.08], s=90, color=rc[chosen], edgecolor='k', linewidth=0.5, zorder=3)
            ax.text(hour, top * 1.15, chosen[:2].upper(), ha='center', fontsize=7.5)
        ax.set_xlim(-0.5, 23.5); ax.set_ylim(0, top * 1.22)
        ax.set_xticks(range(0, 24, 4), [f'{h:02d}:00' for h in range(0, 24, 4)])
        ax.set_xlabel(f"UTC, {rr['day']}")
        ax.set_ylabel('Life-cycle carbon intensity\n(gCO2eq/kWh, Electricity Maps)')
        ax.set_title('Recorded carbon intensity; dots = carbon policy placement', fontsize=9.5)
        ax.legend(frameon=False, fontsize=8, loc='center right')
        ax = axs[1]
        vals = [rr['cumulative'][p]['total_g'] for p in POLICIES]
        ax.bar([LABEL[p].replace('-aware', '') for p in POLICIES], vals, color=[COLOR[p] for p in POLICIES])
        for i, p in enumerate(POLICIES):
            t = rr['cumulative'][p]
            note = '' if p == 'default-scheduler' else f"\n({t['pct_vs_default']:+.0f}%)"
            ax.text(i, vals[i], f"{vals[i]:.3f}{note}", ha='center', va='bottom', fontsize=8)
        ax.set_ylim(0, max(vals) * 1.3)
        ax.set_ylabel(f"Modeled gCO2e, {rr['cumulative']['default-scheduler']['jobs']} jobs")
        ax.set_title('Cumulative modeled emissions', fontsize=9.5)
        fig.tight_layout(); fig.savefig(OUT / 'figures/real_replay.png', dpi=200); plt.close(fig)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
