"""Bind the frozen D1 evaluation to one already validated in-process clock."""
from collections import defaultdict
from pathlib import Path

import closure
from adaptive import State
from executor import Demand
from planner import Plan
from shared import clone
from source05 import require, digest


class BoundTask(closure.Task):
    """D1 root state. The kernel sees one logical stream; the key binds its physical index."""

    def __init__(self, source, grant, full):
        from evidenweft_runtime import relations as r

        self.binding = closure.bind()
        self.r = r
        self.calculate = closure.kernel(r)
        self.path = source.path
        self.source, self.clock = source.meta, source.clock
        self.full, self.grant, self.limit = full, grant, 128 << 20
        self.points = [r.frame_id(grant.source, row['frame'], row['pts'], self.source['time_base'])
                       for row in self.clock]
        self.modes = defaultdict(list)
        for name, entries in r.comparison_plan(self.clock, 'scale').items():
            for key in entries:
                self.modes[key].append(name)
        self.state = {}
        self.closed = False
        self.bytes = self.epoch = 0
        self.clock_id = source.binding
        self.base = digest([self.clock_id, source.index, closure.EW, closure.REL, closure.VERSION,
                            self.binding, 'scale', grant.task, grant.epoch])


class BoundDemand(Demand):
    """Initialize the Demand fields used by State without either JSON round trip."""

    def __init__(self, path, meta, clock, grant, full, lease):
        self.path = Path(path).resolve(strict=True)
        self.meta, self.clock = lease.use(self.path, grant)
        require(self.meta is meta and self.clock is clock, 'foreign task clock')
        self.grant, self.full = grant, full
        self.authorize = lambda g: g == grant
        self.closed = False
        self.threshold = self._full = None
        self.candidates, self.verified, self.round = {}, [], 0
        self.task = BoundTask(lease, grant, self._fallback)
        self.plan = Plan(clock, self.task.modes, meta['time_base'])
        # State.__init__ installs the pinned evaluator after binding its visual state.
        self.guard()


class BoundState(State):
    def __init__(self, path, meta, clock, grant, full, lease):
        initialize = clone(State.__init__, use_demand=BoundDemand)
        initialize(self, path, meta, clock, grant, full, 'warm', lease)
        require(self.task.clock is clock and self.task.task.clock is clock, 'detached demand clock')
