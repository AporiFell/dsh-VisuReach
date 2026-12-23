"""Offline reference scoring without importing the upstream GPU inference stacks."""
import ast
from collections import defaultdict
from hashlib import sha256
import json
import logging
import random
import re
from statistics import fmean

from .adapters import MLVU
from .data import digest

# lmms-eval b328f2b282eca509fe9f78a15b29748cf48a404a
LVB_SHA = 'f9d3c371568bc1e0b23d6ade135096e91ee3d3b53a80d9115814cfbe51be003c'
MCQ_SHA = 'a0936db7e1ca3f81b872efd46b46f8f609bae4c03a08a1e32b120636af4e9865'
# JUNJIE99/MLVU bc1a68d1efbcdb949a20a83677e1e8b4ec9f3e79
MLVU_SHA = '82ba60a85196a99bf48a2c175592bc24ff869ae13fb43cf299f6a48eaeab7ae9'


def verified(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f'unexpected evaluator version: {path.name}')
    return data


def functions(path, expected, names, **scope):
    # Read and verify the exact bytes compiled. Keep only pure scoring functions.
    tree = ast.parse(verified(path, expected))
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(tree, str(path), 'exec'), scope)
    return scope


def longvideo_score(rows, root):
    helper = root / '_task_utils/mcq_extract.py'
    scope = {}
    exec(compile(verified(helper, MCQ_SHA), str(helper), 'exec'), scope)
    api = functions(root / 'longvideobench/utils.py', LVB_SHA, {
        'parse_multi_choice_response', 'eval_multi_choice', 'evaluate_longvideobench',
        'longvideobench_aggregate_results', 'calculate_ins_level_acc'},
        re=re, random=random.Random(0), defaultdict=defaultdict, eval_logger=logging.getLogger(),
        extract_final_mcq_answer=scope['extract_final_mcq_answer'])
    samples = []
    for r in rows:
        # Upstream uses a random fallback for unparseable responses. Never guess on API failure.
        pred = api['parse_multi_choice_response'](r['output'], list(r['labels']), {}) if r['output'] else None
        samples.append(dict(id=r['id'], parsed_pred=pred, answer=r['answer'],
                            duration_group=r['duration'], question_category=r['task_type']))
    return dict(scorer=LVB_SHA, helper=MCQ_SHA, seed=0,
                official_accuracy=api['longvideobench_aggregate_results'](samples),
                correct=sum(s['parsed_pred'] == s['answer'] for s in samples))


def mlvu_score(rows, scorer):
    check = functions(scorer, MLVU_SHA, {'check_ans'})['check_ans']
    groups = defaultdict(list)
    for r in rows:
        correct = check(r['output'] or '', f"({r['answer']})")
        groups[r['task_type']].append(bool(correct))
    if set(groups) != set(MLVU):
        raise ValueError('MLVU Dev M-Avg requires all seven task types')
    scores = {k: fmean(v) for k, v in groups.items()}
    return dict(scorer=MLVU_SHA, per_task=scores, official_accuracy=fmean(scores.values()),
                correct=sum(sum(v) for v in groups.values()))


def reference_score(path, scorer, meta):
    log = path / 'results.jsonl'
    with log.open(encoding='utf-8') as f:
        rows = [json.loads(line) for line in f]
    if not rows or [r['id'] for r in rows] != meta['ids']:
        raise ValueError('incomplete or reordered run')
    compute = {'mlvu': mlvu_score, 'longvideobench': longvideo_score}[meta['benchmark']]
    score = compute(rows, scorer)
    score.update(questions=len(rows), coverage=sum(bool(r['output']) for r in rows) / len(rows),
                 results=digest(log), benchmark=meta['benchmark'])
    return score
