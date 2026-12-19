"""Cold four-original stdio comparison, measured outside each actual plugin."""
import argparse
import base64
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
import re
import resource
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread, Event
import time

import psutil

NOW = time.monotonic
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'shared-04'))
from validate04 import sample, cost


def inputs():
    from originals05 import manifest
    return {name:{arm:case['fields']|r for arm,r in case['arms'].items()}
            for name,case in manifest().items()}


def source(row):
    p=Path(os.environ['MEDIA'])/(row['sample']+'.mp4')
    with p.open('rb') as stream:
        assert file_digest(stream,'sha256').hexdigest()==row['source_sha256']
    return p.resolve()


class Plugin:
    def __init__(self, folder, plugin, media, mode):
        cfg=dict(cacheDir=str(folder/'cache'),pythonPath=sys.executable,guide=False,
                 compactEvidence=False,evidenweftPath=os.environ['Q5_EW'])
        if mode!='rc4':
            cfg.update(sharedExecution=dict(profile='B',diagnostics=True,
                                            evidenWeft=os.environ['Q5_EW']))
        config=folder/'config.json'
        config.write_text(json.dumps(cfg))
        self.seq=0
        self.log=folder/'events'
        self.peaks=dict(rss=0,pss=0,disk=0,samples=0)
        self.done=Event()
        env=dict(os.environ,TMPDIR=str(folder),EVIDENWEFT_PATH=os.environ['Q5_EW'])
        self.before=cost()
        with self.log.open('wb') as err:
            self.p=subprocess.Popen(['node',plugin/'mcp_stdio.js',config,media],env=env,
                stdout=subprocess.PIPE,stdin=subprocess.PIPE,stderr=err,cwd=folder)
        self.watch=Thread(target=sample,args=(self.p.pid,folder,self.done,self.peaks),daemon=True)
        self.watch.start()

    def rpc(self,method,**params):
        self.seq+=1
        self.p.stdin.write(json.dumps(dict(jsonrpc='2.0',method=method,id=self.seq,params=params)).encode()+b'\n')
        self.p.stdin.flush()
        v=json.loads(self.p.stdout.readline())
        assert v['id']==self.seq
        return v['result']

    def tool(self,name,**args):
        v=self.rpc('tools/call',name=name,arguments=args)
        if v.get('isError'):
            raise RuntimeError(name+': '+v['content'][0]['text'][:120])
        return v['content']

    def stop(self):
        self.p.stdin.close()
        try:
            assert self.p.wait(timeout=12)==0
        finally:
            self.done.set()
            self.watch.join()
        return {k:v-self.before[k] for k,v in cost().items()}


def run(row,mode):
    path=source(row)
    plugin=Path(os.environ[{'rc4':'RC','04':'S04','05':'S05'}[mode]]).resolve()
    with TemporaryDirectory() as folder:
        root=Path(folder)
        c=Plugin(root,plugin,path.parent,mode)
        start=c.before['wall']
        stage='initialize'
        r=dict(sample=row['sample'],sha256=row['source_sha256'],mode=mode,cpu_set=sorted(os.sched_getaffinity(0)))
        try:
            v=c.rpc('initialize',protocolVersion='2025-11-25')
            assert v['serverInfo']['version']==('0.7.0-rc.4' if mode=='rc4' else '0.6.0')
            names={t['name'] for t in c.rpc('tools/list')['tools']}
            assert ('frame_addresses' in names)==(mode!='rc4')
            r['ready']=NOW()-start
            stage='video_open'
            opened=c.tool(stage,path=str(path))[0]['text']
            r['opened']=NOW()-start
            if mode!='rc4':
                v=json.loads(opened)
                assert v['video_sha256']==row['source_sha256'] and not v['reused_index']
                r.update(clock=v['clock'],stream=v.get('stream',0),frames=v['source_frames'])
            stage='observation_goal'
            c.tool(stage,goal='Inspect four native frames across the original video.')
            stage='source_resample'
            blocks=c.tool(stage,start=0,end=float(row['duration_s']),count=4,
                          reason='Verify the four original frames at source resolution.',allow_duplicates=True)
            r['answered']=NOW()-start
            lead,*images=blocks
            fields=re.findall(r'pts=(-?\d+) source_frame=(\d+)',lead['text'])
            assert len(fields)==len(images)==4,lead['text'][:230]
            r['images']=[]
            for (pts,i),b in zip(fields,images,strict=True):
                body=base64.b64decode(b['data'],validate=True)
                assert body[:8]==b'\x89PNG\r\n\x1a\n'
                assert struct.unpack('>II',body[16:24])==(int(row['width']),int(row['height']))
                r['images'].append([int(pts),int(i),len(body),sha256(body).hexdigest()])
            r.update(ok=True,csv_bytes=sum(img[2] for img in r['images'])==int(row['image_bytes']))
        except Exception as exc:
            print(row['sample'],mode,stage,str(exc)[:240],file=sys.stderr,flush=True)
            r.update(ok=False,failed=stage)
        finally:
            r.update(cost=c.stop(),peaks=c.peaks)
        if mode!='rc4' and r['ok']:
            trace=[json.loads(x) for x in c.log.read_text().splitlines() if x.startswith('{')]
            r['events']=trace[0]['events']
            assert not list(root.glob('visureach-*'))
        return r


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['04','rc4','05'])
    parser.add_argument('ids',nargs='+')
    args=parser.parse_args()
    rows=inputs()
    for name in args.ids:
        result=run(rows[name]['VisuReach rc.4'],args.mode)
        print(json.dumps(result,separators=(',',':')),flush=True)
