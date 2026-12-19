"""One local input and one selected moving-picture stream per worker.

This layer intentionally imports no algorithm, numerical library or codec binding.
"""
from fractions import Fraction
from hashlib import file_digest, sha256
import json
from math import isfinite
from pathlib import Path
import shutil
import subprocess
from time import monotonic

CLOCK_LIMIT = 32 << 20


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def wire(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def digest(value):
    return sha256(wire(value)).hexdigest()


def identity(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def primary(probe, path):
    # V excludes attached pictures, cover art and thumbnails. Do not use stream
    # index zero or silently choose between competing moving-picture tracks.
    entries = ('format=format_name,duration,size:stream=index,width,height,codec_name,pix_fmt,'
               'field_order,time_base,nb_frames,start_pts,duration_ts,r_frame_rate:'
               'stream_disposition=default,attached_pic,timed_thumbnails,still_image:stream_side_data=rotation')
    doc = json.loads(subprocess.check_output([probe,'-v','error','-protocol_whitelist','file',
        '-select_streams','V','-show_entries',entries,'-of','json',path],
        timeout=15, stderr=subprocess.DEVNULL))
    streams = [s for s in doc['streams'] if not any(s.get('disposition',{}).get(k)
               for k in ('attached_pic','timed_thumbnails','still_image'))]
    candidates = streams if len(streams)==1 else [s for s in streams if s['disposition']['default']]
    require(len(candidates)==1, 'missing or ambiguous main video')
    s, = candidates
    require(type(s['index']) is int and 0 <= s['index'] <= 65535 and
            0 < Fraction(s['time_base']) and s['width']>0 and s['height']>0 and
            not any(d.get('rotation') for d in s.get('side_data_list',[])), 'unsupported video')
    return s, doc['format']


class Source:
    def __init__(self, job):
        self.path = Path(job['path']).resolve(strict=True)
        self.sha, self.task = job['sha'], job['id']
        self.probe = Path(shutil.which('ffprobe')).resolve(strict=True)
        self.revision = self.stat()
        self.probe_version = identity(self.probe)
        self.events = []
        self.binding = None
        self.closed = False
        start = monotonic()
        self.header,self.container = primary(self.probe,self.path)
        self.index = self.header['index']
        self.guard()
        self.events.append(dict(kind='primary',stream=self.index,wall=monotonic()-start))

    def stat(self):
        return identity(self.path)

    def guard(self, *, content=False):
        require(not self.closed and self.revision==self.stat() and
                self.probe_version==identity(self.probe), 'source or reader changed')
        if content:
            with self.path.open('rb') as f:
                require(file_digest(f,'sha256').hexdigest()==self.sha and self.stat()==self.revision,
                        'source hash changed')

    def probe_clock(self):
        """Read rows incrementally, never retain the raw probe or an FFprobe JSON tree."""
        self.guard()
        s = self.header
        start = monotonic()
        cmd = [self.probe,'-v','error','-protocol_whitelist','file','-select_streams',str(self.index),
               '-show_frames','-show_entries','frame=stream_index,key_frame,pts,pts_time,'
               'duration_time,pkt_duration_time,width,height:frame_side_data=', '-of','compact',self.path]
        clock,keys = [],[]
        last = -1
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                while line := proc.stdout.readline(4097):
                    require(len(line)<=4096 and line.endswith(b'\n'), 'frame metadata boundary')
                    if not line.strip() or line.startswith(b'side_data|'):
                        continue
                    parts=line.decode('ascii').strip().split('|')
                    require(parts.pop(0)=='frame' and len(clock)<150000, 'unexpected frame extent')
                    fields=dict(p.split('=',1) for p in parts if '=' in p)
                    i=len(clock)
                    pts=int(fields['pts'])
                    seconds=float(fields['pts_time'])
                    duration=float(fields.get('duration_time') or fields.get('pkt_duration_time') or 0)
                    require(int(fields['stream_index'])==self.index and fields['key_frame'] in ('0','1')
                            and (int(fields['width']),int(fields['height']))==(s['width'],s['height'])
                            and abs(pts)<2**53 and isfinite(seconds) and isfinite(duration)
                            and duration>=0 and (not clock or (pts>clock[-1]['pts']
                            and seconds>clock[-1]['seconds'])), 'invalid frame address')
                    if fields['key_frame']=='1':
                        last=i
                    keys.append(last)
                    clock.append(dict(frame=i,pts=pts,seconds=seconds,duration=duration))
                require(proc.wait()==0 and last>=0 and clock[-1]['duration']>0,'incomplete source clock')
            finally:
                if proc.poll() is None:
                    proc.kill()
        meta=dict(width=s['width'],height=s['height'],time_base=s['time_base'],sha256=self.sha,
                  start=clock[0]['seconds'],end=clock[-1]['seconds']+clock[-1]['duration'],
                  source_frame_count=len(clock))
        self.events.append(dict(kind='unified_ffprobe',frames=len(clock),wall=monotonic()-start))
        self.admit(meta,clock,tuple(keys))

    def admit(self,meta,clock,keys):
        require(self.binding is None and meta['sha256']==self.sha and len(clock)==len(keys),
                'foreign or duplicate clock')
        self.guard(content=True)
        self.meta,self.clock,self.key=meta,clock,keys
        payload=wire([meta,clock])
        require(len(payload)<=CLOCK_LIMIT,'source clock too large')
        self.binding=sha256(payload).hexdigest()

    def use(self,path,grant):
        require(Path(path)==self.path and grant.task==self.task and grant.authorized
                and grant.source==self.sha and grant.epoch==1 and
                self.binding==digest([self.meta,self.clock]), 'stale clock lease')
        self.guard(content=True)
        return self.meta,self.clock

    def publish(self,profile):
        return dict(meta=self.meta,stream=self.index,clock=self.binding,keys=digest(self.key),
                    profile=profile,events=self.events,rows=[
                        [v['pts'],v['seconds'],self.key[i],v['duration']] for i,v in enumerate(self.clock)])

    def close(self):
        self.closed=True
        self.meta=self.clock=self.key=None
