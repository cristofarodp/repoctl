"""Template schema and configuration comparison."""
import json
import re
from .files import read, select

FIELDS = ('description','homepage','has_issues','has_wiki','has_projects','allow_squash_merge','allow_merge_commit','allow_rebase_merge','delete_branch_on_merge','allow_auto_merge','allow_update_branch')
RULE_FIELDS = ('name','target','enforcement','bypass_actors','conditions','rules')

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
    for name,e in cfg['environments'].items():
        if not isinstance(e,dict) or not isinstance(e.get('policies',[]),list): raise ValueError('Invalid environment '+name)
        for p in e.get('policies',[]):
            if p.get('type') not in ('tag','branch') or not p.get('name'): raise ValueError('Invalid deployment policy')
        if e.get('policies') and not (e.get('deployment_branch_policy') or {}).get('custom_branch_policies'): raise ValueError('Custom policies must be enabled')
    for kind in ('variables','secrets'):
        obj=cfg[kind]
        if set(obj)-{'repository','environments'}: raise ValueError('Unknown scope in '+kind)
        if set(obj.get('environments',{}))-set(cfg['environments']): raise ValueError('Undefined environment in '+kind)
        for _, values in scopes(cfg,kind):
            if not isinstance(values,list): raise ValueError(kind+' must be a list of names (move values to the dotenv file)')
            if any(not isinstance(n,str) or not re.fullmatch(r'[A-Z_][A-Z0-9_]*',n) for n in values): raise ValueError('Invalid variable or secret name')
    return cfg


def scopes(cfg,kind):
    obj=cfg[kind]; yield None,obj.get('repository',[])
    yield from obj.get('environments',{}).items()


def canonical(x):
    if isinstance(x,dict): return {k:canonical(v) for k,v in x.items()}
    if isinstance(x,list): return sorted((canonical(v) for v in x),key=lambda v:json.dumps(v,sort_keys=True))
    return x


def differences(cfg,live,values=None):
    out=[]
    for k,v in cfg['repository'].items():
        if live['repository'].get(k)!=v: out.append('repository: '+k)
    for kind in ('rulesets','environments'):
        desired={r['name']:select(r,RULE_FIELDS) for r in cfg[kind]} if kind=='rulesets' else cfg[kind]
        actual={r['name']:r for r in live[kind]} if kind=='rulesets' else live[kind]
        for n,v in desired.items():
            if canonical(v)!=canonical(actual.get(n)): out.append(kind+': '+n)
    for kind in ('variables','secrets'):
        for env,names in scopes(cfg,kind):
            actual=live[kind]['repository'] if env is None else live[kind]['environments'].get(env,{} if kind=='variables' else [])
            for n in names:
                if n not in actual or (kind=='variables' and values is not None and actual[n]!=values[n]): out.append(f'{kind}: {env or "repository"}/{n}')
    return out


def input_values(cfg, path, *, require_secrets=True):
    """Read explicit dotenv values without interpolation or process environment fallback."""
    from dotenv import dotenv_values
    if path is not None and not path.is_file():
        raise ValueError('Dotenv file not found: '+str(path))
    values=dotenv_values(path,interpolate=False) if path is not None else {}
    for kind in ('variables','secrets') if require_secrets else ('variables',):
        missing={n for _,names in scopes(cfg,kind) for n in names
                 if values.get(n) is None or (kind=='secrets' and not values[n])}
        if missing: raise ValueError('Missing '+kind+': '+', '.join(sorted(missing)))
    return values
