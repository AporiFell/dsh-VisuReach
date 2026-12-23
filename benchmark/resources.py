"""Linux process tree memory samples. CPU uses waited child accounting."""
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


def memory(pid):
    todo, seen = [pid], set()
    rss = pss = 0
    complete = True
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        proc = Path('/proc') / str(pid)
        try:
            for children in proc.glob('task/*/children'):
                todo.extend(map(int, children.read_text().split()))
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
        self.rss = self.pss = 0

    def sample(self):
        while True:
            values = memory(os.getpid())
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
