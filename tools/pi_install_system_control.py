"""Install the reviewed root-owned allowlist after explicit owner approval.

Run from the verified release as root, with --user renaud. Does not reboot or
restart any robot module; enables only a local Unix socket, never a TCP port.
"""
import argparse
import json
import os
import pwd
import grp
import re
import subprocess
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--user',required=True)
    args=parser.parse_args()
    if os.geteuid()!=0:parser.error('root required for installation')
    if not re.fullmatch('[a-z_][a-z0-9_-]*',args.user):parser.error('invalid local user')
    account=pwd.getpwnam(args.user);group=grp.getgrgid(account.pw_gid).gr_name
    if account.pw_uid==0:parser.error('select the unprivileged robot user')
    root=Path(__file__).resolve().parents[1]
    helper_dir=Path('/usr/local/lib/volpe-control')
    if helper_dir.is_symlink() or (helper_dir.exists() and (helper_dir.stat().st_uid!=0 or helper_dir.stat().st_mode&0o022)):
        raise RuntimeError('unsafe helper directory')
    state=Path('/var/lib/volpe-control')
    if state.is_symlink() or (state.exists() and (state.stat().st_uid!=0 or state.stat().st_mode&0o077)):
        raise RuntimeError('unsafe control state directory')
    targets={Path('/usr/local/lib/volpe-control/control.py'):(root/'tools/pi_system_control.py').read_bytes(),
        Path('/etc/volpe-control.json'):(json.dumps({'allowed_uid':account.pw_uid})+'\n').encode(),
        Path('/etc/systemd/system/volpe-control.socket'):(root/'systemd/volpe-control.socket').read_text().replace('@VOLPE_GROUP@',group).encode(),
        Path('/etc/systemd/system/volpe-control@.service'):(root/'systemd/volpe-control@.service').read_bytes()}
    # First install only; never overwrite a different existing installation.
    for target,body in targets.items():
        if target.is_symlink() or (target.exists() and target.read_bytes()!=body):
            raise RuntimeError('existing installation differs; review before replacing')
    for target,body in targets.items():
        target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
        if not target.exists():
            with target.open('xb') as output:output.write(body)
        os.chown(target,0,0);target.chmod(0o755 if target.name=='control.py' else 0o644)
    subprocess.run(['/usr/bin/systemd-analyze','verify','/etc/systemd/system/volpe-control.socket','/etc/systemd/system/volpe-control@.service'],check=True)
    subprocess.run(['/usr/bin/systemctl','daemon-reload'],check=True)
    subprocess.run(['/usr/bin/systemctl','enable','--now','volpe-control.socket'],check=True)
    print(json.dumps({'installed':True,'local_socket_only':True,'allowed_user':args.user,'robot_restarted':False}))

if __name__=='__main__':main()
