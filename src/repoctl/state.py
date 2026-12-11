"""Read and apply managed GitHub configuration."""
from .github import api, pages, enc, run
from .files import select
from .config import FIELDS, RULE_FIELDS, scopes

def scopepath(base,env): return base+'/actions' if env is None else base+'/environments/'+enc(env)


def snapshot(base):
    repo=api(base); result={'repository':select(repo,FIELDS),'rulesets':[],'environments':{},'variables':{'repository':{},'environments':{}},'secrets':{'repository':[],'environments':{}}}
    result['repository']['private']=repo['private']
    for r in pages(base+'/rulesets?includes_parents=false'):
        result['rulesets'].append(select(api(base+'/rulesets/'+str(r['id'])),RULE_FIELDS))
    for e in pages(base+'/environments','environments'):
        name=e['name']; ep=base+'/environments/'+enc(name); detail=api(ep)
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


def apply(base,repo,cfg,values):
    api(base,'PATCH',cfg['repository'])
    for name,e in cfg['environments'].items():
        ep=base+'/environments/'+enc(name)
        api(ep,'PUT',select(e,('deployment_branch_policy',)))
        if (e.get('deployment_branch_policy') or {}).get('custom_branch_policies'):
            existing=pages(ep+'/deployment-branch-policies','branch_policies'); desired={(p['name'],p['type']) for p in e.get('policies',[])}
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
