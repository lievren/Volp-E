"""Audited Core/mobile update, preserving configuration, firmware and display.

Run explicitly as root from a verified staged release. Never calls poweroff,
reboot, firmware tools, camera, microphone or network configuration commands.
The existing normal eyes startup policy applies when Core restarts.
"""
import argparse,ast,json,os,re,sqlite3,subprocess,sys,time
from pathlib import Path

BASE=Path('/home/renaud/volpe-embedded')
UNITS=('volpe-embedded-core.service','volpe-embedded-mobile.service')
HELPER=Path('/usr/local/lib/volpe-control/control.py')

def run(*args):return subprocess.run(list(args),check=True,capture_output=True,text=True,timeout=35)
def drop(unit):return Path('/etc/systemd/system')/(unit+'.d')/'50-audit-release.conf'
def atomic(path,data,mode):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.audit-tmp')
    if temp.exists() or path.is_symlink():raise RuntimeError('unsafe target')
    fd=os.open(str(temp),os.O_CREAT|os.O_EXCL|os.O_WRONLY,mode)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(temp,path);path.chmod(mode)
    finally:temp.unlink(missing_ok=True)

def restore(folder):
    plan=json.loads((folder/'plan.json').read_text())
    run('/usr/bin/systemctl','stop',*UNITS)
    for unit in UNITS:
        previous=folder/(unit+'.dropin')
        if previous.exists():atomic(drop(unit),previous.read_bytes(),0o644)
        else:drop(unit).unlink(missing_ok=True)
    atomic(HELPER,(folder/'control.py').read_bytes(),0o755)
    run('/usr/bin/systemctl','daemon-reload');run('/usr/bin/systemctl','start',*UNITS)
    return plan

def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--apply',action='store_true');g.add_argument('--rollback',type=Path)
    args=p.parse_args()
    if os.geteuid()!=0:p.error('root required')
    if args.rollback:
        folder=args.rollback.resolve()
        if folder.parent!=BASE.parent/'volpe-backups' or not folder.name.startswith('audit-deploy-') or folder.stat().st_uid!=0:p.error('unexpected rollback directory')
        restore(folder);print(json.dumps({'rolled_back':True,'folder':str(folder)}));return
    root=Path(__file__).resolve().parents[1]
    if root.parent!=BASE/'releases' or not re.fullmatch('[0-9a-f]{20}',root.name):p.error('expected immutable staged release')
    sys.path.insert(0,str(root))
    from tools.package_embedded import verify
    verify(root)
    ast.parse((root/'tools/pi_system_control.py').read_text())
    if not HELPER.is_file() or HELPER.is_symlink() or HELPER.stat().st_uid!=0:raise RuntimeError('review helper installation first')
    state=Path('/var/lib/volpe-control/actions.sqlite3')
    if state.exists():
        db=sqlite3.connect(state.as_uri()+'?mode=ro',uri=True,timeout=2)
        try:
            if db.execute("SELECT 1 FROM actions WHERE status IN ('scheduled','running','reboot_requested','poweroff_requested') LIMIT 1").fetchone():raise RuntimeError('system control action pending; deployment refused')
        finally:db.close()
    folder=BASE.parent/'volpe-backups'/('audit-deploy-'+time.strftime('%Y%m%d-%H%M%S'))
    folder.mkdir(mode=0o700)
    plan={'release':str(root),'units':list(UNITS),'firmware_changed':False,'configuration_changed':False}
    for unit in UNITS:
        data=drop(unit)
        if data.exists():(folder/(unit+'.dropin')).write_bytes(data.read_bytes())
        (folder/(unit+'.unit')).write_text(run('/usr/bin/systemctl','cat',unit,'--no-pager').stdout)
    (folder/'control.py').write_bytes(HELPER.read_bytes())
    (folder/'plan.json').write_text(json.dumps(plan))
    try:
        run('/usr/bin/systemctl','stop',*UNITS)
        for unit in UNITS:atomic(drop(unit),('[Service]\nWorkingDirectory='+str(root)+'\n').encode(),0o644)
        atomic(HELPER,(root/'tools/pi_system_control.py').read_bytes(),0o755)
        run('/usr/bin/systemctl','daemon-reload');run('/usr/bin/systemctl','start',*UNITS)
        from urllib.request import urlopen
        healthy=False
        for _ in range(20):
            try:
                with urlopen('http://127.0.0.1:8766/performance/state',timeout=2) as r:
                    healthy=isinstance(json.load(r).get('stats'),dict)
                if healthy:break
            except Exception:pass
            time.sleep(1)
        if not healthy:raise RuntimeError('new core did not become healthy')
        for unit in UNITS:run('/usr/bin/systemctl','is-active','--quiet',unit)
    except Exception:
        restore(folder);raise
    print(json.dumps({'deployed':True,'release':root.name,'rollback':str(folder),'display_restarted':False,'poweroff_tested':False}))

if __name__=='__main__':main()
