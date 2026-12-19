"""Exploratory paired rerun at the largest Shared-05 wall delta to rc.4.

Two fresh plugin processes start together on disjoint CPU sets. Swap CPU sets
in the second trial. Never substitute these measurements into the main cohort.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from threading import Barrier

from compare05 import HERE


def trial(barrier,cpus,mode,name):
    barrier.wait()
    raw=subprocess.check_output(['taskset','-c',cpus,sys.executable,'-B',HERE/'compare05.py',mode,name])
    value=json.loads(raw)
    assert value['ok']
    return value


if __name__=='__main__':
    folder=Path(sys.argv[1])
    rows={m:{v['sample']:v for v in map(json.loads,(folder/(m+'.jsonl')).read_text().splitlines())}
          for m in ('rc4','04','05')}
    ids=[name for name,item in rows['04'].items() if item['ok']]
    name=max(sorted(ids),key=lambda n:rows['05'][n]['cost']['wall']-rows['rc4'][n]['cost']['wall'])
    with ThreadPoolExecutor(2) as pool:
        for cpus in [('1-4','5-8'),('5-8','1-4')]:
            barrier=Barrier(2)
            jobs=[pool.submit(trial,barrier,mask,mode,name) for mask,mode in zip(cpus,['04','05'])]
            for job in jobs:
                data=job.result()
                assert data['clock']==rows['05'][name]['clock'] and data['images']==rows['rc4'][name]['images']
                print(json.dumps(data,separators=(',',':')),flush=True)
