"""D1-only product session. Frozen Shared-01 projections with injected source access."""
from itertools import groupby
import json
from pathlib import Path

from adaptive import seal
from demand05 import BoundState
from types import SimpleNamespace
from closure import Query, digest, wire
from planner import require
from shared import Shared


class Session:
    def __init__(self, path, grant, authorize, media, runtime, source, hashes, mode):
        from evidenweft_runtime import relations, indexing, dacf_amr
        self.path = path
        self.grant, self.authorize = grant, authorize
        self.work, self.runtime = Path.cwd(), runtime
        self.closed = False
        self.state = self.shared = self.full = None
        self.rel, self.index, self.amr = relations, indexing, dacf_amr
        self.guard()
        self.lease = source
        self.meta,self.clock=source.meta,source.clock
        self.binding=source.binding
        self.pts=tuple(row['pts'] for row in self.clock)
        self.media,self.hashes,self.mode=media,hashes,mode

    def visual(self):
        # The input plan for DACF and spatial access needs no E graph or root state.
        if self.shared is not None:
            return
        from joint03 import connect
        size=(320,max(8,round(self.meta['height']*320/self.meta['width'])))
        ports=SimpleNamespace(r=SimpleNamespace())
        bindings=SimpleNamespace(path=self.path,meta=self.meta,clock=self.clock,r=self.rel,
                                 visual=SimpleNamespace(size=size),task=SimpleNamespace(task=ports))
        self.shared=Shared(bindings,self.index,True,self.check)
        connect(self,self.media,self.hashes,[])
        if self.mode=='D1':
            self.shared.ix.raster_stream=self.index.raster_stream
        if self.mode in ('F','G'):
            self.shared.cached_scan=self.media.scan
            self.shared.count['scan_frames']=len(self.hashes)
            if self.media.gray.limit:
                self.shared.gray=self.media.gray

    def counters(self):
        return self.shared.snapshot() if self.shared else {}

    def _manifest(self):
        # Exactly the DDEE measurement projection. No invented D1-D6 nominations.
        pool = [dict(pts=p, frame_id=self.rel.frame_id(self.grant.source, i, p,
                     self.meta["time_base"]), in_catalog=False) for i, p in enumerate(self.pts)]
        (self.work/"manifest.json").write_bytes(wire(dict(video_sha256=self.grant.source,
                    time_base=self.meta["time_base"], pool=pool)))

    def check(self):
        require(not self.closed and self.grant.authorized and self.grant.task
                and self.authorize(self.grant) is True, "stale grant")

    def guard(self):
        self.check()
        if hasattr(self, "lease"):
            require(self.lease.stat() == self.lease.revision and
                    digest([self.meta, self.clock]) == self.binding, "source/clock revision")
        require(seal(self.path) == self.grant.source, "source mismatch")

    def close(self):
        self.closed = True
        if self.shared:
            self.shared.close()
        if self.state:
            self.state.close()
        self.shared = self.state = self.lease = self.full = None
        self.clock = self.meta = self.pts = None

    def start(self):
        # Never improvise a partial E when planner boundaries are unproved.
        def unavailable():
            raise ValueError("whole native fallback needs a separately admitted full index")
        self.state = BoundState(self.path,self.meta,self.clock,self.grant,unavailable,self.lease)
        self.shared.state=self.state
        self.state.task.task.r.read_rasters=self.shared.schedule
        self.state.task.task.calculate=self.shared.stream
        self.state.task.authorize = self.authorize

    def relations(self, q):
        if self.state is None:
            self.start()
        rows, m, _ = self.state.evaluate(q)
        return rows, dict(new=len(m["new"]), reused=m["reused"], support=len(m["support"]),
                          competition=len(m["competition"]), retained_roots=m["entries"],
                          state_bytes=m["state_bytes"])

    def spatial(self, q):
        # Run *all* support in each original 30-second window. The pinned
        # implementation concatenates these in clock order before projection.
        self._manifest()
        result, used = {}, 0
        cache = self.shared
        for _, group in groupby(self.clock, key=lambda r:int(r["seconds"]//30)):
            window = list(group)
            inside = [r["pts"] for r in window if q.start_pts <= r["pts"] <= q.end_pts]
            if not inside:
                continue
            self.check()
            ids = [r["frame"] for r in window]
            bgr = {("bgr24",i): cache.bgr[i] for i in ids if i in cache.bgr}
            gray = {i: cache.gray[i] for i in ids if i in cache.gray}
            cache.count["spatial_gray_hits"] += len(gray)
            cache.count["spatial_bgr_hits"] += len(bgr)
            self.rel.compute_relations(self.path,self.work,runtime_root=self.runtime,
                    enabled=("spatial",),source_binding=(self.meta,self.clock),
                    bounds_pts=[inside[0],inside[-1]],shared_rasters=bgr,shared_grays=gray)
            doc = json.loads((self.work/"routes.json").read_bytes())["domains_by_pts"]
            require(not result.keys() & doc.keys() and set(gray)==set(ids), "spatial support")
            result.update(doc)
            used += len(ids)
            for i in ids:
                cache.bgr[i] = bgr["bgr24",i]
                cache.gray[i] = gray[i]
        return result, dict(spatial_support=used)

    def catalogue(self):
        if self.full is None:
            from shared import clone
            build = clone(self.index.index_full_source,
                          probe_source=lambda path:self.lease.use(path,self.grant))
            doc = build(self.path,self.work/"catalogue",runtime_root=self.runtime)
            require(not doc["disabled_dimensions"] and doc["video_sha256"] == self.grant.source
                    and doc["time_base"] == self.meta["time_base"]
                    and tuple(p["pts"] for p in doc["pool"]) == self.pts
                    and doc["source_frame_count"] == doc["sampled_frame_count"] == len(self.pts),
                    "incomplete catalogue")
            self.full = doc
        return self.full

    def locate(self, request, scorer=None):
        """Host-supplied, independent AKS-L scorer. Only exact timeline is shared."""
        from aks_l import Timeline, locate
        try:
            self.guard()
            tb = tuple(map(int,self.meta["time_base"].split("/")))
            exact = Timeline(self.grant.source,self.lease.index,tb,self.pts,
                             (self.meta["width"],self.meta["height"]))
            require((request["sha256"],request["stream"],tuple(request["time_base"])) ==
                    (exact.sha256,exact.stream,tb), "foreign AKS-L input")
            require(scorer is None or scorer.timeline == exact, "incompatible AKS-L timeline")
            value = locate(request, scorer)
            self.guard()
            return value
        except BaseException:
            self.close()
            raise

    def observe(self, op, lo, hi, *, roi=None):
        """One closed integer PTS request from the host. An error burns the session."""
        try:
            self.guard()
            require(type(lo) is int and type(hi) is int and
                    self.pts[0] <= lo <= hi <= self.pts[-1], "invalid range")
            q = Query(self.grant.source, 0, self.meta["time_base"], lo, hi, op)
            if op in ('R0','R1','R3','R4','E','spatial','dacf','gap'):
                self.visual()
            m = {}
            if roi is not None and op != "amr":
                data = None
            elif op == "amr":
                data = self.amr.refine_amr_scope(str(self.path), [lo,hi], roi=roi,
                                                  source_binding=(self.meta, self.clock))
            elif op == "dacf":
                require((lo,hi) == (self.pts[0], self.pts[-1]), "scan uses whole support")
                scan = self.shared.scan()
                data = {k:v for k,v in scan.items() if k != "seconds"}
                m["edges"] = len(scan["edges"])
            elif op == "spatial":
                data, m = self.spatial(q)
            elif op in ("full", "gap"):
                require((lo,hi) == (self.pts[0], self.pts[-1]), "whole-source tool")
                doc = self.catalogue()
                if op == "full":
                    data = json.loads((self.work/"catalogue"/"catalog.json").read_bytes())
                else:
                    scan = self.shared.scan()
                    data = self.amr.plan_dacf_gap(doc,scan)
            elif op in ("R0","R1","R3","R4","E"):
                data, m = self.relations(q)
            else:
                data = None
            self.guard()
            # No aliases to clock, shared edges or native state cross this boundary.
            return dict(data=json.loads(wire(data)), accounting=m,
                        status="UNKNOWN" if data is None else "COMPUTED",
                        outside="NOT_COMPUTED", evidence="NOT_OBSERVED")
        except BaseException:
            self.close()
            raise
