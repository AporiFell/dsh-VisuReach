"""Run from the VisuReach checkout with python -m benchmark."""
import argparse
from collections import Counter
import fcntl
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from .adapters import FORMATS
from .reference import reference_score
from .data import dataset, digest, fingerprint, video_mme
from .official import official
from .report import COSTS, compare, read_results, summarize
from .session import PLUGIN, run_one

DEFAULT_ENDPOINT = 'https://api.deepseek.com/chat/completions'


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError('must be positive')
    return n


def signature(root):
    return fingerprint({str(p.relative_to(root)): digest(p) for p in sorted(root.rglob('*'))
                        if p.suffix in ('.js', '.json', '.py') and p.is_file()})


def write(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def execute(args, tasks):
    url = urlsplit(args.endpoint)
    if url.scheme != 'https' or not url.hostname or url.username or url.query or url.fragment:
        raise ValueError('use HTTPS endpoint without credentials, query or fragment')
    args.key_env = 'DEEPSEEK_API_KEY' if url.hostname == 'api.deepseek.com' else 'QA_API_KEY'
    if not os.getenv(args.key_env):
        raise ValueError(f'set {args.key_env} in the environment')
    transport = getattr(args, 'image_transport', 'inline')
    if transport == 'files' and (args.endpoint != DEFAULT_ENDPOINT or args.mode != 'vision'):
        raise ValueError('files requires vision mode and the official DeepSeek endpoint')
    cfg = json.loads(args.config.read_text())
    engine = Path(cfg['evidenweftPath'])
    if not engine.is_absolute() or not (engine / 'evidenweft_runtime').is_dir():
        raise ValueError('set absolute evidenweftPath')
    if cfg.get('streamDb') or cfg.get('ic01') is False:
        raise ValueError('requires offline IC-01 config')
    meta = dict(benchmark=tasks[0]['benchmark'], dataset=fingerprint(tasks), ids=[t['id'] for t in tasks],
                condition=args.condition, model=args.model, endpoint=args.endpoint,
                mode=args.mode, image_transport=transport, timeout=args.timeout, max_calls=args.max_calls,
                max_tokens=args.max_tokens, config=digest(args.config),
                plugin=signature(PLUGIN), engine=signature(engine),
                driver=signature(Path(__file__).parent),
                node=subprocess.check_output(['node', '-v'], text=True).strip())
    path = args.out.resolve()
    if path.is_relative_to(PLUGIN.parent):
        raise ValueError('keep private results outside the checkout')
    path.mkdir(parents=True, exist_ok=True)
    with (path / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = path / 'run.json'
        rows = read_results(path)
        if manifest.exists():
            if not args.resume or json.loads(manifest.read_text()) != meta:
                raise ValueError('use a new output directory or --resume with unchanged inputs')
        elif rows:
            raise ValueError('missing run.json')
        else:
            write(manifest, meta)
        if [r['id'] for r in rows] != meta['ids'][:len(rows)]:
            raise ValueError('inconsistent results')
        with (path / 'results.jsonl').open('a', encoding='utf-8') as f:
            for task in tasks[len(rows):]:
                row = run_one(args, task)
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                f.flush()
                os.fsync(f.fileno())
                rows.append(row)
                print(f"{len(rows)}/{len(tasks)} {row['id']} {row['failure'] or 'ok'}", flush=True)
                if row['failure'] in {'http_400', 'http_401', 'http_402', 'http_403',
                                      'http_404', 'http_422', 'http_429'}:
                    break
        report = summarize(rows)
        report.update(assigned=len(tasks), complete=len(rows) == len(tasks))
        if report['complete'] and all(t['mme'] for t in tasks):
            write(path / 'video_mme.json', video_mme(tasks, rows))
        if report['complete'] and meta['benchmark'] == 'longvideobench':
            write(path / 'longvideobench.json', {r['id']: r['output'] or '' for r in rows})
        report['benchmark'] = meta['benchmark']
        write(path / 'summary.json', report)
        print(json.dumps(report, indent=2))
        if not report['complete'] or report['failure_rate'] == 1:
            raise SystemExit(1)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('questions', type=Path)
    common.add_argument('--media', type=Path)
    common.add_argument('--dataset', choices=FORMATS, default='auto')
    common.add_argument('--limit', type=positive)
    check = commands.add_parser('check', parents=[common])
    check.add_argument('--annotations-only', action='store_true')
    run = commands.add_parser('run', parents=[common])
    run.add_argument('--config', required=True, type=Path)
    run.add_argument('--out', required=True, type=Path)
    run.add_argument('--model', required=True)
    run.add_argument('--endpoint', default=DEFAULT_ENDPOINT)
    run.add_argument('--image-transport', choices=['inline', 'files'], default='inline')
    run.add_argument('--mode', choices=['vision', 'text'], required=True)
    run.add_argument('--condition', choices=['A', 'B'], default='B')
    run.add_argument('--timeout', type=positive, default=600)
    run.add_argument('--max-calls', type=positive, default=8)
    run.add_argument('--max-tokens', type=positive, default=2048)
    run.add_argument('--resume', action='store_true')
    score = commands.add_parser('official')
    score.add_argument('run', type=Path)
    score.add_argument('--scorer', type=Path, required=True)
    cmp = commands.add_parser('compare')
    cmp.add_argument('--official', action='store_true')
    cmp.add_argument('runs', nargs='+', type=Path)
    cmp.add_argument('--costs', nargs='+', choices=COSTS, default=['elapsed_s', 'total_tokens'])
    args = parser.parse_args()
    if args.command == 'official':
        meta = json.loads((args.run / 'run.json').read_text())
        if meta.get('benchmark') in ('mlvu', 'longvideobench'):
            report = reference_score(args.run, args.scorer, meta)
        else:
            report = official(args.run, args.scorer)
        write(args.run / 'official.json', report)
        print(json.dumps(report, indent=2))
        return
    if args.command == 'compare':
        print(json.dumps(compare(args.runs, args.costs, args.official), indent=2))
        return
    if args.command == 'check' and args.annotations_only:
        args.media = None
    elif not args.media:
        parser.error('--media is required except for check --annotations-only')
    tasks = dataset(args.questions, args.media, args.limit, args.dataset)
    if args.command == 'check':
        print(json.dumps(dict(benchmark=tasks[0]['benchmark'], questions=len(tasks),
                              videos=len({t['sha256'] for t in tasks}) if args.media else None,
                              task_types=Counter(t['task_type'] for t in tasks),
                              issues={t['id']: t['issues'] for t in tasks if t['issues']},
                              dataset=fingerprint(tasks))))
    else:
        execute(args, tasks)


if __name__ == '__main__':
    main()
