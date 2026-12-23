"""Linux process tree memory samples. Track live CPU as well as waited descendants."""
from collections import defaultdict
from pathlib import Path
import os
import resource
import threading


def cpu():
    total = 0
    for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN):
        r = resource.getrusage(who)
        total += r.ru_utime + r.ru_stime
    return total


def descendants(pid):
    # Some cloud kernels omit /proc/<pid>/task/<tid>/children. PPid is available
    # in /proc/<pid>/stat, including for children started by a worker thread.
    children = defaultdict(list)
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            fields = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
            children[int(fields[1])].append(int(proc.name))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    pending, seen = [pid], set()
    while pending:
        current = pending.pop()
        if current not in seen:
            yield current
            seen.add(current)
            pending.extend(children[current])


def tree_cpu(pids):
    # A timeout can orphan workers before Node waits for them. Read parents
    # first, including CPU of children already reaped when each stat was read.
    ticks = 0
    for pid in pids:
        try:
            stat = (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()
            ticks += sum(map(int, stat[11:15]))  # utime, stime, cutime, cstime
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return ticks / os.sysconf('SC_CLK_TCK')


def memory(pid, pids=None):
    rss = pss = 0
    complete = True
    for current in descendants(pid) if pids is None else pids:
        proc = Path('/proc') / str(current)
        try:
            with (proc / 'smaps_rollup').open() as f:
                for line in f:
                    if line.startswith('Rss:'):
                        rss += int(line.split()[1])
                    if line.startswith('Pss:'):
                        pss += int(line.split()[1])
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            complete = False
    return (rss / 1024, pss / 1024) if complete and rss else None


class Monitor:
    def __init__(self):
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.count = 0
        self.sampled_seconds = 0
        self.rss = self.pss = 0

    def sample(self):
        while True:
            pids = list(descendants(os.getpid()))
            self.sampled_seconds = max(self.sampled_seconds, tree_cpu(pids) - self.baseline)
            values = memory(os.getpid(), pids)
            if values:
                self.count += 1
                self.rss = max(self.rss, values[0])
                self.pss = max(self.pss, values[1])
            if self.done.wait(.1):
                break

    def __enter__(self):
        self.baseline = cpu()
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join()
        self.seconds = cpu() - self.baseline
