"""Independently hash the complete rc.4 clock for each Shared-04 rejection."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from compare05 import Plugin, source, inputs


def clock_rc4(row):
    path = source(row)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        client = Plugin(root,Path(os.environ['RC']),path.parent,'rc4')
        try:
            client.rpc('initialize',protocolVersion='2025-11-25')
            client.rpc('tools/list')
            client.tool('video_open',path=str(path))
            target, = (root/'cache').rglob('clock.json')
            payload = json.loads(target.read_bytes())
            meta, clock = payload['stream'],payload['clock']
            assert meta['sha256']==row['source_sha256'] and len(clock)==meta['source_frame_count']
            assert all(r['frame']==i for i,r in enumerate(clock))
            wire = json.dumps([meta,clock],separators=(',',':'),allow_nan=False).encode()
            result = dict(sample=row['sample'],sha256=meta['sha256'],frames=len(clock),
                          clock=sha256(wire).hexdigest(),time_base=meta['time_base'])
        finally:
            client.stop()
        return result


if __name__=='__main__':
    for name,arms in sorted(inputs().items()):
        if arms['Shared-04 B']['ok']=='False':
            print(json.dumps(clock_rc4(arms['VisuReach rc.4'])),flush=True)
