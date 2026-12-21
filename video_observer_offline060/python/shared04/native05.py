"""Bounded native reads. The caller owns the unpublished single/batch staging paths."""
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import os
import re
import struct
import subprocess
import sys

from source05 import digest, require, wire

# The two passes share a deadline. The PNG encoder gets bounded decoder drain
# slack per window, in addition to the existing analysis window limits.
DEADLINE = 8.0
DRAIN = 24


def witness(source, ids, windows, event, deadline):
    """Same isolated decoder and packet/PTS/key checks as the analysis reader."""
    limit = sum(len(w[2]) for w in windows)
    spec = dict(native=True, source=str(source.path), windows=windows,
                shape=[source.meta['width'], source.meta['height']],
                tb=source.meta['time_base'], frames=limit, packets=limit+DRAIN*len(windows))
    event.update(windows=len(windows), frame_cap=limit, packet_cap=spec['packets'],
                 png_frame_cap=limit+DRAIN*len(windows), png_packet_cap=limit+2*DRAIN*len(windows))
    result = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('seek05.py'))],
        input=wire(spec), capture_output=True, check=True, timeout=deadline-monotonic(),
        env=dict(os.environ, VISUREACH_BOUND_STREAM=str(source.index)))
    reply = json.loads(result.stdout)
    event.update(decoded=reply['decoded'], packets=reply['packets'])
    require(not reply['error'], reply['error'])
    require(reply['order'] == [[i, source.clock[i]['pts']] for i in ids]
            and len(ids) <= reply['decoded'] <= limit and 0 < reply['packets'] <= spec['packets']
            and len(reply['pixels']) == len(ids), 'witness')
    return dict(zip(ids, reply['pixels'], strict=True))


def encode(source, window, pixels, folder, event, deadline):
    """Produce the existing FFmpeg PNG and a raw SHA-256 from the same decoded frame."""
    _, hint, rows, ids = window
    stream, tb = source.index, source.meta['time_base']
    width, height = source.meta['width'], source.meta['height']
    pts = [source.clock[i]['pts'] for i in ids]
    # -ss is only a landing hint. Match exact presentation ticks, including on VFR.
    at = Fraction(tb)*hint*1000000
    require(at >= 0, 'negative_seek')
    micros = -(-at.numerator // at.denominator)
    select = '+'.join(f'eq(pts\\,{p})' for p in pts)
    graph = (f'[0:{stream}]trim=end_frame={len(rows)},select={select},split[raw][pic];'
             '[pic]format=rgb24[png]')
    folder.mkdir()
    n = str(len(ids))
    cmd = [os.environ['VISUREACH_NATIVE_FFMPEG'], '-nostdin', '-nostats', '-v', 'verbose', '-xerror', '-protocol_whitelist', 'file',
           '-threads', '1', '-err_detect', 'explode', '-ss', f'{micros}us', '-seek_timestamp', '1',
           '-noaccurate_seek', '-copyts', '-noautorotate', '-i', str(source.path),
           '-filter_complex', graph, '-map', '[raw]', '-fps_mode', 'passthrough',
           '-enc_time_base', 'filter', '-threads', '1', '-c:v', 'rawvideo', '-frames:v', n,
           '-hash', 'sha256', '-f', 'framehash', '-', '-map', '[png]', '-fps_mode', 'passthrough',
           '-start_number', '0', '-frames:v', n, '%d.png']
    run = subprocess.run(cmd, cwd=folder, capture_output=True, check=True, timeout=deadline-monotonic())
    stats = re.findall(rb'Input stream #0:%d \(video\): (\d+) packets read .*?; (\d+) frames decoded; (\d+) decode errors' % stream, run.stderr)
    require(len(stats) == 1, 'decoder_stats')
    packets, decoded, errors = map(int, stats[0])
    event['png_decoded'] += decoded
    event['png_packets'] += packets
    require(not errors and len(ids) <= decoded <= len(rows)+DRAIN
            and 0 < packets <= len(rows)+2*DRAIN, 'png_cap')
    lines = run.stdout.decode('ascii').splitlines()
    require('#tb 0: '+tb in lines and f'#dimensions 0: {width}x{height}' in lines
            and '#hash: SHA256' in lines, 'png_clock')
    records = [line.split(',') for line in lines if not line.startswith('#')]
    require(len(records) == len(ids) == len(list(folder.glob('*.png'))), 'png_count')
    paths = []
    for j, (i, fields) in enumerate(zip(ids, records, strict=True)):
        require(len(fields) == 6 and int(fields[0]) == 0 and int(fields[2]) == pts[j]
                and int(fields[4]) == width*height*3//2 and fields[5].strip() == pixels[i],
                'native_pixels')
        path = folder/f'{j}.png'
        with path.open('rb') as f:
            require(f.read(24) == b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'+struct.pack('>II', width, height),
                    'png_shape')
        paths.append(path)
    return paths


def deliver(source, request):
    ids, target = request['ids'], Path(request['target'])
    require(request['clock'] == source.binding == digest([source.meta, source.clock])
            and request['keys'] == digest(source.key) and request['stream'] == source.index
            and 1 <= len(ids) <= 96 and ids == sorted(set(ids))
            and all(type(i) is int and 0 <= i < len(source.clock) for i in ids)
            and request['pts'] == [source.clock[i]['pts'] for i in ids], 'stale native request')
    require(target.parent.resolve(strict=True).is_relative_to(Path.cwd())
            and (target.name == '%d.png' if len(ids) > 1 else re.fullmatch(r'[0-9a-f-]+\.png', target.name)),
            'invalid private staging path')
    start = monotonic()
    event = dict(kind='native_seek', requested=len(ids), stream=source.index, reject=None,
                 png_decoded=0, png_packets=0)
    # Only speculative failures are recoverable. Source and grant failures
    # escape the worker and invalidate the task.
    source.guard()
    try:
        from access03 import windows
        plan = windows(source, ids)
        require(plan, 'limits')
        require('mp4' in source.container['format_name'].split(',') and
                source.header.get('pix_fmt') == 'yuv420p' and
                source.header['codec_name'] in ('h264', 'hevc') and
                source.meta['width'] % 2 == source.meta['height'] % 2 == 0, 'format')
        deadline = start + DEADLINE
        pixels = witness(source, ids, plan, event, deadline)
        with TemporaryDirectory(dir=Path.cwd()) as temp:
            staged = []
            for i, window in enumerate(plan):
                staged.extend(encode(source, window, pixels, Path(temp)/str(i), event, deadline))
            require(len(staged) == len(ids) and monotonic() <= deadline, 'incomplete')
            for j, path in enumerate(staged):
                path.replace(target if len(ids)==1 else target.with_name(f'{j}.png'))
    except subprocess.TimeoutExpired:
        event['reject'] = 'deadline'
    except (ImportError, OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        event['reject'] = str(exc) if isinstance(exc, ValueError) and str(exc).isidentifier() else 'decoder'
    source.guard()
    event['wall'] = monotonic()-start
    return dict(accepted=event['reject'] is None, event=event)
