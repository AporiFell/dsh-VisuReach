"""Tests use fabricated annotations only."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from benchmark.adapters import MLVU_FILES
from benchmark.data import dataset
from benchmark.reference import reference_score
from benchmark.report import compare, summarize
from benchmark.session import run_one


class Datasets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.video = self.base / 'clip.mp4'
        self.video.write_bytes(b'video')
        self.lvb = self.base / 'lvb_val.json'
        self.example = dict(id='1', question='Test?', video_path='clip.mp4', video_id='other',
                            duration=73, duration_group='short', question_category='reasoning',
                            correct_choice=1, candidates=['one', 'two', 'three'])

    def test_longvideo(self):
        self.lvb.write_text(json.dumps([self.example]))
        task, = dataset(self.lvb, self.base)
        self.assertEqual(task['answer'], 'B')
        self.assertIsNone(task['mme'])
        self.assertEqual(task['task_type'], 'reasoning')
        self.assertEqual(task['duration'], 'short')
        flat = dict(self.example, option0='yes', option1='no', option2='N/A')
        del flat['candidates']
        self.lvb.write_text(json.dumps([flat]))
        self.assertEqual(dataset(self.lvb, self.base)[0]['labels'], 'AB')
        flat['correct_choice'] = -1
        self.lvb.write_text(json.dumps([flat]))
        with self.assertRaisesRegex(ValueError, 'labeled'):
            dataset(self.lvb, self.base)

    def test_mlvu(self):
        records = [dict(video='clip.mp4', question='Test?', candidates=['a','b','b','d'],
                        answer=gold, question_type='findNeedle') for gold in ['b','missing']]
        name = self.base / '2_needle.json'
        name.write_text(json.dumps(records))
        tasks = dataset(name, self.base)
        self.assertEqual(tasks[0]['id'], 'needle:0')
        self.assertEqual(tasks[0]['answer'], 'C')
        self.assertIn('duplicate_gold_option', tasks[0]['issues'])
        self.assertEqual(tasks[1]['answer'], '@')
        result = run_one(type('Args', (), dict(timeout=5)), tasks[1])
        self.assertEqual(result['failure'], 'invalid_annotation')
        self.assertEqual(result['api_calls'], 0)
        self.assertFalse(result['correct'])
        self.assertEqual(summarize([result])['strict_macro_accuracy'], 0)

    def test_mlvu_directory(self):
        for name, task in MLVU_FILES.items():
            folder = self.base / task
            folder.mkdir()
            (folder / 'video.mp4').touch()
            record = dict(video='video.mp4', question='Test?', candidates=['Y','N'], answer='Y')
            (self.base / name).write_text(json.dumps([record]))
        (self.base / '8_sub_scene.json').write_text('ignored')
        tasks = dataset(self.base, self.base)
        self.assertEqual(len(tasks), 7)
        self.assertEqual(tasks[0]['video'], 'plotQA/video.mp4')
        self.assertEqual(len({t['id'] for t in tasks}), 7)

    @unittest.skipUnless(os.getenv('VR_SCORERS'), 'requires benchmark/prepare.sh')
    def test_reference_and_pareto(self):
        root = Path(os.environ['VR_SCORERS'])
        for name, scorer in [('longvideobench', root/'lmms_eval/tasks'), ('mlvu', root/'choice_bench.py')]:
            rows = [dict(id=str(i), labels='ABCD', task_type=k, duration='short', answer='B',
                         output='B' if i else 'A', correct=bool(i), failure=None, elapsed_s=1)
                    for i, k in enumerate(MLVU_FILES.values())]
            rows.append(dict(rows[0], id='extra'))
            meta = dict(benchmark=name, dataset=name, ids=[r['id'] for r in rows])
            (self.base / 'run.json').write_text(json.dumps(meta))
            (self.base / 'results.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
            report = reference_score(self.base, scorer, meta)
            self.assertAlmostEqual(report['official_accuracy'], 6/7 if name == 'mlvu' else 6/8)
            (self.base / 'official.json').write_text(json.dumps(report))
            self.assertEqual(compare([self.base], ['elapsed_s'], True)['pareto'], [str(self.base)])


if __name__ == '__main__':
    unittest.main()
