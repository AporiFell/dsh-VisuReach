"""Black-box native seek acceptance through the real stdio tools (offline)."""
import base64
from hashlib import sha256
from pathlib import Path
import os
import re
import sys
from unittest.mock import patch
import subprocess
from tempfile import TemporaryDirectory

from compare05 import HERE
from controls04 import job, trace


def fixture(root, gop, vfr=False):
    path = root/f'control-{gop}.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=duration=22',
                    '-f','lavfi','-i','testsrc2=s=320x180:r=24:d=22',
                    '-map','0:a','-map','1:v','-c:a','aac','-c:v','libx264',
                    '-g',str(gop),'-keyint_min',str(gop),'-sc_threshold','0','-bf','3',
                    '-vf',"select='not(eq(mod(n,7),3))'" if vfr else 'null',
                    '-fps_mode','passthrough',path],check=True)
    return path


def open_video(c, path):
    info = c.open(path)
    assert info['stream'] == 1 and info['source_frames'] > 440
    c.tool('observation_goal',goal='Inspect movement near the end and verify native pixels.')
    return info


def events(c):
    return [e for r in trace(c) for e in r['events'] if e['kind']=='native_seek']


def original(c, ids):
    a = c.text('frame_addresses',ordinals=ids)
    lead,*images = c.tool('delivery_request',pts=a['pts'],reason='Inspect precise moving frames.')
    assert [int(v) for v in re.findall(r'source_frame=(\d+)',lead['text'])] == ids
    proofs = re.findall(r'evidence_id=(\S+)',lead['text'])
    assert len(proofs)==len(ids)==len(images)
    receipt = c.text('claim_verify',evidence_ids=proofs)
    assert receipt['source_integrity']=='verified'
    assert receipt['semantic_support']=='requires_independent_review'
    assert [(item['frame']['pts'],item['frame']['stream']) for item in receipt['items']]==[
        (p,1) for p in a['pts']]
    assert all(item['original_sha256']==item['redecoded_sha256'] for item in receipt['items'])
    return [sha256(base64.b64decode(b['data'],validate=True)).hexdigest() for b in images]


def corrupt_second_window(c):
    # The wrapper is the operator's FFmpeg meter, not plugin code. Preserve
    # all PNGs and damage only the second raw-pixel receipt.
    binary = c.root/'ffmpeg'
    meter = c.root/'real-ffmpeg'
    binary.rename(meter)
    binary.write_text(f'''#!{sys.executable}
import os,re,subprocess,sys
from pathlib import Path
real={str(meter)!r}
if "framehash" in sys.argv and Path.cwd().name=="1":
    report=subprocess.check_output([real,*sys.argv[1:]])
    sys.stdout.buffer.write(re.sub(rb"[a-f0-9]{{64}}",b"0"*64,report))
else:
    os.execv(real,[real,*sys.argv[1:]])
''')
    binary.chmod(0o700)


def run(root):
    fixture_cfr = fixture(root,24)
    vfr = fixture(root,16,True)
    long_gop = fixture(root,500)
    ids = [431,311]
    with job(root,'D1') as c:
        open_video(c,vfr)
        expected = original(c,ids)
        assert not events(c)
    with job(root,'B') as c:
        info = open_video(c,vfr)
        assert original(c,ids)==expected
        e, = events(c)
        assert e['reject'] is None and e['windows']==2
        for k in ['decoded','packets','png_decoded','png_packets']:
            cap = k.replace('decoded','frame').replace('packets','packet')+'_cap'
            assert 0 < e[k] <= e[cap]
        assert original(c,ids)==expected and len(events(c))==1
        assert original(c,[431,393])[0]==expected[0]
        assert events(c)[-1]['requested']==1 and events(c)[-1]['reject'] is None
        lead,*images = c.tool('source_resample',start=0,end=info['duration_seconds'],count=4,
                              reason='Verify sparse first and last native frames.')
        proof = c.text('claim_verify',evidence_ids=re.findall(r'evidence_id=(\S+)',lead['text']))
        assert len(images)==4 and proof['source_integrity']=='verified'
        assert len(events(c))==3 and events(c)[-1]['reject'] is None
        assert [r['stage'] for r in trace(c)]==['open','native','native','native']
        assert (c.root/'launches').read_text().splitlines().count('clock')==1
    with job(root,'B') as c:
        open_video(c,vfr)
        corrupt_second_window(c)
        assert original(c,ids)==expected
        assert events(c)[0]['reject']=='native_pixels'
        # One sequential batch was required, plus both independent claim decodes.
        assert (c.root/'launches').read_text().splitlines().count('png')==5
    # The B media path still has to work without PyAV or an analysis runtime.
    modules = root/'no-av'
    modules.mkdir()
    (modules/'av.py').write_text("raise ImportError('simulated missing PyAV')\n")
    env = str(modules)+os.pathsep+os.environ.get('PYTHONPATH','')
    with patch.dict(os.environ,PYTHONPATH=env), job(root,'B') as c:
        open_video(c,vfr)
        assert original(c,ids)==expected and events(c)[0]['reject']=='decoder'
    with job(root,'B') as c:
        open_video(c,long_gop)
        original(c,[429])
        assert events(c)[0]['reject']=='limits'
    for profile in ('F','G'):
        with job(root,profile) as c:
            info = open_video(c, fixture_cfr)
            assert info['profile']==profile
            original(c,ids)
            assert events(c)[0]['reject'] is None
            # The same session must still support bounded analysis and reuse.
            a,b = c.text('frame_addresses',ordinals=[381,390])['pts']
            args = dict(operation='R0',lo=a,hi=b,limit=1)
            first = c.text('observe',**args)
            again = c.text('observe',**args)
            assert again['whole_result_sha256']==first['whole_result_sha256']
            assert again['accounting']['new']==0
    print('PASS native seek, cache, resample, VFR, stream 1, corrupt receipt, limits, D1/B/F/G, analysis')


if __name__ == '__main__':
    with TemporaryDirectory() as directory:
        root = Path(directory)
        run(root)
