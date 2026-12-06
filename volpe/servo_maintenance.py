"""Group neutral through calibrated firmware intentions; no direct PWM."""
import threading
import json
import os
import secrets

from .eyes import EyesError


class ServoMaintenanceError(RuntimeError):
    def __init__(self, code):
        self.code=code
        super().__init__(code)


class ServoMaintenance:
    def __init__(self, core, settle_seconds=.75):
        self.core=core
        self.action_lock=threading.Lock()
        self._state_lock=threading.RLock()
        self._owner=threading.local()
        self._cancelled=threading.Event()
        self.active=False
        self.phase='off'
        self.last_error=''
        self.settle_seconds=settle_seconds
        self._marker=core.memory.path.parent/'servo-maintenance.json'
        try:
            if self._marker.is_symlink():raise ValueError('unsafe marker')
            if self._marker.exists():
                if self._marker.stat().st_size>256:raise ValueError('oversized marker')
                data=json.loads(self._marker.read_text())
                if set(data)!={'active'} or type(data['active']) is not bool:raise ValueError('invalid marker')
                self.active=data['active']
                if self.active:self.phase='needs_check'
        except (OSError,ValueError,TypeError):
            self.active=True;self.phase='error';self.last_error='maintenance_state_unreadable'

    def _persist(self, active):
        path=self._marker.with_name(self._marker.name+'.tmp-'+secrets.token_hex(4))
        try:
            fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as output:json.dump({'active':active},output)
            os.replace(path,self._marker)
        except OSError:
            raise ServoMaintenanceError('maintenance_state_unwritable') from None
        finally:
            try:path.unlink(missing_ok=True)
            except OSError:pass

    def snapshot(self):
        with self._state_lock:
            return {'active':self.active,'phase':self.phase,'last_error':self.last_error,
                    'neutral_supported':self.core.eyes.enabled and self.core.eyes.firmware_version in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'},
                    'position_feedback':False,'vertical_enabled':self.core.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'},
                    'channels':[0,1,2,3,4,5] if self.core.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'} else [0,1,2,4,5]}

    def cancel(self):
        """Called before STOP waits for serial. Never acquire the action lock."""
        with self._state_lock:
            self._cancelled.set()
            if self.active:self.phase='stop_requested'

    def _step(self, function, cancelled):
        # Check again under the same driver's serial lock. A STOP observer can
        # cancel us while it waits for an in-flight handshake/ACK to finish.
        with self.core.eyes._lock:
            if cancelled.is_set():raise ServoMaintenanceError('maintenance_interrupted')
            self._owner.allowed=True
            try:result=function()
            finally:self._owner.allowed=False
            if cancelled.is_set():raise ServoMaintenanceError('maintenance_interrupted')
            return result

    def guard_intent(self, command):
        if self.active and command not in {'STATUS','CAPS','STOP'}:
            if not getattr(self._owner,'allowed',False):raise ServoMaintenanceError('servo_maintenance')
            if self._cancelled.is_set():raise ServoMaintenanceError('maintenance_interrupted')

    def _disable_tracking(self):
        gaze=self.core.gaze
        if gaze is not None:
            gaze.control(enabled=False,mode='MANUAL')

    def control(self, action, *, mechanisms_clear=False):
        if action not in {'neutral','release','finish'}:
            raise ValueError('unsupported maintenance action')
        if action=='neutral' and mechanisms_clear is not True:
            raise ValueError('mechanisms clearance must be confirmed')
        if action=='neutral' and getattr(self.core,'calibration',None) is not None and self.core.calibration.snapshot()['active']:
            raise ServoMaintenanceError('calibration_busy')
        if action=='neutral' and self.core.sleep_mode.active:raise ServoMaintenanceError('robot_sleeping')
        if action=='release':
            # Priority path: invalidate a positioning sequence before any join
            # or serial wait. A failed STOP is not silently retried/replayed.
            with self._state_lock:self.active=True
            self.cancel()
            persistence_error=None
            self.core.interrupt()
            if self.core.gaze is not None:
                with self.core.gaze._lock:
                    self.core.gaze.tracker.stopped=True
                    self.core.gaze.tracker.epoch+=1
            try:
                if not self.core.eyes.enabled:raise EyesError('disabled')
                self.core.eyes.stop()
            except EyesError:
                with self._state_lock:self.phase='error';self.last_error='servo_stop_unconfirmed'
                raise ServoMaintenanceError('servo_stop_unconfirmed') from None
            finally:
                # Do not delay hardware STOP behind capture joins or SD writes.
                self.core.voice_session.stop()
                self.core.audio.disable_microphone()
                try:self._persist(True)
                except ServoMaintenanceError as error:persistence_error=error
            with self._state_lock:self.phase='released';self.last_error=''
            if persistence_error:
                with self._state_lock:self.last_error=persistence_error.code
                raise persistence_error
            return self.snapshot()
        if not self.action_lock.acquire(False):raise ServoMaintenanceError('maintenance_busy')
        locked=False
        try:
            if (self.core.voice_session.snapshot()['active'] or self.core.audio.listening_status()['microphone_enabled']
                    or self.core.audio.output_busy()):
                raise ServoMaintenanceError('stop_conversation_for_maintenance')
            if not self.core._conversation.acquire(False):raise ServoMaintenanceError('maintenance_busy')
            locked=True
            if action=='finish':
                self.control('release')
                if self.core.gaze is not None:self.core.gaze.control(enabled=False,mode='IDLE')
                self._persist(False)
                with self._state_lock:self.active=False;self.phase='off'
                return self.snapshot()
            if not self.core.eyes.enabled:raise ServoMaintenanceError('servo_unavailable')
            if self.core.eyes.firmware_version not in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'}:raise ServoMaintenanceError('maintenance_firmware_unsupported')
            with self._state_lock:
                self.active=True;self.phase='positioning';self.last_error=''
                cancelled=self._cancelled=threading.Event()
            self._persist(True)
            self._disable_tracking()
            self._step(self.core.eyes.connect,cancelled)
            if self.core.eyes.firmware_mode=='STOP':self._step(self.core.eyes.start,cancelled)
            self._step(self.core.eyes.interaction,cancelled)
            self._step(self.core.eyes.neutral,cancelled)
            settle=max(self.settle_seconds,3.5) if self.core.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'} and self.settle_seconds>0 else self.settle_seconds
            if cancelled.wait(settle):raise ServoMaintenanceError('maintenance_interrupted')
            with self._state_lock:
                if cancelled.is_set():raise ServoMaintenanceError('maintenance_interrupted')
                self.phase='holding'
            return self.snapshot()
        except EyesError:
            with self._state_lock:self.phase='error';self.last_error='servo_neutral_unconfirmed'
            raise ServoMaintenanceError('servo_neutral_unconfirmed') from None
        except ServoMaintenanceError as error:
            if error.code=='maintenance_interrupted' and self.core.gaze is not None:
                with self.core.gaze._lock:
                    self.core.gaze.tracker.stopped=True
                    self.core.gaze.tracker.epoch+=1
            if error.code!='maintenance_interrupted':
                with self._state_lock:
                    self.last_error=error.code
                    if self.active and error.code not in {'maintenance_busy','stop_conversation_for_maintenance'}:self.phase='error'
            raise
        finally:
            if locked:self.core._conversation.release()
            self.action_lock.release()
