"""Isolated Shared-03 bounded decoder with an explicit, host-bound stream index."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from fractions import Fraction

import av

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'research/visureach-system-evolution/shared-03'))
from worker03 import check, graph


def starts_at_idr(stream, packet):
    # A demuxer key flag alone does not prove a closed GOP. Only accept the
    # first VCL NAL of an AVC/HEVC length-prefixed random-access packet.
    data = stream.codec_context.extradata
    h264 = stream.codec_context.name == 'h264'
    offset = 4 if h264 else 21
    if not packet.is_keyframe or not data or len(data) <= offset or data[0] != 1:
        return False
    prefix = (data[offset] & 3) + 1
    buf = memoryview(packet)
    at = 0
    while at + prefix < len(buf):
        size = int.from_bytes(buf[at:at+prefix], 'big')
        at += prefix
        if size < 1 or at+size > len(buf):
            return False
        kind = buf[at] & 31 if h264 else (buf[at] >> 1) & 63
        if h264 and 1 <= kind <= 5:
            return kind == 5
        if not h264 and kind <= 31:
            return kind in (19, 20)
        at += size
    return False


def run(plan, report):
    native = plan.get('native', False)
    check(av.__version__ == '14.2.0' or (native and av.__version__ == '19.0.2'), 'decoder_version')
    w, h = plan['shape'] if native else plan['size']
    tb = Fraction(plan['tb'])
    chunks = []
    options = {'protocol_whitelist': 'file'}
    if native:
        options['err_detect'] = 'explode'
        report['pixels'] = []
    with av.open(plan['source'], options=options) as container:
        index=int(os.environ['VISUREACH_BOUND_STREAM'])
        stream, = (s for s in container.streams.video if s.index==index)
        check(stream.time_base == tb, 'time_base')
        stream.thread_count = 1
        for window in plan['windows']:
            start, hint, timeline, targets = window
            container.seek(hint, stream=stream, backward=True, any_frame=False)
            counter = None
            scaler = None
            for packet_number, packet in enumerate(container.demux(stream)):
                if native and packet_number == 0:
                    check(starts_at_idr(stream, packet), 'non_idr')
                if report['packets'] >= plan['packets']:
                    raise ValueError('packet_cap')
                report['packets'] += 1
                check(not packet.is_corrupt, 'corrupt_packet')
                batch = packet.decode()
                report['decoded'] += len(batch)
                check(report['decoded'] <= plan['frames'], 'frame_cap')
                for frame in batch:
                    if counter is None:
                        counter = next((j for j, t in enumerate(timeline)
                                        if t == [frame.pts, True] and start + j <= targets[0]), None)
                        check(counter is not None, 'landing')
                    check(counter < len(timeline), 'overrun')
                    pts, key = timeline[counter]
                    i = start + counter
                    check(not frame.is_corrupt and frame.time_base == tb and
                          [frame.width, frame.height] == plan['shape'] and
                          (frame.pts, frame.key_frame) == (pts, key), 'pts_key_or_shape')
                    if native and i in targets:
                        # Hash visible source planes, never stride padding or analysis pixels.
                        check(frame.format.name == 'yuv420p' and len(frame.planes) == 3, 'format')
                        hsh = sha256()
                        for plane in frame.planes:
                            stride = plane.line_size
                            pixels = memoryview(plane)
                            check(stride >= plane.width and len(pixels) >= stride*plane.height, 'stride')
                            for y in range(plane.height):
                                hsh.update(pixels[y*stride:y*stride+plane.width])
                        report['pixels'].append(hsh.hexdigest())
                        report['order'].append([i, pts])
                    elif i in targets:
                        if scaler is None:
                            scaler = graph(frame, w, h)
                        scaler.push(frame)
                        out = scaler.pull()
                        check(out.pts == pts and out.time_base == tb and
                              (out.width, out.height, out.format.name) == (w, h, 'bgr24'), 'output')
                        plane, = out.planes
                        check(plane.line_size == w * 3, 'stride')
                        chunks.append(bytes(plane)[:w*h*3])
                        report['order'].append([i, pts])
                    counter += 1
                if counter == len(timeline):
                    break
            check(counter == len(timeline), 'short')
    return chunks


if __name__ == '__main__':
    receipt = dict(decoded=0, packets=0, order=[], error=None)
    try:
        frames = run(json.load(sys.stdin), receipt)
    except Exception as exc:
        reason = str(exc)
        receipt['error'] = reason if isinstance(exc, ValueError) and reason.isidentifier() else 'decoder'
        frames = []
    print(json.dumps(receipt), flush=True)
    for chunk in frames:
        sys.stdout.buffer.write(chunk)
