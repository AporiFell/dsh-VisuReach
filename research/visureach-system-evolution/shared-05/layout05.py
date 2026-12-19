"""Additional layout checks through the packaged stdio service, separate from the 60 videos."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from compare05 import HERE
from controls04 import fixture,job,trace


def ffmpeg(*args):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin',*args])


def fixtures(root):
    main=root/'moving.mp4'
    fixture(main,'libx264')
    audio=root/'audio.m4a'
    ffmpeg('-f','lavfi','-i','sine=duration=4','-c:a','aac',audio)
    thumb=root/'thumb.png'
    ffmpeg('-f','lavfi','-i','color=red:size=80x60','-frames:v','1',thumb)
    ffmpeg('-i',audio,'-i',thumb,'-map','0:a','-map','1:v','-c','copy',
           '-disposition:v:0','attached_pic',root/'cover-only.mp4')
    ffmpeg('-i',audio,'-i',main,'-i',thumb,'-map','0:a','-map','1:v','-map','2:v','-c','copy',
           '-disposition:v:1','attached_pic',root/'embedded.mp4')
    decoy=root/'decoy.mp4'
    ffmpeg('-f','lavfi','-i','color=blue:size=800x450:rate=12:duration=4','-c:v','libx264',decoy)
    for label,flag in [('chosen','0'),('ambiguous','default')]:
        ffmpeg('-i',decoy,'-i',main,'-map','0:v','-map','1:v','-c','copy',
               '-disposition:v:0',flag,'-disposition:v:1','default',root/(label+'.mp4'))
    return main


def check(root):
    main=fixtures(root)
    expected=[]
    for i in (60,72):
        png=ffmpeg('-noautorotate','-i',main,'-map','0:0','-vf',f'select=eq(n\\,{i}),format=rgb24',
                   '-frames:v','1','-f','image2pipe','-vcodec','png','-')
        expected.append(sha256(png).hexdigest())
    for case in ('ambiguous','cover-only'):
        with job(root,'B') as c:
            path=root/(case+'.mp4')
            streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v',
                '-show_entries','stream=index:stream_disposition=attached_pic,default','-of','json',path]))['streams']
            if case=='ambiguous':
                assert sum(v['disposition']['default'] for v in streams)==2
            else:
                assert len(streams)==1 and streams[0]['disposition']['attached_pic']
            c.tool('video_open',path=str(path),bad=True)
            c.tool('frame_addresses',ordinals=[0],bad=True)
            print(json.dumps(dict(case=case,rejected=True)),flush=True)
    reference=None
    for case,mode,idx in [('moving','D1',0),('embedded','F',1),('chosen','B',1),('chosen','F',1)]:
        with job(root,mode) as c:
            v=c.open(root/(case+'.mp4'))
            assert (v['stream'],v['source_frames'],v['width'],v['height'],v['profile'])==(idx,96,640,360,mode)
            c.tool('observation_goal',goal='Check the authorized main stream, including native pixels.')
            addr=c.text('frame_addresses',ordinals=[60,72])
            assert addr['stream']==idx
            proof,ids=c.proof(addr['pts'],v)
            assert proof['originals']==expected
            scan=c.text('observe',operation='dacf',lo=v['first'],hi=v['last'],limit=1)
            assert scan['total']==95
            measured=c.text('observe',operation='R0',lo=addr['pts'][0],hi=addr['pts'][1],limit=1)
            assert measured['accounting']['new']>0
            logs=trace(c)
            events=[e for line in logs for e in line['events']]
            seals,=[e['bgr'] for e in events if e['kind'] in ('seals','fused')]
            if reference is None:
                reference=seals
            assert reference==seals
            if mode=='F':
                assert any(e['kind']=='bounded' and not e['reject'] for e in events)
            c.tool('catalog_search')
            c.tool('wave_query')
            verified=c.text('claim_verify',evidence_ids=ids)
            assert len(verified['items'])==2 and all(i['frame']['stream']==idx and
                i['integrity']=='verified' for i in verified['items'])
            assert (c.root/'launches').read_text().splitlines().count('clock')==int(mode!='F')
            print(json.dumps(dict(case=case,mode=mode,stream=idx,bgr=seals,originals=expected,
                                  independent=True,post_catalogue=True)),flush=True)


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
