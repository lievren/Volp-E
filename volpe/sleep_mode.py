"""Persistent operator sleep latch. Firmware owns closure and physical bounds."""
import json,os,secrets,threading
from .eyes import EyesError
from .servo_maintenance import ServoMaintenanceError


class SleepMode:
    def __init__(self,core,settle_seconds=1.1):
        self.core=core;self.settle_seconds=settle_seconds
        self._lock=threading.RLock();self._owner=threading.local();self._cancelled=threading.Event()
        self.path=core.memory.path.parent/'sleep-state.json'
        self.active=False;self.resume_gaze=False;self.phase='awake';self.last_error=''
        try:
            if self.path.is_symlink():raise ValueError('unsafe sleep state')
            if self.path.exists():
                if self.path.stat().st_size>256:raise ValueError('oversized sleep state')
                d=json.loads(self.path.read_text())
                if set(d)!={'active','resume_gaze'} or any(type(v) is not bool for v in d.values()):raise ValueError('invalid sleep state')
                self.active=d['active'];self.resume_gaze=d['resume_gaze'];self.phase='latched' if self.active else 'awake'
        except (OSError,ValueError,TypeError):
            self.active=True;self.phase='error';self.last_error='sleep_state_unreadable'

    def snapshot(self):
        with self._lock:return {'active':self.active,'phase':self.phase,'last_error':self.last_error,
            'supported':self.core.eyes.enabled and self.core.eyes.firmware_version=='0.14'}

    def _persist(self,active):
        temp=self.path.with_name(self.path.name+'.tmp-'+secrets.token_hex(4))
        try:
            fd=os.open(str(temp),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as f:json.dump({'active':active,'resume_gaze':self.resume_gaze},f)
            os.replace(temp,self.path)
        except OSError:raise ServoMaintenanceError('sleep_state_unwritable') from None
        finally:
            try:temp.unlink(missing_ok=True)
            except OSError:pass

    def cancel(self):
        with self._lock:
            self._cancelled.set()
            if self.active:self.phase='stopped'

    def guard(self,command):
        if self.active and command not in {'STOP','STATUS','CAPS'}:
            if not getattr(self._owner,'allowed',False):raise ServoMaintenanceError('robot_sleeping')
            if self._cancelled.is_set():raise ServoMaintenanceError('sleep_interrupted')

    def _step(self,function,cancelled):
        with self.core.eyes._lock:
            if cancelled.is_set():raise ServoMaintenanceError('sleep_interrupted')
            self._owner.allowed=True
            try:result=function()
            finally:self._owner.allowed=False
            if cancelled.is_set():raise ServoMaintenanceError('sleep_interrupted')
            return result

    def control(self,action):
        if self.core.power.active:raise ServoMaintenanceError('shutdown_in_progress')
        if type(action) is not str or action not in {'sleep','wake'}:raise ValueError('invalid sleep action')
        if self.core.eyes.firmware_version!='0.14' or not self.core.eyes.enabled:
            raise ServoMaintenanceError('sleep_firmware_required')
        if not self.core.servos.action_lock.acquire(False):raise ServoMaintenanceError('maintenance_busy')
        try:
            if self.core.servos.active:raise ServoMaintenanceError('servo_maintenance')
            with self._lock:
                if action=='wake' and not self.active:return self.snapshot()
                if action=='sleep' and self.active and self.phase=='sleeping':return self.snapshot()
                if not self.active:self.resume_gaze=bool(self.core.gaze.snapshot()['enabled'])
                self._persist(True);self.active=True
                self.phase='closing' if action=='sleep' else 'waking';self.last_error=''
                cancelled=self._cancelled=threading.Event()
            self.core.gaze.control(enabled=False,mode='MANUAL')
            self.core.interrupt();self.core.voice_session.stop();self.core.audio.disable_microphone()
            if hasattr(self.core, 'companion'):
                self.core.companion.note_mood(None)
            self.core.set_initiatives(False)
            self._step(self.core.eyes.connect,cancelled)
            if self.core.eyes.firmware_mode=='STOP':self._step(self.core.eyes.start,cancelled)
            if action=='sleep':
                self._step(lambda:self.core.eyes.command('MODE:SLEEP'),cancelled)
                if cancelled.wait(self.settle_seconds):raise ServoMaintenanceError('sleep_interrupted')
                if self._step(self.core.eyes.get_status,cancelled)!='STATUS:SLEEP':raise ServoMaintenanceError('sleep_unconfirmed')
                with self._lock:self.phase='sleeping'
            else:
                if self.core.eyes.firmware_mode=='SLEEP':self._step(lambda:self.core.eyes.command('MODE:WAKE'),cancelled)
                with self.core.eyes._lock:
                    if cancelled.is_set():raise ServoMaintenanceError('sleep_interrupted')
                    self._persist(False);self.active=False;self.phase='awake'
                with self.core.gaze._lock:
                    if cancelled.is_set():raise ServoMaintenanceError('sleep_interrupted')
                    self.core.gaze.control(enabled=self.resume_gaze,mode='TRACKING' if self.resume_gaze else 'IDLE',resume=True)
            return self.snapshot()
        except (EyesError,ServoMaintenanceError) as exc:
            if self.active:
                # A failed persistence/ACK after wake must not leave IDLE running.
                if self.core.eyes.status in {'connected','simulated'}:
                    try:self.core.eyes.stop()
                    except EyesError:pass
                with self._lock:self.phase='error';self.last_error=exc.code if isinstance(exc,ServoMaintenanceError) else 'sleep_unconfirmed'
            if isinstance(exc,EyesError):raise ServoMaintenanceError('sleep_unconfirmed') from None
            raise
        finally:self.core.servos.action_lock.release()
