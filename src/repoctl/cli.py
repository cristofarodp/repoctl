"""Command-line argument parsing and dispatch."""
import argparse
import sys
import tempfile
from pathlib import Path as P
from .github import api, resolve_repo
from .templates import template_source
from .config import load, differences, input_values
from .state import snapshot
from .exporter import export_repository
from .provision import provision

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('create','apply','plan','verify','export'):
        s=sub.add_parser(cmd); s.add_argument('repo')
        if cmd=='export':
            s.add_argument('--output',required=True,type=P)
            s.add_argument('--format',choices=('tarball','directory'),default='tarball',help='Output format (default: tarball)')
        else: s.add_argument('--template',required=True,help='Local archive or OWNER/REPO[@REF]:DIRECTORY')
        if cmd != 'export': s.add_argument('--env-file','--secrets',dest='secrets',type=P,help='Dotenv file containing variable and secret values')
    a=p.parse_args(); owner=api('user')['login']; repo=resolve_repo(a.repo,owner)
    base='repos/'+repo
    with tempfile.TemporaryDirectory() as tmp:
        root=P(tmp)
        if a.cmd == 'export':
            return export_repository(base, root, a.output, a.format)
        root = template_source(a.template, root)
        cfg = load(root)
        if a.cmd in ('plan', 'verify'):
            values = input_values(cfg, a.secrets, require_secrets=False) if a.secrets is not None else None
            diff = differences(cfg, snapshot(base), values)
            print('\n'.join(diff) if diff else ('Managed configuration matches (secret names only).' if values is not None else 'Managed configuration matches (variable and secret names only).'))
            return int(a.cmd == 'verify' and bool(diff))
        return provision(a.cmd, repo, owner, base, root, cfg, a.secrets)


def cli():
    try:
        return main()
    except (RuntimeError, ValueError, OSError, KeyError, TypeError) as e:
        print('Error:', e, file=sys.stderr)
        return 1
