"""Separate diagnostic. Sample process lifetimes, without intercepting the decoder."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

import psutil

from compare05 import Plugin, NOW, inputs, source


def watch(pid, done, spans):
    proc = psutil.Process(pid)
    while not done.is_set():
        for child in proc.children(recursive=True):
            try:
                args = child.cmdline()
                if not args:
                    continue
                if Path(args[0]).name == 'ffprobe':
                    label = 'frames' if '-show_frames' in args else 'header'
                elif 'runtime_identity' in args or 'bind_source' in args:
                    label = 'runtime_identity' if 'runtime_identity' in args else 'bind_source'
                elif any(s.endswith('/service.py') for s in args):
                    label = 'worker'
                else:
                    continue
                now = NOW()
                spans.setdefault((child.pid,label),[now,now])[1] = now
            except (OSError,psutil.Error):
                pass
        done.wait(.006)


def probe(name, path, mode):
    plugin = Path(os.environ[{'rc4':'RC','04':'S04','05':'S05'}[mode]]).resolve()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        c = Plugin(folder,plugin,path.parent,mode)
        before = c.before['wall']
        spans, done = {}, Event()
        timer = Thread(target=watch,args=(c.p.pid,done,spans))
        timer.start()
        try:
            c.rpc('initialize',protocolVersion='2025-11-25')
            c.rpc('tools/list')
            ready = NOW()-before
            v = c.tool('video_open',path=str(path))[0]['text']
            opened = NOW()-before
            done.set()
            timer.join()
            times = []
            answers = []
            if mode!='rc4':
                assert not json.loads(v)['reused_index']
                c.tool('observation_goal',goal='Inspect and repeat a local comparison.')
                a = json.loads(c.tool('frame_addresses',ordinals=[60,72])[0]['text'])
                for i in range(2):
                    t = NOW()
                    value = json.loads(c.tool('observe',operation='R0',lo=a['pts'][0],
                                        hi=a['pts'][1],limit=1)[0]['text'])
                    times.append(NOW()-t)
                    answers.append(value['whole_result_sha256'])
                    assert (value['accounting']['new']==0)==(i==1)
                assert answers[0]==answers[1]
                c.tool('video_close')
        finally:
            done.set()
            timer.join()
            cost = c.stop()
        events = [e['kind'] for line in c.log.read_text().splitlines() if line.startswith('{')
                  for e in json.loads(line).get('events',[])]
        if mode=='05':
            assert events.count('analysis_initialized')==1
        return dict(sample=name,mode=mode,ready=ready,opened=opened,
                    sampled_spans=[[label,start-before,end-before] for (_,label),(start,end) in spans.items()],
                    r0=times,answers=answers,events=events,cost=cost,peaks=c.peaks)


if __name__=='__main__':
    rows = inputs()
    for name in ('LVB01','MME05','MLVU05'):
        path = source(rows[name]['VisuReach rc.4'])
        reference = None
        for mode in ('rc4','04','05','05','04','rc4'):
            data = probe(name,path,mode)
            if mode!='rc4':
                if reference:
                    assert data['answers']==reference
                reference = data['answers']
            print(json.dumps(data,separators=(',',':')),flush=True)
