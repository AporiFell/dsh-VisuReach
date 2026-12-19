"""Isolated Shared-03 bounded decoder with an explicit, host-bound stream index."""
import json
import os
from pathlib import Path
import sys
from fractions import Fraction

import av

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'research/visureach-system-evolution/shared-03'))
from worker03 import check, graph


def run(plan, report):
    check(av.__version__ == '14.2.0', 'decoder_version')
    w, h = plan['size']
    tb = Fraction(plan['tb'])
    chunks = []
    with av.open(plan['source'], options={'protocol_whitelist': 'file'}) as container:
        index=int(os.environ['VISUREACH_BOUND_STREAM'])
        stream, = (s for s in container.streams.video if s.index==index)
        check(stream.time_base == tb, 'time_base')
        stream.thread_count = 1
        for window in plan['windows']:
            start, hint, timeline, targets = window
            container.seek(hint, stream=stream, backward=True, any_frame=False)
            counter = None
            scaler = None
            for packet in container.demux(stream):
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
                    if i in targets:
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
