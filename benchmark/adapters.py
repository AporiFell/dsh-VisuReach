"""Adapters for the original LongVideoBench validation and MLVU Dev annotations."""
from pathlib import Path
from string import ascii_uppercase

MLVU = ('plotQA', 'needle', 'ego', 'count', 'order', 'anomaly_reco', 'topic_reasoning')
MLVU_FILES = {f'{i}_{name}.json': name for i, name in enumerate(MLVU, 1)}
FORMATS = ('auto', 'longvideobench', 'mlvu', 'video-mme', 'custom')


def longvideo(row):
    options = row.get('candidates')
    if options is None:
        options = [row[f'option{i}'] for i in range(5)
                   if row.get(f'option{i}') not in (None, 'N/A')]
    gold = row.get('correct_choice')
    if type(gold) is not int or not 0 <= gold < len(options) <= 5:
        raise ValueError('LongVideoBench needs labeled validation questions (lvb_val.json)')
    return dict(id=row['id'], question=row['question'], options=options,
                answer=ascii_uppercase[gold], video=row['video_path'],
                duration=row.get('duration_group'), seconds=row.get('duration'),
                task_type=row.get('question_category'))


def mlvu(row, path, index, root):
    kind = MLVU_FILES.get(path.name, row.get('question_type'))
    if kind == 'findNeedle':
        kind = 'needle'
    if kind not in MLVU or not isinstance(row.get('candidates'), list) or 'answer' not in row:
        raise ValueError(f'expected MLVU Dev multiple-choice data: {path.name} #{index}')
    options = row['candidates']
    matches = [i for i, value in enumerate(options) if value == row['answer']]
    issues = []
    if not matches:
        issues.append('missing_gold_option')
    if len(matches) > 1:
        issues.append('duplicate_gold_option')
    if not row['question'].strip():
        issues.append('blank_question')
    if any(not x.strip() for x in options):
        issues.append('blank_option')
    # The upstream qa_template takes the last match and leaves index -1 as '@'.
    gold = ascii_uppercase[matches[-1]] if matches else '@'
    name = Path(row['video'])
    if len(name.parts) == 1 and root is not None:
        paths = [root / part / name for part in (kind, path.stem, '')]
        found = list(dict.fromkeys(p for p in paths if p.is_file()))
        if len(found) != 1:
            raise ValueError(f'expected exactly one {name} in {kind}, {path.stem} or media root')
        name = found[0].relative_to(root)
    return dict(id=row.get('question_id', f'{kind}:{index}'), video=str(name),
                question=row['question'], options=options, answer=gold, task_type=kind,
                seconds=row.get('duration'), issues=issues)


def annotations(path, root, fmt, reader):
    if path.is_dir():
        if fmt not in ('auto', 'mlvu'):
            raise ValueError('only MLVU Dev accepts a directory')
        files = [path / name for name in MLVU_FILES]
        fmt = 'mlvu'
    else:
        files = [path]
    for file in files:
        for index, row in enumerate(reader(file)):
            kind = fmt
            if kind == 'auto':
                if 'video_path' in row and ('correct_choice' in row or 'candidates' in row):
                    kind = 'longvideobench'
                elif 'candidates' in row and 'question_type' in row:
                    kind = 'mlvu'
                else:
                    kind = 'video-mme' if 'video_id' in row else 'custom'
            if kind == 'longvideobench':
                row = longvideo(row)
            elif kind == 'mlvu':
                row = mlvu(row, file, index, root)
            elif kind == 'video-mme' and 'video_id' not in row:
                raise ValueError('Video-MME requires video_id')
            yield kind, row
