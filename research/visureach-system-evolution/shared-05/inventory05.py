"""Independent inventory using all video streams, including covers."""
import json
import subprocess
from compare05 import inputs, source


def inventory(row):
    path = source(row)
    fields = ('stream=index,width,height,time_base,nb_frames,start_pts,duration_ts,codec_name:'
              'stream_disposition=attached_pic,default')
    return json.loads(subprocess.check_output([
        'ffprobe','-v','error','-select_streams','v','-show_entries',fields,'-of','json',path
    ]))['streams']


if __name__=='__main__':
    print(json.dumps({k:inventory(a['VisuReach rc.4']) for k,a in inputs().items()},sort_keys=True,indent=2))
