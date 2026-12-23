"""Unprivileged client of the root-owned local system control socket."""
import json
import os
import re
import socket
import struct
from pathlib import Path

SOCKET=Path('/run/volpe-control/control.sock')
TARGETS={'pi','brain','mouth','vision','mobile','shutdown'}
POWER_OFF={'pi','brain','vision'}

class SystemControlError(RuntimeError):
    def __init__(self,code):self.code=code;super().__init__(code)

class SystemControl:
    def __init__(self,path=SOCKET):self.path=Path(path)

    def _call(self,payload):
        if not hasattr(socket,'AF_UNIX') or not self.path.exists():raise SystemControlError('control_not_installed')
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as wire:
                wire.settimeout(4);wire.connect(str(self.path))
                if os.name=='posix':
                    _,uid,_=struct.unpack('3i',wire.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    if uid!=0:raise SystemControlError('control_peer_invalid')
                wire.sendall(json.dumps(payload).encode()+b'\n');wire.shutdown(socket.SHUT_WR)
                body=bytearray()
                while not body.endswith(b'\n') and len(body)<=32768:
                    part=wire.recv(4096)
                    if not part:break
                    body.extend(part)
                if len(body)>32768:raise ValueError()
                value=json.loads(body)
                if not isinstance(value,dict) or type(value.get('ok')) is not bool:raise ValueError()
                if not value['ok']:
                    code=value.get('code','')
                    if code not in {'control_busy','control_rate_limited','control_id_conflict','control_power_off_required','control_schedule_failed','control_invalid_request','control_forbidden','control_prepare_failed'}:code='control_unavailable'
                    raise SystemControlError(code)
                return value
        except (OSError,ValueError):raise SystemControlError('control_unavailable') from None

    def status(self):
        try:return self._call({'op':'status'})
        except SystemControlError as error:return {'ok':True,'available':False,'reason':error.code,'jobs':[]}

    def schedule(self,payload):
        if (not isinstance(payload,dict) or set(payload)!={'target','request_id','confirmed','power_off_confirmed'}
                or type(payload['target']) is not str or payload['target'] not in TARGETS
                or not isinstance(payload['request_id'],str) or not re.fullmatch('[0-9a-f]{32}',payload['request_id'])
                or payload['confirmed'] is not True or type(payload['power_off_confirmed']) is not bool):
            raise SystemControlError('control_invalid_request')
        if payload['target'] in POWER_OFF and not payload['power_off_confirmed']:raise SystemControlError('control_power_off_required')
        return self._call({'op':'schedule',**payload})
