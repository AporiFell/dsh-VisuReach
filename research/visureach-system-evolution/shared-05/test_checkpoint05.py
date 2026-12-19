"""Ensure that the semantic gates still fail when a receipt is altered."""
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from checkpoint05 import HERE, reconcile, read


class CheckpointTests(unittest.TestCase):
    def test_measured_receipts(self):
        self.assertEqual(reconcile(HERE/'results'),json.loads((HERE/'CHECKPOINT.json').read_bytes()))

    def test_mutations(self):
        cases = [
            ('05',lambda a: a[0]['images'][0].__setitem__(0,1+a[0]['images'][0][0])),
            ('05',lambda a: a[0]['images'].reverse()),
            ('05',lambda a: a[0]['images'][1].__setitem__(3,'0'*64)),
            ('05',lambda a: next(r for r in a if r['sample']=='LVB04').update(stream=0)),
            ('repair',lambda a: a[0].update(clock='0'*64)),
            ('multi',lambda a: a[0]['steps'][1]['answer'][-1].update(new=1)),
            ('multi',lambda a: a[0]['steps'][6]['answer'][-1].update(edges=7)),
            ('long',lambda a: next(e for e in a[0]['events'] if e['kind']=='bounded').update(decoded=10**9)),
            ('long',lambda a: a[0]['proof'].update(integrity='mismatch')),
            ('scope',lambda a: a[0]['plugin'].update(exclusion_is_local=False)),
            ('lifecycle',lambda a: a[0].update(remaining_workers=1)),
        ]
        for i,(name,mutate) in enumerate(cases):
            with self.subTest(name=name,i=i), TemporaryDirectory() as tmp:
                folder=copytree(HERE/'results',Path(tmp)/'replay')
                path=folder/(name+('.json' if name in ('scope','lifecycle') else '.jsonl'))
                rows=read(path)
                mutate(rows)
                path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
                # Run reconciliation before comparing with the sealed file digests.
                with self.assertRaises(AssertionError):
                    reconcile(folder)


if __name__=='__main__':
    unittest.main()
