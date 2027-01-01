"""Unprivileged bounded shutdown preparation. Only the reviewed root helper powers off."""
import json,os,re,secrets,threading
from pathlib import Path
from .eyes import EyesError

STEPS=('reject_interactions','cancel_dialogue','microphone_off','playback_off','park_if_safe',
       'servo_stop','checkpoint_memory','sleep_animation','stop_vision','close_brain_databases',
       'stop_mouth','systemd_poweroff')

class PowerError(RuntimeError):
    def __init__(self,code):self.code=code;super().__init__(code)

def boot_id():
    try:return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    except OSError:return 'unavailable'

class PowerPreparation:
    def __init__(self,core,boot=boot_id):
        self.core,self.boot=core,boot;self.path=core.memory.path.parent/'poweroff-state.json'
        self._lock=threading.Lock();self._owner=threading.local();self.cancelled=threading.Event()
        self.failure = None
        self._failed_stops = set()
        self.active=False;self.phase='ready';self.request_id=None
        try:
            if self.path.is_symlink():raise ValueError()
            if self.path.exists():
                if self.path.stat().st_size>512:raise ValueError()
                d=json.loads(self.path.read_text())
                if (set(d)!={'active','boot','request_id'} or type(d['active']) is not bool
                        or not isinstance(d['boot'],str) or not 1<=len(d['boot'])<=80
                        or not isinstance(d['request_id'],str) or not re.fullmatch('[0-9a-f]{32}',d['request_id'])):raise ValueError()
                self.active=d['active'] and d['boot']==self.boot()
                if self.active:self.request_id=d['request_id'];self.phase='latched'
        except (OSError,ValueError,TypeError):self.active=True;self.phase='error'

    def snapshot(self):return {'active':self.active,'phase':self.phase,'request_id':self.request_id,'failure':self.failure}

    def guard(self,command):
        if self.active and command not in {'STOP','STATUS','CAPS'}:
            if not getattr(self._owner,'allowed',False) or self.cancelled.is_set():raise PowerError('shutdown_in_progress')

    def cancel_motion(self):self.cancelled.set()

    def prepare(self,request_id,simulate=False):
        if not isinstance(request_id,str) or not re.fullmatch('[0-9a-f]{32}',request_id) or type(simulate) is not bool:
            raise ValueError('invalid shutdown preparation')
        if simulate:return {'ok':True,'simulated':True,'steps':list(STEPS),'powered_off':False}
        if not self._lock.acquire(False):raise PowerError('shutdown_busy')
        try:
            retry = self.active
            if retry:
                if request_id == self.request_id and self.phase == 'prepared':
                    return {'ok':True,'prepared':True,'duplicate':True,'servo_stop_confirmed':True,'powered_off':False}
                # Only a fresh operator request can retry an unconfirmed STOP.
                # Corrupt markers, restarts and persistence failures stay latched.
                if (self.phase != 'error' or self.failure != 'shutdown_servo_stop_unconfirmed'
                        or request_id in self._failed_stops):
                    raise PowerError('shutdown_in_progress')
            self.failure = None
            temp=self.path.with_name(self.path.name+'.tmp-'+secrets.token_hex(4))
            try:
                fd=os.open(str(temp),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                with os.fdopen(fd,'w') as f:
                    json.dump({'active':True,'boot':self.boot(),'request_id':request_id},f)
                    f.flush();os.fsync(f.fileno())
                os.replace(temp,self.path)
            finally:temp.unlink(missing_ok=True)
            with self.core._interrupt_lock:
                self.active=True;self.request_id=request_id;self.phase='preparing';self.cancelled.clear()
            self.core.gaze.control(enabled=False,mode='MANUAL')
            self.core.interrupt();self.core.voice_session.stop();self.core.audio.disable_microphone()
            self.core.set_initiatives(False)
            parked=False
            try:
                # Never start or wake for shutdown. A fresh retry is STOP-only.
                if (not retry and not self.core.servos.active and not self.core.sleep_mode.active
                        and self.core.eyes.status in {'connected','simulated'}
                        and self.core.eyes.firmware_mode in {'IDLE','TRACKING','INTERACTION'}):
                    with self.core.eyes._lock:
                        if not self.cancelled.is_set():
                            self._owner.allowed=True
                            try:self.core.eyes.neutral()
                            finally:self._owner.allowed=False
                    parked=not self.cancelled.wait(3.5)
            finally:
                try:
                    if self.core.eyes.stop()!='OK:STOP':raise PowerError('shutdown_servo_stop_unconfirmed')
                except EyesError:raise PowerError('shutdown_servo_stop_unconfirmed') from None
            checkpoint=self.core.memory.checkpoint_history()
            if self.core.mouth is not None:self.core.mouth.set_state('tired',duration=5)
            self.phase='prepared'
            return {'ok':True,'prepared':True,'parked':parked,'servo_stop_confirmed':True,
                    'memory_checkpoint':checkpoint,'powered_off':False}
        except PowerError as exc:
            if exc.code != 'shutdown_in_progress':
                self.phase = 'error'
                self.failure = exc.code
                if exc.code == 'shutdown_servo_stop_unconfirmed':
                    self._failed_stops.add(request_id)
            raise
        except (OSError,ValueError):
            self.phase = 'error'
            self.failure = 'shutdown_persistence_failed'
            raise PowerError(self.failure) from None
        except BaseException:
            self.phase = 'error'
            self.failure = 'shutdown_prepare_failed'
            raise
        finally:self._lock.release()
