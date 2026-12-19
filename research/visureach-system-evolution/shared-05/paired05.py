"""One row per source. Preserve the failure and the cost of any rejected open."""
import csv
from pathlib import Path
import sys
from checkpoint05 import HERE, MODES, check_cold, manifest, metrics


def project(folder, stream):
    cases = manifest()
    rows = check_cold(folder,cases)
    writer = None
    for n,x in sorted(cases.items()):
        v = rows['05'][n]
        result = dict(sample=n,dataset=x['fields']['dataset'],source_sha256=v['sha256'],
                      duration_s=x['fields']['duration_s'],stream=v['stream'],frames=v['frames'],
                      cpu=v['cpu_set'][0],png_equal_rc4=True)
        for mode in MODES:
            item = rows[mode][n]
            result[mode+'_status']='ok' if item['ok'] else item['failed']+'_failed'
            values = metrics(item) if item['ok'] else dict(ready=item['ready'],**item['cost'],
                **{k+'_MiB':item['peaks'][k]/(1<<20) for k in ('rss','pss','disk')})
            for k in metrics(v):
                result[mode+'_'+k]=round(values[k],6) if k in values else ''
            if mode!='05':
                for key in ('wall','cpu'):
                    result['05_vs_'+mode+'_'+key+'_pct']=round(100*(v['cost'][key]/item['cost'][key]-1),3) if item['ok'] else ''
        if writer is None:
            writer=csv.DictWriter(stream,fieldnames=result.keys(),lineterminator='\n')
            writer.writeheader()
        writer.writerow(result)


if __name__=='__main__':
    project(Path(sys.argv[1]) if sys.argv[1:] else HERE/'results',sys.stdout)
