"""#388 part 2 tables and plot: design A at run time limits of 60, 90 and 120 s on the development requests.

    python eval/constraint_388_varied.py --runs results/3-cost-and-speed/data/time-limits/reports \
        --grades results/3-cost-and-speed/data/time-limits/grades/grades.json --out results/3-cost-and-speed/data/time-limits

Reads the run reports written by eval/constraint_388_runs.py and their blind grades (eval/grade_blind.py),
and writes `varied.md`, `varied.json` and `varied.svg`. Per level: PASS, USD per PASS over all runs
(settled and uncertain apart), latency, runs over the level's limit, usage and rate-limited opens, and the
spread over the three repeats (PASS, spend and median latency per repeat). A run's level and repeat come from
its report (`limits.level`, `repeat`); the grades are matched by run id. Offline: no network, no model.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import constraint_388 as cs  # noqa: E402
from eval.tables_289 import wilson  # noqa: E402

Q = Decimal('0.0001')


def load_runs(folder: Path) -> list[dict]:
    out = []
    for p in sorted(folder.rglob('*.json')):
        rep = json.loads(p.read_text(encoding='utf-8'))
        lim = rep.get('limits') or {}
        if 'level' not in lim or 'repeat' not in rep:
            raise ValueError(f'{p}: not a #388 varied-condition report')
        m = cs.run_metrics(dict(model='sol62', arm=rep.get('arm', 'A'), id=rep['request']['id'], record=rep))
        m.update(level=int(lim['level']), repeat=int(rep['repeat']), research_until_s=lim.get('research_until_s'),
                 final_by_s=lim.get('final_by_s'))
        out.append(m)
    return out


def load_grades(path: Path) -> dict[str, dict]:
    """Run id -> final grade, for TechScout answers."""
    data = json.loads(path.read_text(encoding='utf-8'))
    out = {}
    for row in data['rows']:
        a = row['answer']
        if a.get('system') == 'techscout' and row.get('final'):
            if a['source'] in out:
                raise ValueError(f'two grades for {a["source"]}')
            out[a['source']] = row['final']
    return out


def attach(runs: list[dict], grades: dict[str, dict]) -> list[dict]:
    out = []
    for r in runs:
        g = grades.get(r['run_id'])
        out.append(dict(r, verdict=g['verdict'] if g else None, misleading=bool(g and g.get('misleading'))))
    return out


def level_table(runs: list[dict]) -> dict:
    levels = sorted({r['level'] for r in runs})
    data = {}
    for lv in levels:
        rs = [r for r in runs if r['level'] == lv]
        s = cs.summarize(rs)
        s['over_limit'] = sum(1 for r in rs if r['seconds'] is not None and r['seconds'] > lv)
        s['misleading'] = sum(1 for r in rs if r.get('misleading'))
        s['pass_rate'] = round(s['passes'] / len(rs), 3) if rs else None
        w = wilson(s['passes'], len(rs))
        s['pass_rate_95'] = [round(w[0], 2), round(w[1], 2)] if w else None
        reps = {}
        for k in sorted({r['repeat'] for r in rs}):
            rr = [r for r in rs if r['repeat'] == k]
            secs = [r['seconds'] for r in rr if r['seconds'] is not None]
            reps[str(k)] = dict(runs=len(rr), passes=sum(1 for r in rr if r['verdict'] == 'PASS'),
                                settled_usd=str(cs.dsum(r['settled_usd'] for r in rr if r['settled_usd'] is not None)),
                                median_s=round(statistics.median(secs), 1) if secs else None)
        s['repeats'] = reps
        p = [v['passes'] for v in reps.values()]
        u = [Decimal(v['settled_usd']) for v in reps.values()]
        m = [v['median_s'] for v in reps.values() if v['median_s'] is not None]
        s['spread'] = dict(passes=dict(min=min(p), max=max(p), range=max(p) - min(p)) if p else None,
                           settled_usd=dict(min=str(min(u)), max=str(max(u)), range=str(max(u) - min(u))) if u else None,
                           median_s=dict(min=min(m), max=max(m), range=round(max(m) - min(m), 1)) if m else None)
        # Requests whose PASS/not-PASS outcome differed between repeats at this level.
        ids = sorted({r['id'] for r in rs})
        s['unstable_requests'] = [i for i in ids
                                  if len({r['verdict'] == 'PASS' for r in rs if r['id'] == i}) > 1]
        data[str(lv)] = s
    return data


def changes(levels: dict, base: str = '120') -> list[dict]:
    """Each shorter level against the base: PASSes lost, spend saved, cost per PASS."""
    out = []
    b = levels.get(base)
    if not b:
        return out
    for lv, s in levels.items():
        if lv == base:
            continue
        saved = Decimal(b['spend']['settled_usd']) - Decimal(s['spend']['settled_usd'])
        out.append(dict(level=lv, base=base, pass_diff=s['passes'] - b['passes'], runs=s['runs'], settled_saved=str(saved),
                        usd_per_pass=s['spend']['usd_per_pass_settled'],
                        base_usd_per_pass=b['spend']['usd_per_pass_settled'],
                        median_s=s['latency']['median_s'], base_median_s=b['latency']['median_s']))
    return out


# ---------------------------------------------------------------- plot (hand-written SVG, no plotting library)

def svg(levels: dict) -> str:
    lv = list(levels)
    w, h, pad = 720, 300, 50
    panel_w = (w - 3 * pad) / 2

    def xpos(i, x0):
        return x0 + (i + 0.5) * panel_w / len(lv)

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="sans-serif" font-size="12">',
             '<rect width="100%" height="100%" fill="#ffffff"/>']
    # Left: PASS per repeat (dots) and mean (bar outline), out of runs per repeat.
    x0, top, bottom = pad, 40, h - 50
    max_runs = max(max(r['runs'] for r in s['repeats'].values()) for s in levels.values())
    parts.append(f'<text x="{x0}" y="22" font-weight="bold">PASS per repeat (of {max_runs} requests)</text>')
    parts.append(f'<line x1="{x0}" y1="{bottom}" x2="{x0 + panel_w}" y2="{bottom}" stroke="#444"/>')
    parts.append(f'<line x1="{x0}" y1="{top}" x2="{x0}" y2="{bottom}" stroke="#444"/>')
    for t in range(0, max_runs + 1, max(1, max_runs // 4)):
        y = bottom - t / max_runs * (bottom - top)
        parts.append(f'<text x="{x0 - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#444">{t}</text>')
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0 + panel_w}" y2="{y:.1f}" stroke="#ddd"/>')
    for i, key in enumerate(lv):
        s = levels[key]
        x = xpos(i, x0)
        ps = [r['passes'] for r in s['repeats'].values()]
        mean = sum(ps) / len(ps)
        ym = bottom - mean / max_runs * (bottom - top)
        parts.append(f'<rect x="{x - 22:.1f}" y="{ym:.1f}" width="44" height="{bottom - ym:.1f}" fill="#4878a8" fill-opacity="0.35"/>')
        for j, p in enumerate(ps):
            y = bottom - p / max_runs * (bottom - top)
            parts.append(f'<circle cx="{x - 12 + 12 * j:.1f}" cy="{y:.1f}" r="4" fill="#1f4e79"/>')
        parts.append(f'<text x="{x:.1f}" y="{bottom + 18}" text-anchor="middle">{key} s</text>')
    parts.append(f'<text x="{x0 + panel_w / 2:.1f}" y="{h - 12}" text-anchor="middle" fill="#444">run time limit</text>')
    # Right: USD per PASS and median seconds per level.
    x1 = 2 * pad + panel_w
    vals = [float(levels[k]['spend']['usd_per_pass_settled']) if levels[k]['spend']['usd_per_pass_settled'] else 0.0
            for k in lv]
    vmax = max(vals + [0.01]) * 1.2
    parts.append(f'<text x="{x1}" y="22" font-weight="bold">USD per PASS (all runs) and median s</text>')
    parts.append(f'<line x1="{x1}" y1="{bottom}" x2="{x1 + panel_w}" y2="{bottom}" stroke="#444"/>')
    parts.append(f'<line x1="{x1}" y1="{top}" x2="{x1}" y2="{bottom}" stroke="#444"/>')
    for i, key in enumerate(lv):
        x = xpos(i, x1)
        s = levels[key]
        v = s['spend']['usd_per_pass_settled']
        if v is None:
            parts.append(f'<text x="{x:.1f}" y="{bottom - 6}" text-anchor="middle">no PASS</text>')
        else:
            y = bottom - float(v) / vmax * (bottom - top)
            parts.append(f'<rect x="{x - 22:.1f}" y="{y:.1f}" width="44" height="{bottom - y:.1f}" fill="#c8793a" fill-opacity="0.6"/>')
            parts.append(f'<text x="{x:.1f}" y="{y - 6:.1f}" text-anchor="middle">${Decimal(v):.3f}</text>')
        parts.append(f'<text x="{x:.1f}" y="{bottom + 18}" text-anchor="middle">{key} s</text>')
        parts.append(f'<text x="{x:.1f}" y="{bottom + 32}" text-anchor="middle" fill="#444">median {s["latency"]["median_s"]} s</text>')
    parts.append('</svg>')
    return '\n'.join(parts) + '\n'


def usd(v, places=3):
    return 'n/a (no PASS)' if v is None else f'{Decimal(v):.{places}f}'


def markdown(data: dict) -> str:
    L = data['levels']
    md = ['# #388 part 2: design A at three run time limits (development requests)', '',
          'Generated by [`eval/constraint_388_varied.py`](../../../../eval/constraint_388_varied.py). Every figure counts '
          'all runs at the level, including FAIL, PARTIAL and fallback runs. USD per PASS = settled spend of all runs / '
          'PASS; the upper figure adds uncertain spend. A level with no PASS shows n/a, never 0.', '',
          '![PASS per repeat and USD per PASS by run time limit](varied.svg)', '',
          '## Per level', '',
          '| Limit | Research until / final by | Runs | PASS (rate, 95% CI) | PARTIAL | FAIL | Misleading | Median s | p90 s | Max s | '
          'Runs over limit | Model calls/run | Tokens/run | Retailer req. | Opens (rate-limited) | Settled USD | '
          'Uncertain USD | USD/run | **USD per PASS** (upper) |',
          '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for lv, s in L.items():
        v, la, sp = s['verdicts'], s['latency'], s['spend']
        md.append(f'| {lv} s | {s["research_until_s"]} / {s["final_by_s"]} s | {s["runs"]} | {s["passes"]} ({s["pass_rate"]:.0%}, {s["pass_rate_95"][0]:.2f}-{s["pass_rate_95"][1]:.2f}) | '
                  f'{v.get("PARTIAL", 0)} | {v.get("FAIL", 0)} | {s["misleading"]} | {la["median_s"]} | {la["p90_s"]} | '
                  f'{la["max_s"]} | {s["over_limit"]} | {s["model_calls_per_run"]} | {s["tokens_per_run"]:,} | '
                  f'{s["retailer_requests"]} | {s["opens"]} ({s["opens_rate_limited"]}) | {usd(sp["settled_usd"])} | '
                  f'{usd(sp["uncertain_usd"])} | {usd(sp["settled_per_run"], 4)} | **{usd(sp["usd_per_pass_settled"])}** '
                  f'({usd(sp["usd_per_pass_upper"])}) |')
    md += ['', '## Where the limit changes the result (against 120 s)', '',
           '| Limit | PASS vs 120 s (+ more, - fewer) | Spend saved vs 120 s | USD per PASS (120 s) | Median s (120 s) |',
           '|---|---:|---:|---|---|']
    for c in data['changes']:
        md.append(f'| {c["level"]} s | {c["pass_diff"]:+d} of {c["runs"]} | {usd(c["settled_saved"])} | '
                  f'{usd(c["usd_per_pass"])} ({usd(c["base_usd_per_pass"])}) | {c["median_s"]} ({c["base_median_s"]}) |')
    md += ['', '## Run-to-run spread over the three repeats (for #394)', '',
           '| Limit | PASS per repeat | PASS range | Settled USD per repeat | Spend range | Median s per repeat | '
           'Median range | Requests that flipped PASS between repeats |', '|---|---|---:|---|---:|---|---:|---|']
    for lv, s in L.items():
        r, sp = s['repeats'], s['spread']
        md.append(f'| {lv} s | {" / ".join(str(x["passes"]) for x in r.values())} | {sp["passes"]["range"]} | '
                  f'{" / ".join(usd(x["settled_usd"]) for x in r.values())} | {usd(sp["settled_usd"]["range"])} | '
                  f'{" / ".join(str(x["median_s"]) for x in r.values())} | {sp["median_s"]["range"]} | '
                  f'{", ".join(s["unstable_requests"]) or "none"} |')
    return '\n'.join(md) + '\n'


def build(runs_dir: Path, grades_path: Path) -> dict:
    runs = attach(load_runs(runs_dir), load_grades(grades_path))
    levels = level_table(runs)
    for lv, s in levels.items():
        one = next(r for r in runs if str(r['level']) == lv)
        s['research_until_s'], s['final_by_s'] = one['research_until_s'], one['final_by_s']
    return dict(levels=levels, changes=changes(levels), ungraded=sum(1 for r in runs if r['verdict'] is None),
                runs=runs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--runs', required=True)
    ap.add_argument('--grades', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = build(Path(args.runs), Path(args.grades))
    runs = data.pop('runs')
    (out / 'varied.json').write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    (out / 'varied.md').write_text(markdown(data), encoding='utf-8')
    (out / 'varied.svg').write_text(svg(data['levels']), encoding='utf-8')
    with (out / 'varied-runs.jsonl').open('w', encoding='utf-8', newline='\n') as fh:
        for r in runs:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(json.dumps(dict(levels=list(data['levels']), runs=len(runs), ungraded=data['ungraded'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
