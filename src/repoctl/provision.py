"""Create or configure repositories with Actions suspended."""
import sys
from dotenv import dotenv_values
from .github import api, run, create_repository
from .config import scopes, differences
from .state import apply, snapshot

def provision(cmd, repo, owner, base, root, cfg, secrets):
    values=dotenv_values(secrets,interpolate=False) if secrets else {}
    missing={n for _,ns in scopes(cfg,'secrets') for n in ns if not values.get(n)}
    if missing: raise ValueError('Missing secrets: '+', '.join(sorted(missing)))
    content=root/'repository'
    if cmd=='create':
        if not content.is_dir() or not any(x.is_file() for x in content.rglob('*')): raise ValueError('Repository content is empty')
        create_repository(repo,owner)
    else:
        if not api(base)['private']: raise ValueError('Refusing to modify a public repository')
    permissions=api(base+'/actions/permissions'); was_enabled=permissions['enabled']
    api(base+'/actions/permissions','PUT',{'enabled':False})
    try:
        if cmd=='create':
            run('git','init','-b','main',cwd=content); run('git','add','--all',cwd=content); run('git','commit','-m','Initial commit',cwd=content)
            run('git','-c','credential.helper=','-c','credential.helper=!gh auth git-credential','push','https://github.com/'+repo+'.git','main',cwd=content)
            api(base,'PATCH',{'default_branch':'main'})
        apply(base,repo,cfg,values)
        diff=differences(cfg,snapshot(base))
        if diff: raise RuntimeError('Verification differences: '+', '.join(diff))
        api(base+'/actions/permissions','PUT',{'enabled':True if cmd=='create' else was_enabled})
    except Exception:
        print('Provisioning incomplete; Actions left disabled where possible. Inspect repository before resuming.',file=sys.stderr); raise
    print('Provisioned https://github.com/'+repo); return 0
