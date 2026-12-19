"""Reconcile the public receipts offline, with no decoder or external checkout."""
import argparse
import json
from math import ceil
from pathlib import Path
import re
from statistics import median

from originals05 import manifest, seal, CSV_PIN

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PLUGIN = ROOT/'video_observer_offline060'
PIN = 'a686d623de8a4ca8e0f33d637156703ff232adef'
MODES = ('rc4','04','05')
REPAIRED = {'MLVU01','MLVU02','MLVU03','MLVU04','LVB04'}
MIB = 1<<20


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def check_cold(folder, cases):
    inventory = json.loads((folder/'streams.json').read_text())
    assert set(inventory)==set(cases)
    trials = {}
    for mode in MODES:
        records = read(folder/f'{mode}.jsonl')
        trials[mode] = {v['sample']:v for v in records}
        assert len(records)==60 and set(trials[mode])==set(cases)
        for row in records:
            name = row['sample']
            fields = cases[name]['fields']
            assert row['mode']==mode and row['sha256']==fields['source_sha256']
            assert row['cost']['wall']>row['ready']>0 and row['cost']['cpu']>0
            assert row['peaks']['rss']>=row['peaks']['pss']>0
            assert row['ok']==(mode!='04' or name not in REPAIRED)
            assert row['cpu_set']==trials['rc4'][name]['cpu_set'] and len(row['cpu_set'])==1
            if not row['ok']:
                assert row['failed']=='video_open' and 'images' not in row
                continue
            assert row['ready']<row['opened']<row['answered']<=row['cost']['wall']
            assert len(row['images'])==4 and row['images']==trials['rc4'][name]['images']
            for pts,index,size,png in row['images']:
                assert type(pts) is int and type(index) is int and size>0
                assert re.fullmatch('[a-f0-9]{64}',png)
            archive = cases[name]['arms']['VisuReach rc.4']
            assert row['csv_bytes']==(sum(x[2] for x in row['images'])==int(archive['image_bytes']))
            if mode=='rc4':
                continue
            tracks = inventory[name]
            moving, = [s for s in tracks if not s['disposition']['attached_pic']]
            assert len(tracks)==1+int(name.startswith('MLVU') and name in REPAIRED)
            assert row['stream']==moving['index']==int(name=='LVB04')
            assert (moving['width'],moving['height'])==(int(fields['width']),int(fields['height']))
            assert row['frames']==int(moving.get('nb_frames',row['frames']))
            assert all(0<=im[1]<row['frames'] for im in row['images'])
            assert [im[1] for im in row['images']][::3]==[0,row['frames']-1]
            assert re.fullmatch('[a-f0-9]{64}',row['clock'])
            assert sum(e['kind']=='unified_ffprobe' for e in row['events'])==1
            if mode=='05':
                assert [e['kind'] for e in row['events']]==['primary','unified_ffprobe']
                assert row['events'][0]['stream']==row['stream']
                assert row['events'][1]['frames']==row['frames']
                if name not in REPAIRED:
                    for field in ('clock','frames','stream'):
                        assert row[field]==trials['04'][name][field], (name,field)
    repaired = read(folder/'repair.jsonl')
    assert [r['sample'] for r in repaired]==sorted(REPAIRED)
    for r in repaired:
        name = r['sample']
        assert all(r[k]==trials['05'][name][k] for k in ('sha256','frames','clock'))
        assert r['time_base']==inventory[name][0]['time_base']
    return trials


def verify_seek(row):
    seeks = [e for e in row['events'] if e['kind']=='bounded']
    for event in seeks:
        assert event['reject'] is None
        for key, cap in [('decoded','frames'),('packets','packets')]:
            assert 0 < event[key] <= event['cap'][cap]
    return [e['decoded'] for e in seeks]


def answers(row):
    return [s['answer'] for s in row['steps']]


def scan(row):
    event, = [e for e in row['events'] if e['kind'] in ('seals','fused')]
    return event['bgr']


def check_multi(folder, cold):
    rows = read(folder/'multi.jsonl')
    plan = {'MLVU01':['B','D1','F'],'LVB04':['F','B'],'MME13':['D1','B']}
    assert [(r['sample'],r['profile']) for r in rows]==[(n,p) for n in plan for p in plan[n]]
    seen, seeks = {}, []
    joint = read(HERE.parent/'shared-04/results/joint.jsonl')
    for r in rows:
        name = r['sample']
        ref = cold[name]
        assert r['source']==ref['sha256'] and r['stream']==ref['stream']
        assert r['clock']==ref['clock'] and r['frames']==ref['frames']
        fallback = name=='LVB04' and r['profile']=='F'
        assert r['actual']==('D1' if fallback else r['profile'])
        assert sum(e['kind']=='fusion_fallback' for e in r['events'])==int(fallback)
        assert r['proof']['integrity']=='verified' and r['proof']['semantic']=='requires_independent_review'
        a = answers(r)
        assert len(a)==11 and a[6][0]=='dacf' and a[6][-1]['edges']==r['frames']-1
        for i in (1,8):
            assert a[i][:4]==a[i-1][:4] and a[i][-1]['new']==0 and a[i][-1]['reused']>0
        assert a[2][-1]['new']>0 and a[2][-1]['reused']>0
        semantic = (a,scan(r),r['keys'],r['proof'])
        assert seen.setdefault(name,semantic)==semantic
        if name=='MME13':
            old, = [v for v in joint if v['case']=='381']
            assert (old['proof'],old['keys'],scan(old))==(r['proof'],r['keys'],scan(r))
            assert answers(old)[:8]==a[:8] and answers(old)[-1][:4]==a[-1][:4]
        seeks.extend(verify_seek(r))
    assert seeks
    long = read(folder/'long.jsonl')
    assert [r['profile'] for r in long]==['B','F']
    for r in long:
        old, = [v for v in joint if v['case']=='644' and v['profile']==r['profile']]
        assert r['open']['video_sha256']==cold['MME14']['sha256']
        assert r['open']['source_frames']==76185 and r['open']['stream']==0
        assert r['open']['clock']==old['open']['clock']==cold['MME14']['clock']
        assert (r['keys'],scan(r),r['proof'],answers(r))==(old['keys'],scan(old),old['proof'],answers(old))
        assert len(r['steps'])==12 and r['steps'][6]['total']==76184
        d=r['decode']
        assert d['clock']==int(r['profile']=='B') and d['seek']==verify_seek(r) and d['seek']
        assert d['total']==sum(sum(d[k]) for k in ('analysis','seek','png'))
        seeks.extend(d['seek'])
    return dict(tasks=len(rows)+len(long),observations=sum(len(r['steps']) for r in rows+long),
                seeks=len(seeks),seek_frames=sum(seeks),originals_verified=2*(len(rows)+len(long)))


def check_tail(folder, rows):
    sample=max(sorted(set(rows['05'])-REPAIRED),
               key=lambda n:rows['05'][n]['cost']['wall']-rows['rc4'][n]['cost']['wall'])
    data=read(folder/'tail.jsonl')
    assert [r['mode'] for r in data]==['04','05','04','05']
    left,right=list(range(1,5)),list(range(5,9))
    assert [r['cpu_set'] for r in data]==[left,right,right,left]
    for r in data:
        assert r['ok'] and r['sample']==sample
        assert all(r[k]==rows['05'][sample][k] for k in ('clock','sha256','frames','stream','images'))
    return dict(sample=sample,measurements=len(data))


def check_interleaved(folder, cold):
    rows=read(folder/'interleave.jsonl')
    assert len(rows)==48
    names=('MME12','MLVU20','MLVU07','MLVU18','MME10','LVB13','MLVU05','MLVU13')
    for cpu,name in enumerate(names,1):
        group=[r for r in rows if r['sample']==name]
        k=(cpu-1)%3
        order=MODES[k:]+MODES[:k]
        if cpu%2==0:
            order=order[::-1]
        assert tuple(r['mode'] for r in group)==order+order[::-1]
        for r in group:
            assert r['ok'] and r['cpu_set']==[cpu]==cold[name]['cpu_set']
            assert r['sha256']==cold[name]['sha256'] and r['images']==cold[name]['images']
            if r['mode']!='rc4':
                assert r['clock']==cold[name]['clock']
    summaries = {}
    for mode in MODES:
        subset = {i:r for i,r in enumerate(rows) if r['mode']==mode}
        summaries[mode] = summary(subset,subset.keys())
    return summaries


def check_reverse(folder, cold):
    rows = read(folder/'reverse.jsonl')
    assert len(rows)==18
    for name in ('LVB01','MME05','MLVU01'):
        group = [r for r in rows if r['sample']==name]
        assert [r['mode'] for r in group]==['05','04','rc4','rc4','04','05']
        for r in group:
            assert r['sha256']==cold[name]['sha256'] and r['cpu_set']==[1,2,3,4,5]
            if name=='MLVU01' and r['mode']=='04':
                assert not r['ok'] and r['failed']=='video_open'
            else:
                assert r['ok'] and r['images']==cold[name]['images']
    return len(rows)


def check_extras(folder):
    lazy = read(folder/'lazy.jsonl')
    assert lazy==[dict(profile=m,failed_at='observe' if m in ('B','D1') else 'video_open',
                       closed=True,proof_before_import=m in ('B','D1')) for m in ('B','D1','F','G')]
    layout = read(folder/'layout.jsonl')
    assert layout[:2]==[dict(case=n,rejected=True) for n in ('ambiguous','cover-only')]
    assert [(r['case'],r['mode'],r['stream']) for r in layout[2:]]==[
        ('moving','D1',0),('embedded','F',1),('chosen','B',1),('chosen','F',1)]
    for r in layout[2:]:
        assert r['independent'] and r['post_catalogue']
        assert r['bgr']==layout[2]['bgr'] and r['originals']==layout[2]['originals']
    controls = {r['test']:r for r in read(folder/'controls.jsonl')}
    assert len(controls)==9 and all(controls[k]['reference_equal'] for k in ('cfr','vfr','offset','other'))
    assert controls['deadline']['clean'] and controls['revision']['closed']
    assert controls['seek_rejected']['walk_equal'] and controls['packet_drift']['compatibility_equal']
    assert controls['native']['catalogue_wave_equal'] and controls['native']['promotion_reprobes']==0
    assert controls['native']['goal_isolation'] and controls['native']['source_isolation']
    life = json.loads((folder/'lifecycle.json').read_text())
    assert life.pop('remaining_workers')==0 and life['concurrent_sessions']==2 and all(life.values())
    scope = json.loads((folder/'scope.json').read_text())
    assert sum(scope['contracts'].values())==48 and all(scope['plugin'].values())
    assert scope['catalogue']['same_path_exact'] and scope['catalogue']['relocated_equal_except_path']
    vfr = read(folder/'fallback.jsonl')
    assert len(vfr)==4
    for f,d in (vfr[:2],vfr[2:]):
        assert f['open']['clock']==d['open']['clock'] and f['proof']==d['proof']
        assert answers(f)==answers(d)
    assert vfr[2]['open']['profile']=='D1' and any(e['kind']=='fusion_fallback' for e in vfr[2]['events'])
    timings = read(folder/'init.jsonl')
    assert len(timings)==18
    for name in ('LVB01','MME05','MLVU05'):
        group = [r for r in timings if r['sample']==name]
        assert [r['mode'] for r in group]==['rc4','04','05','05','04','rc4']
        assert len({h for r in group for h in r['answers']})==1
        for r in group:
            assert r['events'].count('analysis_initialized')==int(r['mode']=='05')
            assert len(r['answers'])==len(r['r0'])==(0 if r['mode']=='rc4' else 2)
            assert sum(label=='frames' for label,_,_ in r['sampled_spans'])==1
    return dict(layout=len(layout),import_faults=len(lazy),controls=len(controls),scope_contracts=48,
                lifecycle=True,vfr=len(vfr),init=len(timings))


def metrics(row):
    return dict(ready=row['ready'],opened=row['opened'],open_call=row['opened']-row['ready'],
                delivery=row['answered']-row['opened'],answered=row['answered'],**row['cost'],
                **{k+'_MiB':row['peaks'][k]/MIB for k in ('rss','pss','disk')})


def summary(rows, names):
    data = [metrics(rows[n]) for n in sorted(names)]
    result = {}
    for key in data[0]:
        series = sorted(d[key] for d in data)
        values = dict(median=median(series),p95=series[ceil(.95*len(series))-1],max=max(series))
        if not key.endswith('_MiB'):
            values['sum']=sum(series)
        result[key]={k:round(v,6) for k,v in values.items()}
    return result


def paired(rows, mode, names):
    pairs = {n:(metrics(rows['05'][n]),metrics(rows[mode][n])) for n in sorted(names)}
    def delta(key):
        ratios = {n:a[key]/b[key] for n,(a,b) in pairs.items()}
        return dict(change_pct=round(100*(sum(a[key] for a,b in pairs.values())/
                    sum(b[key] for a,b in pairs.values())-1),3),
                    faster=sum(r<1 for r in ratios.values()),slower_over_5pct=[
                    n for n,v in ratios.items() if v>1.05],median_ratio=round(median(ratios.values()),5))
    return {k:delta(k) for k in ('opened','answered','wall','cpu','rss_MiB','pss_MiB')}


def reconcile(folder):
    cases = manifest()
    names = set(cases)
    assert {n for n,x in cases.items() if x['arms']['Shared-04 B']['ok']=='False'}==REPAIRED
    pins = json.loads((PLUGIN/'python/shared04/runtime.json').read_bytes())
    assert all(seal(ROOT/name)==h for name,h in pins.items())
    rows = check_cold(folder,cases)
    kept = names-REPAIRED
    results = dict(product=PIN,shared04='b82e8f651df7fe3b456a064e623807f571833916',
                   rc4='0199b3f23847a7d263353f0034f9a7e7a5f9cb33',csv_sha256=CSV_PIN,
                   qcsf_6='PARTIAL',semantic_qa='not_evaluated',archival_request='unknown',
                   original_sha256_count=len(names),native_png_equal_rc4=4*len(names),
                   full_clock_equal_shared04=len(kept),full_clock_equal_rc4_repaired=len(REPAIRED),
                   repaired=sorted(REPAIRED),
                   success={m:sum(r['ok'] for r in rows[m].values()) for m in MODES},
                   source_frames=sum(r['frames'] for r in rows['05'].values()),
                   matches_archive_byte_total=sum(r['csv_bytes'] for r in rows['05'].values()),
                   checks=check_extras(folder),multi=check_multi(folder,rows['05']),
                   reverse=check_reverse(folder,rows['05']),
                   interleaved8=check_interleaved(folder,rows['05']),tail_check=check_tail(folder,rows))
    for cohort, subset, arms in [('all60',names,['rc4','05']),('common55',kept,MODES)]:
        results[cohort] = {m:summary(rows[m],subset) for m in arms}
        results[cohort]['vs'] = {m:paired(rows,m,subset) for m in arms if m!='05'}
    results['receipts'] = {p.name:seal(p) for p in sorted(folder.glob('*.json*'))}
    results['inputs'] = {str(p.relative_to(ROOT)):seal(p) for p in [
        HERE/'cases.json',HERE.parent/'shared-04/results/joint.jsonl',PLUGIN/'python/shared04/runtime.json',
        PLUGIN/'integration.js',PLUGIN/'index.js',PLUGIN/'shared_execution.js',PLUGIN/'python/index_video.py']}
    return results


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('checks required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--results',type=Path,default=HERE/'results')
    parser.add_argument('--emit',action='store_true')
    args=parser.parse_args()
    data=reconcile(args.results)
    if args.emit:
        print(json.dumps(data,sort_keys=True,indent=2))
    else:
        assert data==json.loads((HERE/'CHECKPOINT.json').read_bytes())
        print('Shared-05 receipts verified',data['success'],data['multi'])
