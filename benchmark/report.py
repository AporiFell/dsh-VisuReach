"""Aggregate over all assigned questions and compare matched runs."""
from collections import Counter
import json
import math
from statistics import fmean

from .data import digest
from .official import SCORER_SHA
from .reference import LVB_SHA, MLVU_SHA

COSTS = ('elapsed_s', 'first_response_s', 'api_ttft_s', 'tool_calls',
         'observed_frames', 'unique_frames', 'total_tokens', 'cpu_s',
         'peak_rss_mib', 'peak_pss_mib')


def summarize(rows):
    n = len(rows)
    failures = Counter(r['failure'] for r in rows if r['failure'])
    out = dict(n=n, correct=sum(r['correct'] for r in rows),
               failures=dict(failures), failure_rate=sum(failures.values()) / n)
    out['accuracy'] = out['correct'] / n
    out['metrics'] = {}
    for key in (*COSTS, 'prompt_tokens', 'completion_tokens', 'api_calls',
                'returned_frames', 'tool_errors', 'host_calls', 'image_inputs'):
        vals = sorted(r[key] for r in rows if r.get(key) is not None)
        out['metrics'][key] = dict(count=len(vals), mean=fmean(vals) if vals else None,
                                   p95=vals[math.ceil(.95 * len(vals))-1] if vals else None,
                                   total=sum(vals) if vals else None)
    for key in ('duration', 'domain', 'task_type'):
        groups = {}
        for r in rows:
            if r.get(key) is not None:
                g = groups.setdefault(str(r[key]), dict(n=0, correct=0))
                g['n'] += 1
                g['correct'] += r['correct']
                g['accuracy'] = g['correct'] / g['n']
        out[key] = groups
    out['annotation_issues'] = dict(Counter(i for r in rows for i in r.get('issues', [])))
    if rows[0].get('benchmark') == 'mlvu':
        out['strict_macro_accuracy'] = fmean(g['accuracy'] for g in out['task_type'].values())
    return out


def frontier(points):
    # points = name -> (accuracy, cost1, ...), costs are minimized.
    def dominates(a, b):
        return a != b and a[0] >= b[0] and all(x <= y for x, y in zip(a[1:], b[1:]))
    return [k for k, p in points.items() if not any(dominates(q, p) for q in points.values())]


def compare(paths, costs, official=False):
    points, excluded, ref = {}, {}, None
    for path in paths:
        name = str(path.resolve())
        meta = json.loads((path / 'run.json').read_text())
        if ref is not None and meta['dataset'] != ref:
            raise ValueError('different questions, order, gold or video hashes')
        ref = meta['dataset']
        rows = read_results(path)
        if [r['id'] for r in rows] != meta['ids']:
            raise ValueError(f'incomplete or reordered run: {name}')
        report = summarize(rows)
        missing = [c for c in costs if report['metrics'][c]['count'] != len(rows)]
        if missing or report['failure_rate'] == 1:
            excluded[name] = missing or ['all_failed']
            continue
        score = report['accuracy']
        if official:
            result = json.loads((path / 'official.json').read_text())
            expected = {'mlvu': MLVU_SHA, 'longvideobench': LVB_SHA}.get(meta.get('benchmark'), SCORER_SHA)
            if (result['scorer'] != expected or result['results'] != digest(path / 'results.jsonl')
                    or result['questions'] != len(rows)):
                raise ValueError(f'official results out of date: {name}')
            score = result['official_accuracy']
        points[name] = [score, *(report['metrics'][c]['mean'] for c in costs)]
    return dict(axes=['official_accuracy' if official else 'accuracy', *costs], points=points, excluded=excluded,
                pareto=frontier(points))


def read_results(path):
    log = path / 'results.jsonl'
    if not log.exists():
        return []
    with log.open(encoding='utf-8') as f:
        return [json.loads(line) for line in f]
