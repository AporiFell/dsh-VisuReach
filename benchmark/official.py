"""Run the exact evaluator linked from Video-MME, retaining its answer denominator."""
from contextlib import redirect_stdout
from io import StringIO
import json
import runpy

from .data import digest

# thanku-all/parse_answer@afd52cfe3dde5b3685e0d4f760c10c756860c758
SCORER_SHA = '5ab5d0304b61f6285d75553cdb46377f2f29cba84963bd7879cc2efa435d46c3'


def official(path, scorer):
    if digest(scorer) != SCORER_SHA:
        raise ValueError('unexpected Video-MME evaluator, see benchmark/README.md')
    source = path / 'video_mme.json'
    videos = json.loads(source.read_text(encoding='utf-8'))
    durations = sorted({v['duration'] for v in videos})
    if not durations or not set(durations) <= {'short', 'medium', 'long'}:
        raise ValueError('invalid duration')
    for duration in durations:
        group = [v for v in videos if v['duration'] == duration]
        if len(group) != 300 or any(len(v['questions']) != 3 for v in group):
            raise ValueError('official scoring needs 300 videos x 3 questions per duration')
    with (path / 'results.jsonl').open(encoding='utf-8') as f:
        rows = [json.loads(line) for line in f]
    recorded = {r['id']: (r['answer'], r['output'] or '') for r in rows}
    exported = {q['question_id']: (q['answer'], q['response'])
                for v in videos for q in v['questions']}
    if len(rows) != len(videos)*3 or len(recorded) != len(rows) or recorded != exported:
        raise ValueError('export does not match recorded answers')
    module = runpy.run_path(str(scorer))
    report = StringIO()
    with redirect_stdout(report):
        module['eval_your_results'](str(source), video_types=durations,
                                    return_sub_categories_accuracy=True, return_task_types_accuracy=True)
    answered = correct = 0
    for video in videos:
        for question in video['questions']:
            answer = module['extract_characters_regex'](question['response'])
            if answer:
                answered += 1
                correct += int(answer == question['answer'])
    n = len(videos) * 3
    (path / 'official.txt').write_text(report.getvalue(), encoding='utf-8')
    return dict(scorer=SCORER_SHA, results=digest(path / 'results.jsonl'),
                durations=durations, questions=n, answered=answered, correct=correct,
                coverage=answered/n, official_accuracy=correct/answered if answered else 0,
                official_correct_over_all=correct/n)
