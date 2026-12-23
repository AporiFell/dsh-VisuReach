"""Normalize public questions before starting any paid calls."""
import hashlib
import json
import re
import string
from pathlib import Path

from .adapters import annotations


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def rows(path):
    if path.suffix == '.parquet':
        import pyarrow.parquet as pq
        yield from pq.read_table(path).to_pylist()
    elif path.suffix == '.jsonl':
        with path.open(encoding='utf-8-sig') as f:
            yield from (json.loads(line) for line in f if line.strip())
    else:
        for row in json.loads(path.read_text(encoding='utf-8-sig')):
            if 'questions' in row:
                for q in row['questions']:
                    yield {**row, **q}
            else:
                yield row


def dataset(path, root, limit=None, fmt='auto'):
    if root is not None:
        root = root.resolve(strict=True)
    seen, hashes, tasks = set(), {}, []
    for kind, row in annotations(path, root, fmt, rows):
        if tasks and kind != tasks[0]['benchmark']:
            raise ValueError('use a separate run for each benchmark')
        key = str(row.get('question_id', row.get('id', ''))).strip()
        if not key or key in seen:
            raise ValueError(f'missing/duplicate question ID: {key!r}')
        seen.add(key)
        name = row['video'] if 'video' in row else str(row.get('videoID') or row['video_id']) + '.mp4'
        video = Path(name)
        if video.is_absolute() or '..' in video.parts:
            raise ValueError(f'unauthorized video for {key}')
        if root is not None:
            video = (root / video).resolve(strict=True)
            if not video.is_relative_to(root) or not video.is_file():
                raise ValueError(f'unauthorized video for {key}')
            if video not in hashes:
                hashes[video] = digest(video)
        question = row['question'].strip()
        options = row['options']
        if (not question and kind != 'mlvu') or not isinstance(options, list) or not 2 <= len(options) <= 26:
            raise ValueError(f'invalid question/options for {key}')
        labels = string.ascii_uppercase[:len(options)]
        answer = row['answer'].strip().upper()
        issues = row.get('issues', []) if kind == 'mlvu' else []
        if (len(answer) != 1 or answer not in labels) and 'missing_gold_option' not in issues:
            raise ValueError(f'invalid gold for {key}')
        choices = []
        for label, option in zip(labels, options):
            if kind in ('mlvu', 'longvideobench'):
                choices.append(f'{label}. {option}')
                continue
            option = re.sub(rf'^{label}[.):]\s*', '', option.strip())
            if not option:
                raise ValueError(f'empty choice for {key}')
            choices.append(f'{label}. {option}')
        mme = None
        if kind == 'video-mme':
            mme = {k: row.get(k) for k in ('video_id', 'videoID', 'url', 'sub_category')}
        tasks.append(dict(benchmark=kind, mme=mme, id=key, issues=issues, seconds=row.get('seconds'),
                          video=str(video.relative_to(root) if root else video), sha256=hashes.get(video),
                          question=question, choices=choices, labels=labels, answer=answer,
                          duration=row.get('duration'), domain=row.get('domain'),
                          task_type=row.get('task_type')))
        if len(tasks) == limit:
            break
    if not tasks:
        raise ValueError('empty dataset')
    return tasks


def prediction(raw, labels):
    # Never infer a guess from prose, a list of alternatives or a missing response.
    value = raw.strip().upper()
    return value if len(value) == 1 and value in labels else None


def video_mme(tasks, results):
    """Group predictions for the Video-MME evaluation script (--results_file)."""
    videos = {}
    for task, result in zip(tasks, results, strict=True):
        info = task['mme']
        vid = str(info['video_id'])
        video = videos.setdefault(vid, {**info, 'duration': task['duration'],
                                         'domain': task['domain'], 'questions': []})
        video['questions'].append(dict(question_id=task['id'], task_type=task['task_type'],
                                       question=task['question'], options=task['choices'],
                                       answer=task['answer'], response=result['output'] or ''))
    return list(videos.values())
