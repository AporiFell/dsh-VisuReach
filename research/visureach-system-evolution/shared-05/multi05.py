"""Real multi-round measurements with separate D1 controls and native verification."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from compare05 import inputs,source
from validate04 import Client,NOW

CASES={'MLVU01':['B','D1','F'],'LVB04':['F','B'],'MME13':['D1','B']}


def transcript(sample,profile,path):
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        client=Client(root,path.parent,profile,plugin=Path(os.environ['S05']))
        t0=client.before['wall']
        try:
            meta=client.open(path)
            n=meta['source_frames']
            opened=NOW()-t0
            client.tool('observation_goal',goal='Independently verify two originals and compare measurements.')
            addr=client.text('frame_addresses',ordinals=[60,72])
            assert addr['stream']==meta['stream']==(1 if sample=='LVB04' else 0)
            proof,ids=client.proof(addr['pts'],meta)
            verified=NOW()-t0
            middle=n//2
            steps=[]
            for op,i,j in [('R0',60,72),('R0',60,72),('R0',58,83),('R3',60,66),('R4',60,66),
                           ('amr',58,83),('dacf',0,n-1),('R0',middle,middle+13),
                           ('R0',middle,middle+13),('R0',n//3,n//3+13),('R0',n-23,n-10)]:
                t=NOW()
                a=client.text('frame_addresses',ordinals=[i,j])
                assert a['stream']==meta['stream']
                lo,hi=a['pts']
                v=client.text('observe',operation=op,lo=lo,hi=hi,limit=1)
                assert (v['status'],v['outside'],v['evidence'])==('COMPUTED','NOT_COMPUTED','NOT_OBSERVED')
                if op=='dacf':
                    assert v['total']==v['accounting']['edges']==n-1
                steps.append(dict(answer=[op,lo,hi,v['whole_result_sha256'],v['accounting']],
                                  elapsed=NOW()-t0,wall=NOW()-t))
            for j in (1,8):
                assert steps[j]['answer'][:4]==steps[j-1]['answer'][:4]
                assert steps[j]['answer'][-1]['new']==0
            assert steps[2]['answer'][-1]['reused']>0 and steps[2]['answer'][-1]['new']>0
            receipt=client.text('claim_verify',evidence_ids=ids)
            assert all(v['integrity']=='verified' and v['frame']['stream']==meta['stream']
                       for v in receipt['items'])
            assert client.text('video_close')['closed']
        finally:
            usage=client.stop()
        logs=[json.loads(line) for line in client.events.read_text().splitlines() if line.startswith('{')]
        events=[e for log in logs for e in log['events']]
        assert sum(e['kind']=='analysis_initialized' for e in events)==int(profile in ('D1','B'))
        assert sum(e['kind']=='unified_ffprobe' for e in events)==int(meta['profile']=='D1' or profile=='B')
        assert len([e for e in events if e['kind'] in ('seals','fused')])==1
        assert not list(root.glob('visureach-*'))
        return dict(sample=sample,profile=profile,actual=meta['profile'],frames=n,stream=meta['stream'],
                    clock=meta['clock'],keys=logs[0]['keys'],source=meta['video_sha256'],proof=proof,
                    opened=opened,verified=verified,steps=steps,events=events,
                    counters=logs[-1]['counters'],cost=usage,peaks=client.peaks)


def semantic(row):
    scan,=[e for e in row['events'] if e['kind'] in ('seals','fused')]
    return [row['clock'],row['keys'],row['proof'],scan['bgr'],[s['answer'] for s in row['steps']]]


if __name__=='__main__':
    rows=inputs()
    for sample in sys.argv[1:] or CASES:
        ref=None
        for profile in CASES[sample]:
            data=transcript(sample,profile,source(rows[sample]['VisuReach rc.4']))
            print(json.dumps(data,separators=(',',':')),flush=True)
            value=semantic(data)
            if ref is not None:
                assert value==ref
            ref=value
