"""No credentials, external API traffic or paid model needed."""
import argparse
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmark.__main__ import execute
from benchmark.client import chat, Failure
from benchmark.data import dataset, prediction
from benchmark.official import official
from benchmark.session import solve
from benchmark.report import compare, frontier, read_results, summarize


def stream(*deltas, finish='stop', usage=True):
    events = [{'choices': [{'delta': d}]} for d in deltas]
    events.append({'choices': [{'finish_reason': finish, 'delta': {}}]})
    if usage:
        events.append(dict(choices=[], usage=dict(prompt_tokens=11, completion_tokens=3, total_tokens=14)))
    return BytesIO((''.join('data: ' + json.dumps(e) + '\n\n' for e in events) + 'data: [DONE]\n\n').encode())


def args(folder):
    return argparse.Namespace(config=Path(os.getenv('VR_TEST_CONFIG', '/workspace/visureach.json')),
        media=Path(os.getenv('VR_TEST_MEDIA', '/workspace/media')), condition='B', mode='vision',
        model='fake', key_env='QA_API_KEY', endpoint='https://fake.invalid/chat/completions',
        max_calls=3, max_tokens=500, timeout=40, resume=False, out=folder / 'out')


class QA(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.args = args(self.base)
        self.questions = self.base / 'q.json'
        self.questions.write_text(json.dumps([dict(video_id='001', videoID='smoke', duration='short', questions=[
            dict(question_id=str(i), question='Which color moves?', options=['A. red', 'B. blue'],
                 answer='B') for i in (1, 2)])]))

    def test_data(self):
        (self.base / 'smoke.mp4').touch()
        tasks = dataset(self.questions, self.base)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0]['choices'], ['A. red', 'B. blue'])
        self.assertEqual(prediction(' B\n', 'AB'), 'B')
        for s in ('A or B', '', 'C', 'Answer: A'):
            self.assertIsNone(prediction(s, 'AB'))
        self.questions.write_text(self.questions.read_text().replace('"2"', '"1"'))
        with self.assertRaises(ValueError):
            dataset(self.questions, self.base)

    @patch('benchmark.session.chat')
    def test_failed_submission(self, chat):
        def rpc(method, **kwargs):
            if method == 'tools/list':
                return dict(tools=[dict(name=name, description='', inputSchema={})
                                   for name in ('source_resample', 'delivery_request')])
            if kwargs['name'] == 'source_resample':
                return dict(content=[dict(type='text', text='1. 0s pts=0 source_frame=0 evidence_id=ev-test'),
                                     dict(type='image', data='YWJj')])
            return dict(content=[dict(type='text', text='Video bound:' if kwargs['name'] == 'video_open'
                                      else 'Goal: test')])

        call = dict(id='test', function=dict(name='source_resample', arguments='{}'))
        chat.side_effect = [dict(tool_calls=[call]), Failure('incomplete_stream')]
        row = dict(host_calls=0, calls=[], tool_errors=0, returned_frames=0, image_inputs=0)
        with self.assertRaises(Failure):
            solve(rpc, self.args, Path('test'), dict(question='test', choices=[]), row, 0)
        self.assertEqual(row['returned_frames'], 1)
        self.assertFalse(row['calls'][0]['accepted'])
        self.assertEqual(row['image_inputs'], 0)

    @unittest.skipUnless(os.getenv('VR_TEST_SCORER'), 'requires pinned official evaluator')
    def test_official(self):
        videos = []
        with (self.base / 'results.jsonl').open('w') as f:
            for i in range(300):
                questions = []
                for j, response in enumerate(['The answer is A', 'B', '']):
                    key = f'{i}-{j}'
                    questions.append(dict(question_id=key, task_type='Counting Problem',
                                          answer='A', response=response))
                    print(json.dumps(dict(id=key, answer='A', output=response)), file=f)
                videos.append(dict(video_id=str(i), duration='short', domain='Knowledge',
                                   sub_category='Humanity & History', questions=questions))
        (self.base / 'video_mme.json').write_text(json.dumps(videos))
        score = official(self.base, Path(os.environ['VR_TEST_SCORER']))
        self.assertEqual(score['official_accuracy'], .5)
        self.assertEqual(score['coverage'], 2/3)
        self.assertEqual(score['official_correct_over_all'], 1/3)
        self.assertIn('Overall:  50.0%', (self.base / 'official.txt').read_text())

    def test_scores(self):
        rows = [dict(correct=True, failure=None, total_tokens=4),
                dict(correct=False, failure='timeout', total_tokens=None)]
        report = summarize(rows)
        self.assertEqual(report['accuracy'], .5)
        self.assertEqual(report['failure_rate'], .5)
        self.assertEqual(report['metrics']['total_tokens']['count'], 1)
        self.assertEqual(frontier({'a': [.5, 2, 3], 'b': [.6, 2, 3],
                                   'c': [.4, 1, 2], 'd': [.6, 2, 3]}), ['b', 'c', 'd'])

    @patch.dict(os.environ, QA_API_KEY='dummy')
    @patch('urllib.request.build_opener')
    def test_incomplete(self, opener):
        opener.return_value.open.return_value = BytesIO(b'data: {"choices":[]}\n')
        with self.assertRaisesRegex(Failure, 'incomplete_stream'):
            chat(self.args, [], [], dict(turns=[]), 0)

    @unittest.skipUnless(os.getenv('VR_TEST_CONFIG'), 'requires configured VisuReach and smoke.mp4')
    @patch.dict(os.environ, QA_API_KEY='dummy')
    @patch('urllib.request.build_opener')
    def test_real_mcp(self, opener):
        tasks = dataset(self.questions, self.args.media)
        requests = []

        def respond(request, **kwargs):
            payload = json.loads(request.data)
            requests.append(payload)
            self.assertNotIn('answer": "B"', str(request.data))
            if len(requests) == 1:
                return stream({'role': 'assistant'}, {'reasoning_content': 'inspect'},
                    {'tool_calls': [dict(index=0, id='abc', function=dict(
                        name='source_resample', arguments='{"start":0,'))]},
                    {'tool_calls': [dict(index=0, function=dict(
                        arguments='"end":2,"count":2,"reason":"check color movement"}'))]},
                    finish='tool_calls')
            if len(requests) == 2:
                content = payload['messages'][-1]['content']
                self.assertEqual(len(content), 3)
                self.assertTrue(content[1]['image_url']['url'].startswith('data:image/png;base64,iVBOR'))
                return stream({'content': 'B'})
            return stream({'content': 'unclear'}, usage=False)

        opener.return_value.open.side_effect = respond
        with redirect_stdout(StringIO()):
            execute(self.args, tasks)
            self.args.resume = True
            execute(self.args, tasks)
        self.assertEqual(len(requests), 3)
        mme = json.loads((self.args.out / 'video_mme.json').read_text())
        self.assertEqual([q['response'] for q in mme[0]['questions']], ['B', 'unclear'])
        good, bad = read_results(self.args.out)
        self.assertTrue(good['correct'])
        self.assertEqual(good['total_tokens'], 28)
        self.assertEqual(good['tool_calls'], 1)
        self.assertEqual(good['host_calls'], 2)
        self.assertEqual(good['observed_frames'], 2)
        self.assertEqual(good['unique_frames'], 2)
        self.assertGreater(good['peak_pss_mib'], 0)
        self.assertGreater(good['cpu_s'], 0)
        self.assertGreater(good['first_response_s'], good['api_ttft_s'])
        self.assertEqual(bad['failure'], 'invalid_answer')
        self.assertIsNone(bad['total_tokens'])
        self.assertFalse(compare([self.args.out], ['total_tokens'])['pareto'])
        self.assertTrue(compare([self.args.out], ['elapsed_s'])['pareto'])


if __name__ == '__main__':
    unittest.main()
