"""Resolve exact public originals, or check an already prepared private directory.

The original input table stays private. The derived manifest contains only public
dataset addresses, identity fields, and the two VisuReach comparison columns.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import file_digest,sha256
import json
from pathlib import Path,PurePosixPath
import os
import re
from tempfile import NamedTemporaryFile
import urllib.request

HERE=Path(__file__).resolve().parent
CSV_PIN='87b0348298f244435ab9c506e96d720b68e826c6041818aa4156e40b363ccd13'
MANIFEST=HERE/'cases.json'
ORIGINS={
    'LongVideoBench':['lccshunli/LongVideoBench','a8be12cb0a7caa0ce998c996783ec2fdbe38be4d'],
    'MLVU':['sy1998/MLVU','10cac8542cd76b90025d33acd0c27de540ae1569'],
    'Video-MME':['VLM2Vec/videomme-rawvideo','be7b055122144bddbf3305b5c9b09d45b49e9434'],
}
ARMS=('VisuReach rc.4','Shared-04 B')
COLUMNS=('ok','wall_s','cpu_s','rss_MiB','work_MiB','image_bytes')


def seal(path):
    with path.open('rb') as stream:
        return file_digest(stream,'sha256').hexdigest()


def read_csv(path):
    assert seal(path)==CSV_PIN
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==240
    samples={}
    for row in rows:
        name=row['sample']
        assert re.fullmatch(r'(LVB|MME|MLVU)(0[1-9]|1\d|20)',name)
        shared={k:row[k] for k in ('sample','dataset','source','source_sha256','duration_s','width','height')}
        record=samples.setdefault(name,dict(fields=shared,arms={}))
        assert record['fields']==shared and row['tool'] not in record['arms']
        record['arms'][row['tool']]={k:row[k] for k in COLUMNS}
    assert len(samples)==60
    for v in samples.values():
        assert len(v['arms'])==4
        v['arms']={k:v['arms'][k] for k in ARMS}
        assert v['arms'][ARMS[0]]['ok']=='True'
    return samples


def manifest():
    data=json.loads(MANIFEST.read_text())
    if os.environ.get('CSV'):
        assert read_csv(Path(os.environ['CSV']))==data
    assert len(data)==len({v['fields']['source_sha256'] for v in data.values()})==60
    for name,v in data.items():
        fields=v['fields']
        assert name==fields['sample'] and re.fullmatch(r'(LVB|MME|MLVU)(0[1-9]|1\d|20)',name)
        assert re.fullmatch('[a-f0-9]{64}',fields['source_sha256'])
        assert fields['dataset'] in ORIGINS
        parts=PurePosixPath(fields['source'])
        assert not parts.is_absolute() and re.fullmatch(r'[A-Za-z0-9_/-]+\.mp4',str(parts))
    return data


def fetch(folder,row,download):
    target=folder/(row['sample']+'.mp4')
    if not target.exists() and download:
        repo,revision=ORIGINS[row['dataset']]
        url=f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{row['source']}"
        pin=sha256()
        with NamedTemporaryFile(dir=folder) as out:
            with urllib.request.urlopen(url,timeout=120) as reply:
                if reply.status!=200 or not reply.url.startswith('https://'):
                    raise ValueError('incomplete or insecure origin')
                while block:=reply.read(1<<20):
                    if out.tell()+len(block)>1200<<20:
                        raise ValueError('oversized source')
                    out.write(block)
                    pin.update(block)
            out.flush()
            if pin.hexdigest()!=row['source_sha256']:
                raise ValueError('unexpected source bytes')
            os.link(out.name,target)
    if target.is_symlink() or seal(target)!=row['source_sha256']:
        raise ValueError('wrong original '+row['sample'])
    return target.stat().st_size


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('checks are required')
    cli=argparse.ArgumentParser()
    cli.add_argument('directory',type=Path)
    cli.add_argument('--download',action='store_true')
    opt=cli.parse_args()
    opt.directory.mkdir(mode=0o700,exist_ok=True,parents=True)
    with ThreadPoolExecutor(4) as pool:
        sizes=list(pool.map(lambda v:fetch(opt.directory,v['fields'],opt.download),manifest().values()))
    print(len(sizes),'SHA-256 verified sources,',sum(sizes),'bytes')
