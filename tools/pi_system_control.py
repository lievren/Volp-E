#!/usr/bin/python3 -I
"""Root-owned socket-activated allowlist. Never imports the robot's user-writable code.

Install only after review. Tests inject a temporary store and fake subprocesses.
Only fixed loopback preparation; no shell, serial, firmware or arbitrary units.
"""
import json
import os
import re
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from pathlib import Path

HELPER='/usr/local/lib/volpe-control/control.py'
DATA=Path('/var/lib/volpe-control')
CONFIG=Path('/etc/volpe-control.json')
TARGETS={'pi':None,'brain':'volpe-embedded-core.service','mouth':'volpe-embedded-mouth.service',
         'vision':'volpe-embedded-vision.service','mobile':'volpe-embedded-mobile.service','shutdown':None}
POWER_OFF={'pi','brain','vision'}

class ControlError(Exception):
    def __init__(self,code):self.code=code;super().__init__(code)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def prepare_shutdown(request_id):
    request=Request('http://127.0.0.1:8766/power/prepare',data=json.dumps({'request_id':request_id,'simulate':False}).encode(),headers={'Content-Type':'application/json'})
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=25) as response:
        data=json.loads(response.read(4097))
    if not isinstance(data,dict) or data.get('prepared') is not True or data.get('servo_stop_confirmed') is not True:
        raise ControlError('control_prepare_failed')
    return data

def boot_id():return Path('/proc/sys/kernel/random/boot_id').read_text().strip()

class ControlStore:
    def __init__(self,root=DATA,runner=subprocess.run,clock=time.time,boot=boot_id,prepare=prepare_shutdown):
        self.runner,self.clock,self.boot=runner,clock,boot
        self.prepare=prepare
        root=Path(root);root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.db=sqlite3.connect(str(root/'actions.sqlite3'),timeout=2,check_same_thread=False)
        self.lock=threading.RLock()
        self.db.execute('CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY,target TEXT,status TEXT,at REAL,boot TEXT,error TEXT)')
        self.db.commit()

    def status(self):
        with self.lock,self.db:
            self.db.execute("UPDATE actions SET status='completed' WHERE target='pi' AND status IN ('running','reboot_requested') AND boot!=?",(self.boot(),))
            # A module operation killed by a host reboot has an unknown result.
            self.db.execute("UPDATE actions SET status='interrupted',error='host_restarted' WHERE target!='pi' AND status IN ('scheduled','running') AND boot!=?",(self.boot(),))
            self.db.execute("UPDATE actions SET status='interrupted',error='host_restarted' WHERE status='scheduled' AND boot!=?",(self.boot(),))
            self.db.execute("UPDATE actions SET status='failed',error='control_expired' WHERE status IN ('scheduled','running') AND at<?",(self.clock()-120,))
            self.db.execute("UPDATE actions SET status='failed',error='reboot_not_observed' WHERE status='reboot_requested' AND at<?",(self.clock()-120,))
            self.db.execute("UPDATE actions SET status='power_cycle_observed',error='shutdown_completion_not_inferred' WHERE target='shutdown' AND status='poweroff_requested' AND boot!=?",(self.boot(),))
            self.db.execute("UPDATE actions SET status='unconfirmed',error='poweroff_not_observed' WHERE status='poweroff_requested' AND at<?",(self.clock()-120,))
            rows=self.db.execute('SELECT id,target,status,at,error FROM actions ORDER BY at DESC LIMIT 10').fetchall()
        return [{'request_id':r[0],'target':r[1],'status':r[2],'at':r[3],'error':r[4]} for r in rows]

    def schedule(self,target,request_id,power_off=False):
        if target not in TARGETS or not isinstance(request_id,str) or not re.fullmatch('[0-9a-f]{32}',request_id):
            raise ControlError('control_invalid_request')
        if target in POWER_OFF and power_off is not True:raise ControlError('control_power_off_required')
        self.status()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                old=self.db.execute('SELECT target,status FROM actions WHERE id=?',(request_id,)).fetchone()
                if old:
                    if old[0]!=target:raise ControlError('control_id_conflict')
                    self.db.rollback();return {'request_id':request_id,'target':target,'status':old[1],'duplicate':True}
                if self.db.execute("SELECT 1 FROM actions WHERE status IN ('scheduled','running','reboot_requested','poweroff_requested') LIMIT 1").fetchone():
                    raise ControlError('control_busy')
                if self.db.execute('SELECT COUNT(*) FROM actions WHERE at>?',(self.clock()-60,)).fetchone()[0]>=3:
                    raise ControlError('control_rate_limited')
                self.db.execute('INSERT INTO actions VALUES(?,?,?,?,?,?)',(request_id,target,'scheduled',self.clock(),self.boot(),''))
                self.db.execute('DELETE FROM actions WHERE id NOT IN (SELECT id FROM actions ORDER BY at DESC LIMIT 50)')
                self.db.commit()
            except BaseException:self.db.rollback();raise
        command=['/usr/bin/systemd-run','--collect','--unit=volpe-control-'+request_id,'--on-active=3s',
            '--timer-property=AccuracySec=1s','--property=NoNewPrivileges=yes',
            '--property=ProtectHome=yes','--property=ProtectSystem=strict',
            '--property=ReadWritePaths=/var/lib/volpe-control','--property=RestrictAddressFamilies=AF_UNIX AF_INET',
            '--property=CapabilityBoundingSet=','--property=PrivateTmp=yes','--property=MemoryMax=40M',
            '--property=TasksMax=4',
            '--property=RuntimeMaxSec=100s',HELPER,'execute',request_id]
        try:self.runner(command,check=True,capture_output=True,timeout=3)
        except (OSError,subprocess.SubprocessError):
            self._set(request_id,'failed','control_schedule_failed');raise ControlError('control_schedule_failed') from None
        return {'request_id':request_id,'target':target,'status':'scheduled','delay_seconds':3}

    def _set(self,request_id,status,error=''):
        with self.lock,self.db:self.db.execute('UPDATE actions SET status=?,error=? WHERE id=?',(status,error,request_id))

    def execute(self,request_id):
        if not re.fullmatch('[0-9a-f]{32}',request_id):raise ControlError('control_invalid_request')
        self.status()  # Reject delayed timers even when no client has polled since scheduling.
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            row=self.db.execute('SELECT target,status FROM actions WHERE id=?',(request_id,)).fetchone()
            if not row or row[0] not in TARGETS:self.db.rollback();raise ControlError('control_unknown_job')
            if row[1]!='scheduled':self.db.rollback();return
            self.db.execute("UPDATE actions SET status='running' WHERE id=?",(request_id,));self.db.commit()
        target=row[0]
        if target=='shutdown':
            try:
                self.prepare(request_id)
                self.runner(['/usr/bin/systemctl','stop','volpe-embedded-vision.service','volpe-embedded-core.service'],check=True,capture_output=True,timeout=45)
                self.runner(['/usr/bin/systemctl','stop','volpe-embedded-mouth.service'],check=True,capture_output=True,timeout=10)
                self._set(request_id,'poweroff_requested')
                self.runner(['/usr/bin/systemctl','poweroff','--no-block'],check=True,capture_output=True,timeout=3)
            except Exception:self._set(request_id,'failed','control_prepare_failed')
            return
        if target=='pi':self._set(request_id,'reboot_requested');command=['/usr/bin/systemctl','reboot']
        else:command=['/usr/bin/systemctl','restart',TARGETS[target]]
        try:self.runner(command,check=True,capture_output=True,timeout=45)
        except (OSError,subprocess.SubprocessError):self._set(request_id,'failed','control_execution_failed');return
        if target!='pi':self._set(request_id,'completed')

    def close(self):self.db.close()

def dispatch(store,payload):
    if not isinstance(payload,dict):raise ControlError('control_invalid_request')
    if payload=={'op':'status'}:return {'ok':True,'available':True,'jobs':store.status()}
    if (set(payload)!={'op','target','request_id','confirmed','power_off_confirmed'}
            or payload['op']!='schedule' or payload['confirmed'] is not True
            or type(payload['power_off_confirmed']) is not bool or type(payload['target']) is not str):
        raise ControlError('control_invalid_request')
    return {'ok':True,**store.schedule(payload['target'],payload['request_id'],payload['power_off_confirmed'])}

def serve(store):
    info=CONFIG.stat()
    if CONFIG.is_symlink() or info.st_uid!=0 or info.st_mode&0o022:raise ControlError('control_installation_invalid')
    allowed=json.loads(CONFIG.read_text())['allowed_uid']
    connection=socket.socket(fileno=os.dup(0))
    try:
        _,uid,_=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid not in {0,allowed}:raise ControlError('control_forbidden')
    finally:connection.close()
    body=sys.stdin.buffer.readline(2049)
    if len(body)>2048 or not body.endswith(b'\n'):raise ControlError('control_invalid_request')
    return dispatch(store,json.loads(body))

def main():
    store=None
    try:
        if os.name!='posix' or os.geteuid()!=0:raise ControlError('control_root_required')
        if DATA.is_symlink() or (DATA.exists() and (DATA.stat().st_uid!=0 or DATA.stat().st_mode&0o077)):
            raise ControlError('control_installation_invalid')
        if (DATA/'actions.sqlite3').is_symlink():raise ControlError('control_installation_invalid')
        store=ControlStore()
        if sys.argv[1:]==['serve']:result=serve(store)
        elif len(sys.argv)==3 and sys.argv[1]=='execute':store.execute(sys.argv[2]);result={'ok':True}
        else:raise ControlError('control_invalid_request')
    except ControlError as error:result={'ok':False,'code':error.code}
    except Exception:result={'ok':False,'code':'control_internal_error'}
    finally:
        if store is not None:store.close()
    print(json.dumps(result),flush=True)

if __name__=='__main__':main()
