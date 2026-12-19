"""Per-interpreter FFmpeg addressing for the frozen EW and native indexer code."""
from fractions import Fraction
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

from source05 import require


def bind_catalogue(resumable, index, header, container, path, rows, time_base):
    """Bind both catalogue consumers to the already authenticated stream and rows."""
    original=resumable.Popen
    def decode(args,*a,**kw):
        require(args[0]=='ffmpeg' and Path(args[args.index('-i')+1])==path,'foreign video')
        pos=args.index('-map')+1
        require(args[pos]=='0:v:0','unexpected native map')
        args=list(args)
        args[pos]=f'0:{index}'
        return original(args,*a,**kw)
    def describe(video):
        require(Path(video)==path,'foreign probe')
        rate=header.get('r_frame_rate','0/1')
        return dict(duration_s=round(float(container.get('duration',0)),6),
                    width=header['width'],height=header['height'],
                    fps=float(Fraction(rate)) if rate!='0/0' else 0.0,
                    codec=header['codec_name'],size_bytes=path.stat().st_size)
    def exact(args):
        import json
        require(args[0]=='ffprobe' and '-show_frames' in args and Path(args[-1])==path,
                'unexpected clock request')
        return json.dumps(dict(streams=[dict(time_base=time_base)],frames=[
            dict(pts=pts,pts_time=f'{seconds:.6f}',duration_time=f'{duration:.6f}')
            for pts,seconds,duration in rows()]))
    resumable.command=exact
    resumable.common=SimpleNamespace(**(vars(resumable.common)|dict(probe_video=describe)))
    resumable.Popen=decode


def bind_decoders(source):
    # These modules are loaded by a dedicated worker for a single source, never
    # by the parent plugin or another task. Do not change subprocess globally.
    import access03
    import resumable
    from evidenweft_runtime import clock
    from shared import clone

    def popen(args,*a,**kw):
        require(Path(args[args.index('-i')+1])==source.path,'foreign EW video')
        mapped=[arg.replace('0:v:0',f'0:{source.index}') if arg=='0:v:0'
                or arg.startswith('[0:v:0]') else arg for arg in args]
        require(mapped!=args,'missing explicit EW stream')
        return subprocess.Popen(mapped,*a,**kw)

    original=clock._read_rasters
    clock._read_rasters=clone(original,subprocess=SimpleNamespace(Popen=popen,PIPE=subprocess.PIPE))
    bind_catalogue(resumable,source.index,source.header,source.container,source.path,
                   lambda:((r['pts'],r['seconds'],r['duration']) for r in source.clock),
                   source.header['time_base'])
    os.environ['VISUREACH_BOUND_STREAM']=str(source.index)
    access03.WORKER=Path(__file__).with_name('seek05.py')
