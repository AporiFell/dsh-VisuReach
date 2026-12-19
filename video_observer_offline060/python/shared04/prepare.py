"""One job, one source. Validate fresh decoder output without any per-video registry."""
from contextlib import contextmanager, ExitStack
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from queue import SimpleQueue, Empty
import subprocess
from threading import Thread, Timer
import time

import session
from adaptive import seal
from closure import digest, wire
from fused03 import Fused, Incoming, Capture, messages
from stream05 import bind_decoders
from media02 import Media, REL_HASH, CLOCK_LIMIT
from planner import require
from shared import clone


def header(source):
    s=source.header
    require('mp4' in source.container['format_name'].split(',') and
            s['codec_name']=='h264' and s['pix_fmt']=='yuv420p' and
            s['field_order']=='progressive', 'compatibility stream')
    n=int(s['nb_frames'])
    require(0<n<=150000 and 0<s['width']<=8192 and 0<s['height']<=8192 and
            type(s['start_pts']) is int and valid_ticks(s['duration_ts']), 'header')
    return s,n


def valid_ticks(value):
    return type(value) is int and 0 < value < 2**53


def check_packets(path, stream, clock, keys):
    """The stream-copy output is in packet order, not presentation order."""
    seen_base = False
    expected = {row['pts']: i for i, row in enumerate(clock)}
    require(len(expected) == len(clock) == len(keys), 'ambiguous display address')
    base = float(Fraction(stream['time_base']))
    with path.open(encoding='ascii') as f:
        for line in f:
            if line.startswith('#tb '):
                require(not seen_base and line.strip() == '#tb 0: '+stream['time_base'], 'packet base')
                seen_base = True
            if line.startswith('#'):
                continue
            fields = [v.strip() for v in line.split(',')]
            require(seen_base and len(fields) in (6,7) and fields[0] == '0', 'packet layout')
            pts, duration = int(fields[2]), int(fields[3])
            i = expected.pop(pts)
            flags = 1 if len(fields) == 6 else int(fields[6].removeprefix('F='), 16)
            require(flags in (0,1) and bool(flags) == (keys[i] == i) and int(fields[4]) > 0
                    and valid_ticks(duration) and clock[i]['duration'] ==
                    float(f'{duration*base:.6f}'), 'packet and picture differ')
    require(not expected and keys[0] == 0 and clock[0]['pts'] == stream['start_pts']
            and float(f'{(stream["start_pts"]+stream["duration_ts"]-clock[-1]["pts"])*base:.6f}')
            == clock[-1]['duration'], 'incomplete presentation span')


class FirstUse(Fused):
    """Only the parser and capture buffers are inherited. No certificate admission."""

    def prepare_scan(self, source):
        from evidenweft_runtime import indexing as ix
        from evidenweft_runtime import relations as rel
        self.source = source
        start = time.monotonic()
        self.guard(content=True)
        require(source.path == self.path and source.sha == self.grant.source and seal(rel.__file__) == REL_HASH
                and seal(ix.__file__) ==
                'd88ea3eab37c8a7c419eba559ed52accb59304cdb46bdea9db765405ae796fac',
                'unreviewed analysis runtime')
        try:
            self.fresh(ix)
        except (ValueError, KeyError, TypeError, Empty, ArithmeticError, OSError,
                subprocess.SubprocessError) as exc:
            # No partially scanned state may be leased to D1.
            self.hashes.clear()
            self.gray.clear()
            self.scan = self.raw = self.clock = self.meta = self.key = None
            self.guard(content=True)
            self.events.append(dict(kind='fusion_fallback', reason=type(exc).__name__,
                                    wall=time.monotonic()-start))
            source.probe_clock()
            return
        self.guard(content=True)
        self.events.append(dict(kind='fused', frames=len(self.clock), keys=digest(self.key),
            bgr=sha256(b''.join(self.hashes)).hexdigest(), gray_bytes=self.gray.n,
            wall=time.monotonic()-start, packet_clock_checked=True))
        source.admit(self.meta, self.clock, self.key)

    def fresh(self, ix):
        s, n = header(self.source)
        size = (320, max(8, round(s['height']*320/s['width'])))
        require(size[1] <= 720, 'portrait size')
        # The second map copies compressed packets, with no second decoder or input.
        # Cwd is an empty per-job directory owned by the plugin.
        packets = Path('packets.crc')
        cmd = [str(self.decoder), '-v','info','-nostats','-nostdin','-xerror',
               '-protocol_whitelist','file','-threads','1','-filter_threads','1',
               '-noautorotate','-copyts','-i',str(self.path),'-map',f'0:{self.source.index}',
               '-vf',f'showinfo=checksum=0,scale=320:{size[1]},format=bgr24',
               '-fps_mode','passthrough','-threads:v','1','-f','rawvideo','-',
               '-map',f'0:{self.source.index}','-c:v','copy','-f','framecrc',str(packets)]
        capture, queue = Capture(self.gray), SimpleQueue()
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            drain = Thread(target=messages, args=(proc.stderr, queue, n), daemon=True)
            drain.start()
            timer = Timer(360, proc.kill)
            timer.start()
            try:
                incoming = Incoming(self, s, n, size, proc.stdout, queue)
                scan = clone(ix.low_level_scan, raster_stream=incoming.rasters,
                             cv2=capture)(self.path, s, incoming)
                require(proc.wait(timeout=10) == 0, 'decoder failure')
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                drain.join()
        clock = incoming[:]
        require(len(clock) == capture.seen == scan['raster_count'] == len(self.hashes) == n and
                scan['frames'] == clock and len(scan['edges']) == n-1 and
                all(e['source_indices'] == [i,i+1] and
                    e['pts'] == [clock[i]['pts'],clock[i+1]['pts']]
                    for i,e in enumerate(scan['edges'])), 'incomplete raster or edge stream')
        check_packets(packets, s, clock, incoming.keys)
        packets.unlink()
        meta = dict(width=s['width'],height=s['height'],time_base=s['time_base'],
                    sha256=self.grant.source,start=clock[0]['seconds'],
                    end=clock[-1]['seconds']+clock[-1]['duration'],source_frame_count=n)
        require(len(wire(clock)) <= CLOCK_LIMIT, 'clock extent')
        self.meta, self.clock, self.key, self.scan = meta, clock, tuple(incoming.keys), scan


@contextmanager
def task_context(source, grant, authorize, mode, runtime):
    require(mode in ('D1','B','F','G'), 'profile')
    hashes = []
    with ExitStack() as stack:
        args=source.path,grant,authorize
        media = (FirstUse(*args, hashes, 96 if mode == 'G' else 0)
                 if mode in ('F','G') else Media(*args))
        stack.callback(media.close)
        stack.callback(hashes.clear)
        media.events=source.events
        bind_decoders(source)
        if mode in ('F','G'):
            media.prepare_scan(source)
            if media.scan is None:
                mode='D1'
        media.clock,media.meta,media.key=source.clock,source.meta,source.key
        task = session.Session(*args, media, runtime, source, hashes, mode)
        stack.callback(task.close)
        task.guard()
        yield task,media,mode
