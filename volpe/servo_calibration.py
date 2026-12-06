"""Manual channel-3 commissioning, never an automatic travel search.

Firmware owns PWM and its dead-man timer. No startup output, arbitrary channel,
background keepalive, repeated POST, or automatic use of saved positions.
"""
import json
import os
import secrets
import threading
from .eyes import EyesError
from .servo_maintenance import ServoMaintenanceError


class ServoCalibration:
    LEASE_SECONDS=1.8  # Below the unchanged 2 s firmware dead-man, measured before send.
    def __init__(self,core):
        self.core=core
        self.lock=threading.RLock()
        self.session=None
        self.position=None
        self.sequence=0
        self.marks={}
        self.until=0
        self.started=0
        self.last_error=''
        self.path=core.memory.path.parent/'servo-calibration-3.json'
        self.draft_path=core.memory.path.parent/'servo-calibration-3-draft.json'
        try:
            if self.draft_path.is_symlink() or self.draft_path.stat().st_size>512:raise ValueError('invalid draft')
            draft=json.loads(self.draft_path.read_text())
            if set(draft)!={'channel','marks'} or draft['channel']!=3 or not self._valid_marks(draft['marks']):raise ValueError('invalid draft')
            self.marks=dict(draft['marks'])
        except (OSError,ValueError,TypeError):pass

    @property
    def session_limit(self):
        return 1800 if self.core.eyes.firmware_version in {'0.8','0.9','0.10','0.11','0.12','0.13','0.14'} else 600

    @staticmethod
    def _valid_marks(value):
        return (isinstance(value,dict) and set(value)<= {'minimum_us','centre_us','maximum_us'}
                and all(type(v) is int and 500<=v<=2500 for v in value.values()))

    @staticmethod
    def _atomic_json(path,value):
        temporary=path.with_name(path.name+'.tmp-'+secrets.token_hex(6))
        try:
            fd=os.open(str(temporary),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'w') as output:
                json.dump(value,output);output.flush();os.fsync(output.fileno())
            os.replace(temporary,path)
        finally:
            try:temporary.unlink(missing_ok=True)
            except OSError:pass

    def _write_marks(self,marks):
        if not self._valid_marks(marks):raise ValueError('invalid draft marks')
        self._atomic_json(self.draft_path,{'channel':3,'marks':marks})
        self.marks=dict(marks)

    def _alive(self):
        return (self.session is not None and not self.core.servos._cancelled.is_set()
                and self.core.clock()<self.until and self.core.clock()-self.started<self.session_limit-2)

    def _saved(self):
        try:
            if self.path.is_symlink() or self.path.stat().st_size>1024:return None
            value=json.loads(self.path.read_text())
            if (set(value)!={'channel','minimum_us','centre_us','maximum_us','normal_motion_enabled'}
                    or value['channel']!=3 or value['normal_motion_enabled'] is not False
                    or any(type(value[k]) is not int for k in ('minimum_us','centre_us','maximum_us'))
                    or not 500<=value['minimum_us']<value['centre_us']<value['maximum_us']<=2500):return None
            return value
        except (OSError,ValueError,TypeError):return None

    def snapshot(self):
        with self.lock:
            return {'supported':self.core.eyes.firmware_version in {'0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'},'channel':3,
                    'active':self._alive(),'commanded_us':self.position,'sequence':self.sequence,
                    'session_max_seconds':self.session_limit,
                    'remaining_seconds':max(0,round(self.session_limit-2-(self.core.clock()-self.started))) if self._alive() else 0,
                    'marks':dict(self.marks),'saved':self._saved(),'position_feedback':False,
                    'normal_motion_enabled':self.core.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'},'last_error':self.last_error}

    def _request(self,command):
        maintenance=self.core.servos
        sent_at=self.core.clock()
        result=maintenance._step(lambda:self.core.eyes.send_calibration_intent(command),maintenance._cancelled)
        if command.startswith('CAL3:'):self.until=sent_at+self.LEASE_SECONDS
        return result

    def _check(self,token):
        if not isinstance(token,str) or self.session is None or not secrets.compare_digest(token,self.session):
            raise ServoMaintenanceError('calibration_session_invalid')
        if not self._alive():
            self.session=None
            raise ServoMaintenanceError('calibration_expired')

    def control(self,payload):
        # Validate the complete request before touching hardware, files or locks.
        if not isinstance(payload,dict) or type(payload.get('action')) is not str:raise ValueError('invalid calibration action')
        action=payload['action']
        keys={'begin':{'action','initial_us','mechanically_prepared'},'step':{'action','session','sequence','delta'},
              'keep':{'action','session'},'mark':{'action','session','mark'},
              'save':{'action','session','confirmed'},'stop':{'action'},'clear_marks':{'action','confirmed'}}
        if action not in keys or set(payload)!=keys[action]:raise ValueError('invalid calibration request')
        if action=='begin' and (payload['mechanically_prepared'] is not True or type(payload['initial_us']) is not int or not 500<=payload['initial_us']<=2500):
            raise ValueError('mechanical preparation and explicit first pulse required')
        if action=='step' and (type(payload['delta']) is not int or payload['delta'] not in (-50,-10,-5,-1,1,5,10,50)
                or type(payload['sequence']) is not int):raise ValueError('invalid calibration step')
        if action=='mark' and (type(payload['mark']) is not str or payload['mark'] not in {'minimum_us','centre_us','maximum_us'}):
            raise ValueError('invalid calibration mark')
        if action in {'save','clear_marks'} and payload['confirmed'] is not True:raise ValueError('confirmation required')
        if action=='stop':
            # STOP never waits on the calibration/action lock before cancellation.
            self.core.servos.cancel()
            self.core.servos.control('release')
            with self.lock:self.session=None
            return self.snapshot()
        if self.core.sleep_mode.active:raise ServoMaintenanceError('robot_sleeping')
        if self.core.eyes.firmware_version not in {'0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'}:raise ServoMaintenanceError('calibration_firmware_required')
        maintenance=self.core.servos
        if not maintenance.action_lock.acquire(False):raise ServoMaintenanceError('maintenance_busy')
        conversation=False
        try:
            if action=='begin':
                if self.core.voice_session.snapshot()['active'] or self.core.audio.listening_status()['microphone_enabled'] or self.core.audio.output_busy():
                    raise ServoMaintenanceError('stop_conversation_for_maintenance')
                if not self.core._conversation.acquire(False):raise ServoMaintenanceError('maintenance_busy')
                conversation=True
            with self.lock:
                if action=='clear_marks':
                    if self._alive():raise ServoMaintenanceError('calibration_busy')
                    self._write_marks({});return self.snapshot()
                if action=='begin':
                    if self._alive():raise ServoMaintenanceError('calibration_busy')
                    with maintenance._state_lock:
                        maintenance.active=True;maintenance.phase='calibrating';maintenance.last_error=''
                        maintenance._cancelled=threading.Event()
                    maintenance._persist(True)
                    maintenance._disable_tracking()
                    maintenance._step(self.core.eyes.connect,maintenance._cancelled)
                    maintenance._step(lambda:self.core.eyes.command('CAPS'),maintenance._cancelled)
                    # Exclusive maintenance STOP, already holding arbitration.
                    # External STOP still cancels this entire sequence via observer.
                    self._request('STOP')
                    self.started=self.core.clock()
                    self._request('CAL3:BEGIN:'+str(payload['initial_us']))
                    self.position=payload['initial_us'];self.sequence=0;self.last_error=''
                    self.session=secrets.token_hex(16)
                    return {**self.snapshot(),'session':self.session}
                self._check(payload['session'])
                if action=='keep':
                    self._request('CAL3:KEEP')
                elif action=='step':
                    if payload['sequence']!=self.sequence+1:raise ServoMaintenanceError('calibration_sequence')
                    position=self.position+payload['delta']
                    if not 500<=position<=2500:raise ValueError('outside electrical envelope')
                    # One user action, bounded substeps supported by V0.7/V0.8.
                    # STOP cancels before each serial write and during each wait.
                    while self.position!=position:
                        delta=max(-10,min(10,position-self.position))
                        if abs(payload['delta'])==50 and maintenance._cancelled.wait(.12):
                            raise ServoMaintenanceError('maintenance_interrupted')
                        next_position=self.position+delta
                        self._request('CAL3:SET:'+str(next_position))
                        self.position=next_position
                    self.sequence+=1
                elif action=='mark':
                    self._write_marks({**self.marks,payload['mark']:self.position})
                elif action=='save':
                    m=self.marks
                    if set(m)!={'minimum_us','centre_us','maximum_us'} or not m['minimum_us']<m['centre_us']<m['maximum_us']:
                        raise ServoMaintenanceError('calibration_marks_invalid')
                    # Copy the recorded points; no browser-supplied arbitrary profile.
                    value={'channel':3,**m,'normal_motion_enabled':False}
                    self._atomic_json(self.path,value)
                return self.snapshot()
        except EyesError:
            # An ambiguous serial operation is never replayed. Stop the browser's
            # keepalive; the Arduino releases channel 3 even if USB is unavailable.
            self.session=None;self.last_error='calibration_unconfirmed'
            maintenance.cancel()
            try:self.core.eyes.stop()
            except EyesError:pass
            raise ServoMaintenanceError('calibration_unconfirmed') from None
        finally:
            if conversation:self.core._conversation.release()
            maintenance.action_lock.release()
