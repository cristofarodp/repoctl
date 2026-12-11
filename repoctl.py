#!/usr/bin/env python3
"""Provision personal and organization GitHub repositories using gh and git."""
import argparse, json, os, pathlib, re, subprocess, sys, tarfile, tempfile, shutil
from urllib.parse import quote
from dotenv import dotenv_values
P = pathlib.Path
FIELDS = ('description','homepage','has_issues','has_wiki','has_projects','allow_squash_merge','allow_merge_commit','allow_rebase_merge','delete_branch_on_merge','allow_auto_merge','allow_update_branch')
RULE_FIELDS = ('name','target','enforcement','bypass_actors','conditions','rules')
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

def load(root):
    c=root/'config'; manifest=read(root/'manifest.json',{'schema_version':1})
    if manifest.get('schema_version')!=1: raise ValueError('Unsupported schema version')
    cfg={'repository':read(c/'repository.json',{}),'environments':read(c/'environments.json',{}),'variables':read(c/'variables.json',{}),'secrets':read(c/'secrets.json',{}),'rulesets':[read(p,{}) for p in sorted((c/'rulesets').glob('*.json'))]}
    for k in ('repository','environments','variables','secrets'):
        if not isinstance(cfg[k],dict): raise ValueError(k+' must be an object')
    if set(cfg['repository'])-set(FIELDS)-{'private'} or cfg['repository'].get('private',True) is not True: raise ValueError('Only supported private repository settings are allowed')
    names=set()
    for r in cfg['rulesets']:
        if not isinstance(r,dict) or not isinstance(r.get('name'),str) or r['name'] in names or r.get('target') not in ('branch','tag') or r.get('enforcement') not in ('active','disabled','evaluate') or not isinstance(r.get('rules'),list): raise ValueError('Invalid or duplicate ruleset')
        names.add(r['name'])
    for name,env in cfg['environments'].items():
        if not isinstance(env,dict) or not isinstance(env.get('policies',[]),list): raise ValueError('Invalid environment ' + name)
        for p in env.get('policies',[]):
            if p.get('type') not in ('tag','branch') or not p.get('name'): raise ValueError('Invalid deployment policy')
        if env.get('policies') and not (env.get('deployment_branch_policy') or {}).get('custom_branch_policies'): raise ValueError('Custom policies must be enabled')
    for kind in ('variables','secrets'):
        obj=cfg[kind]
        if set(obj)-{'repository','environments'}: raise ValueError('Unknown scope in '+kind)
        if set(obj.get('environments',{}))-set(cfg['environments']): raise ValueError('Undefined environment in '+kind)
        for _, values in scopes(cfg,kind):
            if kind=='variables' and (not isinstance(values,dict) or not all(isinstance(v,str) for v in values.values())): raise ValueError('Variables must map names to strings')
            if kind=='secrets' and not isinstance(values,list): raise ValueError('Secrets must be a list of names')
            if any(not isinstance(n,str) or not re.fullmatch(r'[A-Z_][A-Z0-9_]*',n) for n in values): raise ValueError('Invalid variable or secret name')
    return cfg

def scopes(cfg,kind):
    obj=cfg[kind]; yield None,obj.get('repository',[] if kind=='secrets' else {})
    yield from obj.get('environments',{}).items()
def scopepath(base,env): return base+'/actions' if env is None else base+'/environments/'+enc(env)
def snapshot(base):
    repo=api(base); result={'repository':select(repo,FIELDS),'rulesets':[],'environments':{},'variables':{'repository':{},'environments':{}},'secrets':{'repository':[],'environments':{}}}
    result['repository']['private']=repo['private']
    for r in pages(base+'/rulesets?includes_parents=false'):
        result['rulesets'].append(select(api(base+'/rulesets/'+str(r['id'])),RULE_FIELDS))
    for env in pages(base + '/environments', 'environments'):
        name=env['name']; ep= base + '/environments/' + enc(name); detail=api(ep)
        obj=select(detail,('deployment_branch_policy',)); obj['policies']=[]
        if (obj.get('deployment_branch_policy') or {}).get('custom_branch_policies'):
            obj['policies']=[select(p,('name','type')) for p in pages(ep+'/deployment-branch-policies','branch_policies')]
        result['environments'][name]=obj
    for env in [None,*result['environments']]:
        sp=scopepath(base,env)
        for kind in ('variables','secrets'):
            entries=pages(sp+'/'+kind,kind)
            val={x['name']:x['value'] for x in entries} if kind=='variables' else sorted(x['name'] for x in entries)
            if env is None: result[kind]['repository']=val
            else: result[kind]['environments'][env]=val
    return result

def canonical(x):
    if isinstance(x,dict): return {k:canonical(v) for k,v in x.items()}
    if isinstance(x,list): return sorted((canonical(v) for v in x),key=lambda v:json.dumps(v,sort_keys=True))
    return x

def differences(cfg,live):
    out=[]
    for k,v in cfg['repository'].items():
        if live['repository'].get(k)!=v: out.append('repository: '+k)
    for kind in ('rulesets','environments'):
        desired={r['name']:select(r,RULE_FIELDS) for r in cfg[kind]} if kind=='rulesets' else cfg[kind]
        actual={r['name']:r for r in live[kind]} if kind=='rulesets' else live[kind]
        for n,v in desired.items():
            if canonical(v)!=canonical(actual.get(n)): out.append(kind+': '+n)
    for kind in ('variables','secrets'):
        for env,values in scopes(cfg,kind):
            actual=live[kind]['repository'] if env is None else live[kind]['environments'].get(env,{} if kind=='variables' else [])
            for n in values:
                if n not in actual or (kind=='variables' and actual[n]!=values[n]): out.append(f'{kind}: {env or "repository"}/{n}')
    return out

def apply(base,repo,cfg,values):
    api(base,'PATCH',cfg['repository'])
    for name,env in cfg['environments'].items():
        ep=base+'/environments/'+enc(name)
        api(ep,'PUT',select(env,('deployment_branch_policy',)))
        if (env.get('deployment_branch_policy') or {}).get('custom_branch_policies'):
            existing=pages(ep+'/deployment-branch-policies','branch_policies'); desired={(p['name'],p['type']) for p in env.get('policies',[])}
            for p in existing:
                if (p['name'],p['type']) not in desired: api(ep+'/deployment-branch-policies/'+str(p['id']),'DELETE')
            have={(p['name'],p['type']) for p in existing}
            for n,t in sorted(desired-have): api(ep+'/deployment-branch-policies','POST',{'name':n,'type':t})
    existing={r['name']:r for r in pages(base+'/rulesets?includes_parents=false')}
    for r in cfg['rulesets']:
        payload=select(r,RULE_FIELDS); old=existing.get(r['name'])
        api(base+'/rulesets'+('/'+str(old['id']) if old else ''),'PUT' if old else 'POST',payload)
    for kind in ('variables','secrets'):
        for env,items in scopes(cfg,kind):
            for n in items:
                args=['gh','variable' if kind=='variables' else 'secret','set',n,'--repo',repo]
                if env is not None: args+=['--env',env]
                val=items[n] if kind=='variables' else values[n]
                # Never pass values as process arguments or print subprocess errors for secret operations.
                try: run(*args,data=val.encode())
                except RuntimeError: raise RuntimeError(f'Failed setting {kind} {env or "repository"}/{n}') from None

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

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('create','apply','plan','verify','export'):
        s=sub.add_parser(cmd); s.add_argument('repo')
        if cmd=='export':
            s.add_argument('--output',required=True,type=P)
            s.add_argument('--format',choices=('tarball','directory'),default='tarball',help='Output format (default: tarball)')
        else: s.add_argument('--template',required=True,help='Local archive or OWNER/REPO[@REF]:DIRECTORY')
        if cmd in ('create','apply'): s.add_argument('--secrets',type=P)
    a=p.parse_args(); owner=api('user')['login']; repo=resolve_repo(a.repo,owner)
    base='repos/'+repo
    with tempfile.TemporaryDirectory() as tmp:
        root=P(tmp)
        if a.cmd=='export':
            if a.output.exists() or a.output.is_symlink(): raise ValueError('Output already exists: '+str(a.output))
            cfg=snapshot(base); write(root/'manifest.json',{'schema_version':1})
            (root/'config'/'rulesets').mkdir(parents=True)
            for k in ('repository','environments','variables','secrets'): write(root/'config'/f'{k}.json',cfg[k])
            for i,r in enumerate(cfg['rulesets']): write(root/'config'/'rulesets'/f'{i:03}.json',r)
            content=root/'repository'; content.mkdir()
            archive=run('gh','api',base+'/tarball'); src=root/'source.tar.gz'; src.write_bytes(archive)
            unpack=root/'unpack'; unpack.mkdir(); extract(src,unpack)
            dirs=list(unpack.iterdir())
            if len(dirs)!=1 or not dirs[0].is_dir(): raise ValueError('Unexpected GitHub archive structure')
            for item in dirs[0].iterdir(): shutil.move(str(item),content/item.name)
            export_output(root,a.output,a.format)
            print('Exported',a.output); return 0
        root=template_source(a.template,root); cfg=load(root)
        if a.cmd in ('plan','verify'):
            diff=differences(cfg,snapshot(base)); print('\n'.join(diff) if diff else 'Managed configuration matches (secret names only).'); return int(a.cmd=='verify' and bool(diff))
        values=dotenv_values(a.secrets,interpolate=False) if a.secrets else {}
        missing={n for _,ns in scopes(cfg,'secrets') for n in ns if not values.get(n)}
        if missing: raise ValueError('Missing secrets: '+', '.join(sorted(missing)))
        if a.cmd=='create':
            content=root/'repository'
            if not content.is_dir() or not any(x.is_file() for x in content.rglob('*')): raise ValueError('Repository content is empty')
            create_repository(repo,owner)
        else:
            if not api(base)['private']: raise ValueError('Refusing to modify a public repository')
        permissions=api(base+'/actions/permissions'); was_enabled=permissions['enabled']
        api(base+'/actions/permissions','PUT',{'enabled':False})
        try:
            if a.cmd=='create':
                run('git','init','-b','main',cwd=content); run('git','add','--all',cwd=content); run('git','commit','-m','Initial commit',cwd=content)
                run('git','-c','credential.helper=','-c','credential.helper=!gh auth git-credential','push','https://github.com/'+repo+'.git','main',cwd=content)
                api(base,'PATCH',{'default_branch':'main'})
            apply(base,repo,cfg,values)
            diff=differences(cfg,snapshot(base))
            if diff: raise RuntimeError('Verification differences: '+', '.join(diff))
            api(base+'/actions/permissions','PUT',{'enabled':True if a.cmd=='create' else was_enabled})
        except Exception:
            print('Provisioning incomplete; Actions left disabled where possible. Inspect repository before resuming.',file=sys.stderr); raise
        print('Provisioned https://github.com/'+repo); return 0
    return None


if __name__=='__main__':
    try: sys.exit(main())
    except (RuntimeError,ValueError,OSError,KeyError,TypeError) as e: print('Error:',e,file=sys.stderr); sys.exit(1)
