"""JSON files and safe archive extraction."""
import json
import tarfile
from pathlib import Path as P

def select(obj, keys): return {k:obj[k] for k in keys if k in obj}


def read(p, default): return json.loads(p.read_text()) if p.exists() else default


def write(p,obj): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(obj,indent=2)+'\n')


def extract(archive, root):
    with tarfile.open(archive,'r:*') as t:
        members=t.getmembers()
        if len(members)>100000 or sum(m.size for m in members)>2*1024**3: raise ValueError('Archive too large')
        for m in members:
            p=P(m.name)
            if p.is_absolute() or '..' in p.parts or not (m.isfile() or m.isdir()) or '.git' in p.parts: raise ValueError('Unsafe archive member: '+m.name)
        t.extractall(root,filter='data')
