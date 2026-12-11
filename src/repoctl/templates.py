"""Local and remote template sources and export formats."""
import re
import sys
import shutil
import tarfile
from pathlib import Path as P
from .github import api, enc, run
from .files import extract

def template_source(spec, root):
    """Resolve a local archive or OWNER/REPO[@REF]:DIRECTORY."""
    local=P(spec)
    if local.is_file():
        extract(local,root)
        return root
    match=re.fullmatch(r'([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)(?:@([^:]+))?:(.*)',spec)
    if not match:
        raise ValueError('Template must be an existing archive or OWNER/REPO[@REF]:DIRECTORY')
    repo,ref,directory=match.groups(); ref=ref or 'main'
    if not directory or any(x in ('','.','..','.git') for x in directory.split('/')) or '\\' in directory:
        raise ValueError('Invalid template directory')
    # Resolve once to an immutable commit, then download that exact revision.
    sha=api('repos/'+repo+'/commits/'+enc(ref))['sha']
    if not re.fullmatch(r'[0-9a-fA-F]{40}',sha): raise ValueError('Invalid commit SHA')
    archive=root/'remote.tar.gz'
    archive.write_bytes(run('gh','api','repos/'+repo+'/tarball/'+sha))
    unpack=root/'remote'; unpack.mkdir(); extract(archive,unpack)
    dirs=list(unpack.iterdir())
    if len(dirs)!=1 or not dirs[0].is_dir(): raise ValueError('Unexpected GitHub archive structure')
    selected=dirs[0].joinpath(*directory.split('/'))
    if not selected.is_dir(): raise ValueError('Template directory not found: '+directory)
    if not (selected/'config').is_dir() or not (selected/'repository').is_dir():
        raise ValueError('Remote template must contain config/ and repository/')
    print(f'Template: {repo}@{sha}:{directory}',file=sys.stderr)
    return selected


def export_output(root, output, fmt):
    """Publish only template files; never overwrite an existing destination."""
    names=('manifest.json','config','repository')
    output.parent.mkdir(parents=True,exist_ok=True)
    if fmt=='directory':
        output.mkdir(exist_ok=False)
        try:
            for name in names:
                src=root/name
                if src.is_dir(): shutil.copytree(src,output/name)
                else: shutil.copy2(src,output/name)
        except BaseException:
            shutil.rmtree(output)
            raise
    else:
        with output.open('xb') as f:
            try:
                with tarfile.open(fileobj=f,mode='w:gz') as t:
                    for name in names: t.add(root/name,arcname=name)
            except BaseException:
                f.close(); output.unlink(); raise
