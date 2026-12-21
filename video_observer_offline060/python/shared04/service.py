"""Private line protocol. Only the VisuReach host sends the initial source binding."""
from functools import cache
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
HOST = HERE.parents[1]
ROOT = HOST.parent
LIB = ROOT/'research/visureach-system-evolution'
sys.path[:0] = [str(HERE)] + [str(LIB/p) for p in (
    'shared-03','shared-02','uro-03','ddee-02','ddee-01','demand-relationships',
    'uro-07','uro-04/relations','long-video/full','uro-05/agent','uro-05/diagnostics',
    'uro-06/run','uro-06/a','ner-02','uro-08','aks-l-qcsf','shared-01')]
os.environ.update(URO5_RESEARCH=str(LIB), URO6_HOME=str(LIB/'uro-06'),
                  URO4_SPILL_ROOT=os.environ['TMPDIR'], URO5_NATIVE_CALL_TIMERS='0')


def verify_runtime():
    # The old research pin covered the entire historical JS host. This plugin
    # pins the algorithm sources it consumes, independently of the new transport.
    lock = json.loads((HERE/'runtime.json').read_bytes())
    for filename, pin in lock.items():
        if sha256((ROOT/filename).read_bytes()).hexdigest() != pin:
            raise RuntimeError('invalid algorithm installation')
    if not lock or not __debug__:
        raise RuntimeError('missing algorithm pins or disabled checks')


verify_runtime()
from source05 import Source, digest, wire, require


@cache
def bind():
    import cv2
    import d1_fast
    import measurements
    from worker import EW
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    ew = measurements.checkout(os.environ['Q5_EW'], EW, ['p1','evidenweft_runtime'])
    from evidenweft_runtime import indexing as ix
    rt = ix.resolve_visureach_runtime(HOST).resolve()
    require(rt == HOST and Path(ix.__file__).resolve().is_relative_to(ew), 'algorithm binding')
    ix._attach_runtime_paths(rt)
    import resumable
    from if16_research import nominate
    d1_fast.verify(ix.index_full_source, d1_fast.EW_INDEX)
    for mod, fn, pin in [(resumable, resumable.scan, d1_fast.SCAN),
                         (nominate, nominate.foreground, d1_fast.NOM)]:
        require(Path(mod.__file__).resolve().is_relative_to(rt), 'foreign host module')
        d1_fast.verify(fn, pin)
    require(cv2.getNumThreads() == 1 and not cv2.ocl.useOpenCL(), 'unexpected compute')
    return dict(ew=EW, runtime=rt.name)


def query(task, name, args):
    require(type(args) is dict, 'expected object')
    if name == 'retrieve':
        require(set(args) <= {'form'}, 'form')
        root = os.environ.get('Q5_PL')
        if not root:
            return dict(status='DISABLED', evidence='NOT_OBSERVED')
        form = args.get('form', {})
        require(type(form) is dict and len(wire(form)) <= 8192, 'form')
        import measurements
        answer = measurements.retrieve(dict(query=wire(form).decode(), limit=16), root)
        require(answer['advisory_only'] and not answer['candidates'], 'advisory scope')
        return dict(answer, evidence='NOT_OBSERVED')
    if name == 'locate':
        require(set(args) <= {'request'}, 'locator request')
        if 'request' not in args:
            return dict(status='DISABLED', evidence='NOT_OBSERVED', checkpoint='PARTIAL')
        from aks_l import validate
        req = args['request']
        validate(req)
        lo, hi = req['span']
        require(task.pts[0] <= lo < hi <= task.pts[-1]+1, 'locator span')
        proposal, _ = task.locate(req)
        return dict(proposal, evidence='NOT_OBSERVED', checkpoint='PARTIAL')
    require(name == 'observe' and set(args) <=
            {'operation','lo','hi','roi','offset','limit'}, 'unknown measurement')
    op, lo, hi = args['operation'], args['lo'], args['hi']
    start, limit, roi = args.get('offset',0), args.get('limit',24), args.get('roi')
    require(op in ('R0','R1','R3','R4','E','spatial','amr','dacf','full','gap') and
            type(start) is int and 0 <= start < 1000000 and type(limit) is int and
            1 <= limit <= 64 and (roi is None or (op == 'amr' and type(roi) is list and
            len(roi) == 4 and all(type(n) is int for n in roi))), 'measurement parameters')
    answer = task.observe(op, lo, hi, roi=roi)
    data = answer.pop('data')
    result = digest(data)
    if op == 'dacf':
        data = data['edges']
    elif op == 'amr':
        data = data['candidate_pts']
    elif isinstance(data, dict):
        data = list(data.items())
    if not isinstance(data, list):
        data = [data]
    page = data[start:start+limit]
    require(len(wire(page)) <= 2<<20, 'reduce measurement page')
    return dict(answer, data=page, whole_result_sha256=result, total=len(data),
                next_offset=start+len(page) if start+len(page)<len(data) else None)


def request():
    line = sys.stdin.buffer.readline((1<<20)+1)
    require(line.endswith(b'\n') and len(line) <= 1<<20, 'request boundary')
    return json.loads(line)


def respond(value):
    sys.stdout.buffer.write(wire(value)+b'\n')
    sys.stdout.buffer.flush()


def serve():
    job = request()
    with ExitStack() as stack:
        mode=job['profile']
        require(mode in ('D1','B','F','G'),'profile')
        source=Source(job)
        stack.callback(source.close)

        def activate():
            from prepare import task_context
            import closure
            closure.bind=bind
            bind()
            grant=closure.Grant(job['id'],job['sha'],1)
            return stack.enter_context(task_context(source,grant,lambda g:g==grant,mode,HOST))

        task=None
        if mode in ('D1','B'):
            source.probe_clock()
        else:
            task,media,mode=activate()
        respond(source.publish(mode))
        source.events.clear()
        while True:
            name,args=request()
            if name=='close':
                break
            source.guard()
            if name == 'native':
                # Private host RPC. No analysis session, catalogue or DACF required.
                from native05 import deliver
                reply = deliver(source, args)
                source.guard()
                respond(reply)
                continue
            if task is None:
                task,media,mode=activate()
                source.events.append(dict(kind='analysis_initialized'))
            # Session.observe already authenticates the source and clock on
            # both boundaries. Avoid serializing the whole clock another twice.
            if name != 'observe':
                task.guard()
            media.guard()
            value=query(task,name,args)
            if name != 'observe':
                task.guard()
            media.guard()
            respond(dict(value=value,events=source.events,counters=task.counters()))
            source.events.clear()
    respond(dict(closed=source.closed and (task is None or task.closed and media.closed)))


if __name__=='__main__':
    serve()
