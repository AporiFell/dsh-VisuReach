"""Exactly replay the Shared-04 12-call sequence, including decoder counters."""
import json
from compare05 import inputs, source
from validate04 import run, SOURCES

if __name__=='__main__':
    path = source(inputs()['MME14']['VisuReach rc.4'])
    SOURCES['644'] = path.stem
    for mode in ('B','F'):
        print(json.dumps(run(path.parent,'644',mode),separators=(',',':')),flush=True)
