"""Quarantine unused embedded releases; never delete or alter system packages.

Run --plan first. --apply rechecks live units, their JSON configurations,
symlinks and process working directories. --restore refuses to overwrite.
Backups stay private, on this Pi: this is not protection against SD failure.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

RELEASE = re.compile(r'^[a-f0-9]{20}$')


def references(base, units, process_root=Path('/proc')):
    base=Path(base).resolve();prefix=re.compile(re.escape(str(base/'releases'))+r'[\\/]([a-f0-9]{20})(?:[\\/]|\b)')
    protected=set();snapshots={}
    for unit in units:
        unit=Path(unit);text=unit.read_text(encoding='utf-8')
        snapshots[str(unit)]=hashlib.sha256(text.encode()).hexdigest()
        protected.update(prefix.findall(text))
        for name in re.findall(r'--config\s+(\S+)',text):
            cfg=Path(name.strip('"'))
            # Only configuration JSON, never EnvironmentFile credentials.
            if cfg.suffix!='.json':continue
            data=cfg.read_text(encoding='utf-8');parsed=json.loads(data)
            snapshots[str(cfg)]=hashlib.sha256(data.encode()).hexdigest()
            def collect(value):
                if isinstance(value,str):protected.update(prefix.findall(value))
                elif isinstance(value,dict):
                    for child in value.values():collect(child)
                elif isinstance(value,list):
                    for child in value:collect(child)
            collect(parsed)
    for link in base.iterdir():
        if link.is_symlink():protected.update(prefix.findall(str(link.resolve())))
    if process_root.exists():
        for proc in process_root.iterdir():
            if not proc.name.isdigit():continue
            try:protected.update(prefix.findall(str((proc/'cwd').resolve(strict=True))))
            except (OSError,RuntimeError):pass
    # Shared virtual environments can be linked from another release.
    for link in (base/'releases').glob('*/.venv'):
        if link.is_symlink():protected.update(prefix.findall(str(link.resolve())))
    return protected,snapshots


def private_backup(path):
    path=Path(path).absolute()
    if path.is_symlink() or path.resolve()!=path:raise ValueError('backup must be a real absolute directory')
    path.mkdir(mode=0o700,parents=True,exist_ok=True);path.chmod(0o700)
    return path


def plan(base, backup, units, *, keep=(), process_root=Path('/proc')):
    base=Path(base).resolve();backup=private_backup(backup)
    if backup.is_relative_to(base):raise ValueError('quarantine must be outside the installation')
    protected,snapshots=references(base,units,process_root)
    if not protected:raise ValueError('no live release identified; refusing cleanup')
    if any(not RELEASE.fullmatch(k) for k in keep):raise ValueError('invalid retained release')
    protected.update(keep)
    moves=[]
    for src in sorted((base/'releases').iterdir()):
        if src.is_symlink() or not src.is_dir() or not RELEASE.fullmatch(src.name) or src.name in protected:continue
        moves.append({'source':str(src),'destination':str(backup/'releases'/src.name)})
    return {'format':1,'base':str(base),'backup':str(backup),'units':[str(Path(u).resolve()) for u in units],
            'snapshots':snapshots,'keep':sorted(set(keep)),'protected':sorted(protected),'moves':moves,'applied':[]}


def execute(data, *, restore=False, process_root=Path('/proc'), save=lambda _:None):
    if data.get('format')!=1:raise ValueError('invalid plan')
    base=Path(data['base']).resolve();backup=private_backup(data['backup'])
    if backup.is_relative_to(base):raise ValueError('unsafe quarantine')
    protected,snapshots=references(base,data['units'],process_root)
    protected.update(data['keep'])
    if not restore and snapshots!=data['snapshots']:raise ValueError('live configuration changed; regenerate plan')
    # Validate EVERY path before the first mutation. Never follow a release link.
    for move in data['moves']:
        src,dst=Path(move['source']),Path(move['destination'])
        if (src.parent!=base/'releases' or not RELEASE.fullmatch(src.name)
                or dst!=backup/'releases'/src.name or src.is_symlink() or dst.is_symlink()
                or src.resolve()!=src or dst.resolve()!=dst):raise ValueError('unsafe release path')
        if not restore and src.name in protected:raise ValueError('release became referenced')
    for move in reversed(data['moves']) if restore else data['moves']:
        src,dst=Path(move['source']),Path(move['destination'])
        if restore:
            if src.name not in data['applied']:continue
            if src.exists():raise FileExistsError('restore would overwrite '+src.name)
            dst.rename(src);data['applied'].remove(src.name)
        else:
            if src.name in data['applied']:continue
            if dst.exists():raise FileExistsError('quarantine destination exists')
            dst.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            src.rename(dst);data['applied'].append(src.name)
        save(data)  # Persist each completed move so an interruption is reviewable.
    return data


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--plan',type=Path);action.add_argument('--apply',type=Path);action.add_argument('--restore',type=Path)
    parser.add_argument('--base',type=Path,default=Path.home()/'volpe-embedded')
    parser.add_argument('--backup',type=Path);parser.add_argument('--keep',action='append',default=[])
    args=parser.parse_args()
    if os.name!='posix' or os.geteuid()==0:
        parser.error('run as the normal Linux robot user, without sudo')
    os.umask(0o077)
    def save(data):
        p=args.plan or args.apply or args.restore
        tmp=p.with_name(p.name+'.tmp');tmp.write_text(json.dumps(data,indent=2),encoding='utf-8');tmp.replace(p)
    if args.plan:
        if args.backup is None or args.plan.exists():parser.error('new plan and backup directory required')
        units=[Path('/etc/systemd/system')/('volpe-embedded-'+n+'.service') for n in ('core','mouth','vision','mobile')]
        data=plan(args.base,args.backup,units,keep=args.keep);save(data)
    else:
        p=args.apply or args.restore;data=json.loads(p.read_text(encoding='utf-8'))
        execute(data,restore=bool(args.restore),save=save)
    print(json.dumps({'protected':data['protected'],'planned_releases':len(data['moves']),'quarantined_releases':len(data['applied']),'deleted_files':0}))


if __name__=='__main__':main()
