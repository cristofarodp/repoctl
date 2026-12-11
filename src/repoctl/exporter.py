"""Export repository content and configuration."""
import shutil
from .github import run
from .files import write, extract
from .state import snapshot
from .templates import export_output

def export_repository(base, root, output, fmt):
    if output.exists() or output.is_symlink(): raise ValueError('Output already exists: '+str(output))
    cfg=snapshot(base)
    variables=cfg['variables']
    cfg['variables']={'repository':sorted(variables['repository']), 'environments':{env:sorted(items) for env,items in variables['environments'].items()}}
    write(root/'manifest.json',{'schema_version':1})
    (root/'config'/'rulesets').mkdir(parents=True)
    for k in ('repository','environments','variables','secrets'): write(root/'config'/f'{k}.json',cfg[k])
    for i,r in enumerate(cfg['rulesets']): write(root/'config'/'rulesets'/f'{i:03}.json',r)
    content=root/'repository'; content.mkdir()
    archive=run('gh','api',base+'/tarball'); src=root/'source.tar.gz'; src.write_bytes(archive)
    unpack=root/'unpack'; unpack.mkdir(); extract(src,unpack)
    dirs=list(unpack.iterdir())
    if len(dirs)!=1 or not dirs[0].is_dir(): raise ValueError('Unexpected GitHub archive structure')
    for item in dirs[0].iterdir(): shutil.move(str(item),content/item.name)
    export_output(root,output,fmt)
    print('Exported',output); return 0

