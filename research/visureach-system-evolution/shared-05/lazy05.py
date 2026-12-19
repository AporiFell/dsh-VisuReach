"""Fail an actual numerical import to test the open/observe boundary."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from compare05 import HERE
from controls04 import fixture, job


def check(root):
    video = root/'source.mp4'
    fixture(video,'libx264')
    modules = root/'modules'
    modules.mkdir()
    marker = root/'loaded'
    (modules/'cv2.py').write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).touch()\nraise ImportError('intentional test fault')\n")
    env = str(modules) + os.pathsep + os.environ.get('PYTHONPATH','')
    for profile in ('B','D1','F','G'):
        marker.unlink(missing_ok=True)
        with patch.dict(os.environ,PYTHONPATH=env),job(root,profile) as client:
            if profile in ('B','D1'):
                info=client.open(video)
                client.tool('observation_goal',goal='Independently check the authorized native pair.')
                pts=client.text('frame_addresses',ordinals=[60,72])['pts']
                proof,_=client.proof(pts,info)
                assert proof['integrity']=='verified' and not marker.exists()
                client.tool('observe',operation='R0',lo=pts[0],hi=pts[1],bad=True)
                stage='observe'
            else:
                client.tool('video_open',path=str(video),bad=True)
                stage='video_open'
            assert marker.exists()
            client.tool('frame_addresses',ordinals=[0],bad=True)
            assert not list(client.root.glob('visureach-*'))
            print(json.dumps(dict(profile=profile,failed_at=stage,closed=True,
                                  proof_before_import=stage=='observe')),flush=True)


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        check(Path(folder))
