"""Balanced task queues. Each original keeps its CPU for all cold arms."""
import os
import json
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from compare05 import inputs, HERE


def schedules(rows):
    lanes = [[] for _ in range(8)]
    seconds = [0.0]*8
    for name in sorted(rows,key=lambda s: -float(rows[s]['VisuReach rc.4']['cpu_s'])):
        i = min(range(8),key=lambda j:seconds[j])
        lanes[i].append(name)
        seconds[i] += float(rows[name]['VisuReach rc.4']['cpu_s'])
    return lanes


def lane(cpu,names,destination,phase):
    first,second=('rc4','04') if cpu%2 else ('04','rc4')
    schedule=[(first,names),(second,names[::-1])] if phase=='control' else [('05',names[::2]+names[1::2][::-1])]
    for mode,ids in schedule:
        file = destination/f'{mode}-{cpu}.jsonl'
        with file.open('xb') as out:
            subprocess.run(['taskset','-c',str(cpu),sys.executable,'-B',HERE/'compare05.py',mode,*ids],
                           stdout=out,check=True)


if __name__=='__main__':
    phase=sys.argv[1]
    assert phase in ('control','candidate')
    dest=Path(sys.argv[2]).resolve()
    dest.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        jobs=[pool.submit(lane,i,names,dest,phase) for i,names in enumerate(schedules(inputs()),1)]
        for job in jobs:
            job.result()
