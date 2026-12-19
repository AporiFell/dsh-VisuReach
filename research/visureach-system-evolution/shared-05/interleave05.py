"""Sensitivity check for phase order. All selections use the original CSV only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

from schedule05 import HERE, schedules, inputs


def schedule():
    rows=inputs()
    for cpu,names in enumerate(schedules(rows),1):
        eligible=[n for n in names if rows[n]['Shared-04 B']['ok']=='True']
        chosen=eligible[len(eligible)//2]
        modes=['rc4','04','05']
        k=(cpu-1)%3
        order=modes[k:]+modes[:k]
        if cpu%2==0:
            order.reverse()
        yield cpu,chosen,order+order[::-1]


def run(folder,cpu,name,order):
    with (folder/f'{cpu}.jsonl').open('xb') as out:
        for mode in order:
            subprocess.run(['taskset','-c',str(cpu),sys.executable,'-B',HERE/'compare05.py',mode,name],
                           stdout=out,check=True)


if __name__=='__main__':
    folder=Path(sys.argv[1])
    folder.mkdir()
    with ThreadPoolExecutor(8) as pool:
        jobs=[pool.submit(run,folder,*plan) for plan in schedule()]
        for job in jobs:
            job.result()
