"""GitHub CLI transport and repository ownership."""
import json
import re
import subprocess
from urllib.parse import quote

def run(*args, data=None, cwd=None):
    p = subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=cwd)
    if p.returncode: raise RuntimeError(f'{args[0]} {args[1]} failed (exit {p.returncode}): {p.stderr.decode(errors="replace").strip()}')
    return p.stdout


def api(path, method='GET', body=None):
    args=['gh','api','--method',method,path]
    if body is not None: args += ['--input','-']
    out=run(*args,data=None if body is None else json.dumps(body).encode())
    return json.loads(out) if out.strip() else None


def pages(path, key=None):
    out=run('gh','api','--paginate','--slurp',path)
    return [x for page in json.loads(out) for x in (page[key] if key else page)]


def enc(s): return quote(s,safe='')


def resolve_repo(spec, login):
    repo = spec if '/' in spec else login + '/' + spec
    if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', repo) or repo.split('/')[1] in ('.', '..'):
        raise ValueError('Expected REPO or OWNER/REPO')
    return repo


def create_repository(repo, login):
    owner, name = repo.split('/')
    if owner.lower() == login.lower():
        endpoint = 'user/repos'
    else:
        account = api('users/' + enc(owner))
        if account.get('type') != 'Organization':
            raise ValueError('Cannot create a repository in another personal account; authenticate as that owner')
        endpoint = 'orgs/' + enc(owner) + '/repos'
    return api(endpoint, 'POST', {'name': name, 'private': True, 'auto_init': False})
