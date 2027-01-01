"""Intent-only USB controller for versioned Volp-E Eyes firmware.

No PCA9685 access, channel numbers or pulse widths cross this interface.
Connections are lazy and bounded. A written intent is never replayed when
its acknowledgement is lost: its physical execution is then uncertain.
"""
import logging
import math
import os
import sys
import re
import threading
import time
from dataclasses import dataclass

LOGGER = logging.getLogger(__name__)
EXPRESSIONS = ("NEUTRAL", "HAPPY", "SURPRISED", "CURIOUS", "TIRED", "LISTENING", "UP", "DOWN")
DIRECTIONS = ("LEFT", "RIGHT", "CENTER")
COMMANDS = {"START": "OK:IDLE", "STOP": "OK:STOP", "STATUS": "STATUS:",
            "MODE:IDLE": "OK:IDLE", "MODE:INTERACTION": "OK:INTERACTION", "BLINK": "OK:BLINK"}
COMMANDS.update({"EXPR:" + name: "OK:EXPR:" + name for name in EXPRESSIONS})
BOOT_LINES = {"LIFE ENGINE READY", "AUTONOMOUS LIFE ENGINE",
              "Envoyer START pour initialiser", "Envoyer START"}


def command_table(version):
    if version not in {"0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "0.10", "0.11","0.12","0.13","0.14"}:
        raise ValueError("supported Eyes firmware profiles: 0.3 to 0.14")
    table = dict(COMMANDS)
    if version in {"0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "0.10", "0.11","0.12","0.13","0.14"}:
        table.update({"EXPR:" + name: "OK:EXPR" for name in EXPRESSIONS})
        table.update({"LOOK:" + name: "OK:LOOK" for name in DIRECTIONS})
    if version in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'}:
        table.update({'CAPS': 'OK:CAPS:GAZE_X_V1', 'MODE:TRACKING': 'OK:TRACKING'})
    if version in {'0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'}:table['CAPS']='OK:CAPS:GAZE_X_V1,CAL3_V1'
    if version in {'0.9','0.10','0.11','0.12','0.13','0.14'}:
        table['CAPS']='OK:CAPS:GAZE_X_V1,GAZE_XY_V1,CAL3_V1'
        table.update({'LOOK:UP':'OK:LOOK','LOOK:DOWN':'OK:LOOK'})
    if version=="0.14":table.update({"MODE:SLEEP":"OK:SLEEP","MODE:WAKE":"OK:IDLE"})
    return table


def gaze_command(command):
    return gaze_xy_command(command) or (isinstance(command, str) and re.fullmatch(r'GAZE:X:(0|[1-9][0-9]{0,3})', command)
            is not None and int(command[7:]) <= 1000)


def gaze_xy_command(command):
    return (isinstance(command,str) and re.fullmatch(r'GAZE:XY:(0|[1-9][0-9]{0,3}):(0|[1-9][0-9]{0,3})',command)
            is not None and all(int(v)<=1000 for v in command[8:].split(':')))


def calibration_command(command):
    if command=='CAL3:KEEP':return True
    return (isinstance(command,str) and re.fullmatch(r'CAL3:(BEGIN|SET):[1-9][0-9]{2,3}',command)
            is not None and 500<=int(command.rsplit(':',1)[1])<=2500)


def lid_test_limit(version):
    return {'0.11':100,'0.12':250}.get(version,0)


def lid_open_command(command,version):
    return (isinstance(command,str) and re.fullmatch(r'LIDCAL:OPEN:(0|[1-9][0-9]{0,2})',command) is not None
            and int(command.rsplit(':',1)[1])<=lid_test_limit(version))


class EyesError(OSError):
    """Base for eyes errors. Failed intents are never replayed."""


class EyesConnectionError(EyesError):
    """Serial transport unavailable or disconnected."""


class EyesTimeoutError(EyesError, TimeoutError):
    """Missing/incomplete reply; execution of a written intent is uncertain."""


class EyesProtocolError(EyesError):
    """Unexpected reply or incompatible firmware; link must be discarded."""


class EyesResetError(EyesProtocolError):
    """Arduino rebooted while an intent was in progress."""


class EyesPortSelectionError(EyesConnectionError):
    """Multiple devices matched; configure a stable path or USB serial number."""


class EyesDependencyError(EyesConnectionError):
    """pySerial is missing in the Python environment running this controller."""


class EyesFirmwareError(EyesError):
    """A complete ERR reply. The link is still synchronized and usable."""

    def __init__(self, response):
        self.response = response
        self.code = response.value
        super().__init__(response.raw)


@dataclass(frozen=True)
class EyesResponse:
    kind: str
    value: str
    raw: str

    @classmethod
    def parse(cls, line):
        kind, _, value = line.partition(":")
        if kind not in {"OK", "ERR", "STATUS"}:
            raise EyesProtocolError("unknown reply: " + line)
        if kind in {"ERR", "STATUS"} and not value:
            raise EyesProtocolError("missing reply value")
        return cls(kind, value, line)


def list_serial_ports():
    """Enumerate devices without opening them."""
    try:
        from serial.tools import list_ports
    except ImportError as exc:
        raise EyesDependencyError("install python3-serial or requirements-pi-core.txt") from exc
    return [{"device": p.device, "description": p.description, "vid": p.vid,
             "pid": p.pid, "serial_number": p.serial_number} for p in list_ports.comports()]


def open_serial(port, baudrate, timeout):
    try:
        import serial
    except ImportError as exc:
        raise EyesDependencyError("install python3-serial or requirements-pi-core.txt") from exc
    kwargs = {"baudrate": baudrate, "timeout": timeout, "write_timeout": timeout}
    if os.name == "posix":
        kwargs["exclusive"] = True
    connection = serial.Serial(port, **kwargs)
    if sys.platform == 'linux':
        # Kernel exclusivity also blocks clients which ignore pySerial's flock.
        # Acquire before any protocol traffic; never silently accept failure.
        try:
            import fcntl
            import termios
            fcntl.ioctl(connection.fileno(), termios.TIOCEXCL)
        except Exception:
            connection.close()
            raise
    return connection


class SimulatedSerial:
    """In-memory firmware protocol, not a mechanical simulator. Boots in STOP."""

    def __init__(self, firmware_version="0.4"):
        self.firmware_version = firmware_version
        self.commands = command_table(firmware_version)
        self.is_open = True
        self.timeout = 0.5
        self.mode = "STOP"
        self.writes = []
        self.calibration_us=None
        self.lid_cal_active=False
        self.lid_cal_extension=0
        banner = "VOLP-E EYES V" + firmware_version
        ready = "LIFE ENGINE READY\nEnvoyer START pour initialiser" if firmware_version == "0.3" else "AUTONOMOUS LIFE ENGINE\nEnvoyer START"
        self._pending = bytearray((banner + "\n" + ready + "\n").encode("ascii"))

    def write(self, data):
        if not self.is_open:
            raise OSError("simulation disconnected")
        self.writes.append(data)
        command = data.decode("ascii").rstrip("\n")
        if self.firmware_version in {'0.11','0.12'} and command.startswith('LIDCAL:'):
            if command=='LIDCAL:CAPS':reply='OK:LIDCAL:BOUNDED_'+str(lid_test_limit(self.firmware_version))+'_V1'
            elif command=='LIDCAL:BEGIN' and self.mode=='STOP':
                self.lid_cal_active=True;self.lid_cal_extension=0;self.mode='CALIBRATION';reply='OK:'+command
            elif command=='LIDCAL:BEGIN':reply='ERR:CAL_MODE'
            elif not self.lid_cal_active:reply='ERR:CAL_INACTIVE'
            elif command in {'LIDCAL:KEEP','LIDCAL:REST'}:
                if command.endswith('REST'):self.lid_cal_extension=0
                reply='OK:'+command
            elif lid_open_command(command,self.firmware_version):
                n=int(command.rsplit(':',1)[1])
                if abs(n-self.lid_cal_extension)>10:reply='ERR:CAL_STEP'
                else:self.lid_cal_extension=n;reply='OK:'+command
            else:reply='ERR:CAL_ARG'
        elif self.lid_cal_active and command.startswith('CAL3:'):reply='ERR:CAL_MODE'
        elif command == 'CAPS' and self.firmware_version in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'}:
            reply = self.commands['CAPS']
        elif self.firmware_version in {'0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'} and calibration_command(command):
            if command.startswith('CAL3:BEGIN:') and self.mode=='STOP':
                self.mode='CALIBRATION';self.calibration_us=int(command.rsplit(':',1)[1]);reply='OK:'+command
            elif self.mode!='CALIBRATION':reply='ERR:CAL_MODE'
            elif command=='CAL3:KEEP':reply='OK:'+command
            elif command.startswith('CAL3:SET:') and abs(int(command.rsplit(':',1)[1])-self.calibration_us)<=10:
                self.calibration_us=int(command.rsplit(':',1)[1]);reply='OK:'+command
            else:reply='ERR:CAL_STEP'
        elif command == "STATUS":
            reply = "STATUS:" + self.mode
        elif self.mode=='CALIBRATION' and command!='STOP':reply='ERR:CAL_MODE'
        elif self.firmware_version=='0.14' and self.mode=='SLEEP' and command=='START':reply='ERR:SLEEPING'
        elif command in {"START", "STOP"}:
            self.lid_cal_active=False
            self.mode = "IDLE" if command == "START" else "STOP"
            reply = "OK:" + self.mode
        elif self.firmware_version=='0.14' and command=='MODE:WAKE':
            if self.mode=='SLEEP':self.mode='IDLE';reply='OK:IDLE'
            else:reply='ERR:MODE'
        elif self.firmware_version=='0.14' and self.mode=='SLEEP' and command=='MODE:SLEEP':reply='OK:SLEEP'
        elif self.firmware_version=='0.14' and self.mode=='SLEEP':reply='ERR:SLEEPING'
        elif self.firmware_version=='0.14' and command=='MODE:SLEEP' and self.mode!='STOP':
            self.mode='SLEEP';reply='OK:SLEEP'
        elif self.mode == "STOP":
            reply = "ERR:NOT_STARTED"
        elif self.firmware_version in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'} and gaze_command(command):
            reply = 'OK:' + command if self.mode == 'TRACKING' and (not gaze_xy_command(command) or self.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'}) else 'ERR:MODE'
        elif command in self.commands:
            if command.startswith("MODE:"):
                self.mode = command[5:]
            elif command.startswith(("EXPR:", "LOOK:")):
                self.mode = "INTERACTION"
            reply = self.commands[command]
        else:
            reply = "ERR:UNKNOWN_COMMAND"
        self._pending.extend((reply + "\n").encode("ascii"))
        return len(data)

    def read_until(self, expected=b"\n", size=64):
        if not self.is_open:
            raise OSError("simulation disconnected")
        index = self._pending.find(expected)
        length = min(size, index + len(expected) if index >= 0 else len(self._pending))
        data = bytes(self._pending[:length])
        del self._pending[:length]
        return data

    def close(self):
        self.is_open = False


class EyesController:
    """Thread-safe command/reply driver, without a background thread or queue.

    port="auto" selects one USB device, optionally filtered by VID/PID/serial.
    Empty port disables hardware unless simulate=True. A fresh matching boot
    banner is required on open. START is always explicit, also after a reset.
    Reconnection occurs at the next call, with bounded discovery/open retries.
    """

    def __init__(self, port="", baudrate=9600, timeout=0.5, factory=open_serial,
                 sleep=time.sleep, *, firmware_version="0.4", simulate=False,
                 usb_vid=None, usb_pid=None, usb_serial_number="",
                 connect_attempts=3, reconnect_delay=1.0, boot_delay=2.0,
                 ports_provider=list_serial_ports, clock=time.monotonic):
        if not isinstance(port, str) or type(simulate) is not bool:
            raise ValueError("port must be a string and simulate a boolean")
        if type(baudrate) is not int or baudrate != 9600:
            raise ValueError("Eyes requires 9600 baud")
        for name, value, minimum in (("timeout", timeout, 0.001), ("reconnect_delay", reconnect_delay, 0), ("boot_delay", boot_delay, 0)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= 120:
                raise ValueError("invalid " + name)
        if type(connect_attempts) is not int or not 1 <= connect_attempts <= 10:
            raise ValueError("connect_attempts must be in 1..10")
        for value in (usb_vid, usb_pid):
            if value is not None and (type(value) is not int or not 0 <= value <= 65535):
                raise ValueError("USB VID/PID must be integers in 0..65535")
        if not isinstance(usb_serial_number, str):
            raise ValueError("USB serial number must be a string")
        self.commands = command_table(firmware_version)
        self.firmware_version = firmware_version
        self.port, self.baudrate, self.timeout = port, baudrate, timeout
        self.simulate = simulate
        self.usb_vid, self.usb_pid, self.usb_serial_number = usb_vid, usb_pid, usb_serial_number
        self.connect_attempts, self.reconnect_delay, self.boot_delay = connect_attempts, reconnect_delay, boot_delay
        self.factory, self.sleep, self.ports_provider, self.clock = factory, sleep, ports_provider, clock
        self._serial = None
        self._command_guard = None
        self._lock = threading.RLock()
        self._firmware_verified = False
        self.connected_port = None
        self.firmware_mode = None
        self.last_response = None
        self.last_error = ""
        self.status = "disconnected" if self.enabled else "disabled"
        self._intent_observer = None
        self._gaze_verified = False
        self._lid_cal_verified = False

    @property
    def enabled(self):
        return self.simulate or bool(self.port)

    @classmethod
    def from_config(cls, config):
        return cls(config.serial_port, config.serial_baudrate, config.serial_timeout,
                   firmware_version=config.eyes_firmware, simulate=config.eyes_simulation,
                   usb_vid=config.serial_usb_vid, usb_pid=config.serial_usb_pid,
                   usb_serial_number=config.serial_usb_number,
                   connect_attempts=config.serial_connect_attempts,
                   reconnect_delay=config.serial_reconnect_delay, boot_delay=config.serial_boot_delay)

    def _select_port(self):
        if self.port != "auto":
            return self.port
        candidates = [p["device"] for p in self.ports_provider()
                      if p.get("vid") is not None and p.get("pid") is not None
                      and (self.usb_vid is None or p["vid"] == self.usb_vid)
                      and (self.usb_pid is None or p["pid"] == self.usb_pid)
                      and (not self.usb_serial_number or p.get("serial_number") == self.usb_serial_number)]
        candidates = sorted(set(candidates))
        if len(candidates) > 1:
            raise EyesPortSelectionError("multiple USB ports match; configure path or VID/PID/USB serial")
        if not candidates:
            raise EyesConnectionError("no matching USB serial device")
        return candidates[0]

    def _disconnect(self):
        transport, self._serial = self._serial, None
        self._firmware_verified = False
        self._gaze_verified = False
        self._lid_cal_verified = False
        self.connected_port = None
        self.firmware_mode = None
        self.status = "disconnected" if self.enabled else "disabled"
        if transport is not None:
            try:
                transport.close()
            except Exception:
                LOGGER.warning("eyes_close_failed")

    def _read_line(self, deadline, read_limit=None):
        data = bytearray()
        while len(data) < 64:
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise EyesTimeoutError("eyes response deadline exceeded; command not replayed")
            self._serial.timeout = min(read_limit or self.timeout, remaining)
            chunk = self._serial.read_until(b"\n", size=64 - len(data))
            if not chunk:
                raise EyesTimeoutError("missing/incomplete eyes reply; command not replayed")
            data.extend(chunk)
            if data.endswith(b"\n"):
                try:
                    return bytes(data).decode("ascii").strip("\r\n")
                except UnicodeDecodeError as exc:
                    raise EyesProtocolError("non-ASCII eyes reply") from exc
        raise EyesProtocolError("eyes reply exceeds 63 bytes plus newline")

    def _exchange(self, command, handshake=False):
        data = (command + "\n").encode("ascii")
        if self._serial.write(data) != len(data):
            raise EyesConnectionError("partial serial write; command not replayed")
        # Allow one delayed ACK when releasing sleeping servos. Never resend STOP.
        limit = self.timeout
        if command == "STOP" and self.firmware_mode == "SLEEP":
            limit = max(limit, 1.5)
        deadline = self.clock() + limit
        for _ in range(16):
            line = self._read_line(deadline, limit)
            if line.startswith("VOLP-E EYES"):
                if not handshake:
                    raise EyesResetError("Arduino reset during command; reconnect then START explicitly")
                if line != "VOLP-E EYES V" + self.firmware_version:
                    raise EyesProtocolError("firmware banner does not match configured Eyes " + self.firmware_version)
                self._firmware_verified = True
                continue
            if not line or (handshake and line in BOOT_LINES):
                continue
            reply = EyesResponse.parse(line)
            self.last_response = reply
            if reply.kind == "ERR":
                if reply.value == "NOT_STARTED":
                    self.firmware_mode = "STOP"
                raise EyesFirmwareError(reply)
            modes = {'STOP', 'IDLE', 'INTERACTION'} | ({'TRACKING'} if self.firmware_version in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'} else set())
            if self.firmware_version in {'0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'}:modes.add('CALIBRATION')
            if self.firmware_version=="0.14":modes.add("SLEEP")
            expected = ('OK:LIDCAL:BOUNDED_'+str(lid_test_limit(self.firmware_version))+'_V1' if command=='LIDCAL:CAPS' else
                        'OK:'+command if gaze_command(command) or calibration_command(command) or command.startswith('LIDCAL:') else self.commands[command])
            valid = reply.value in modes if command == "STATUS" and reply.kind == "STATUS" else reply.raw == expected
            if not valid:
                raise EyesProtocolError("unexpected acknowledgement for " + command + ": " + line)
            if handshake and not self._firmware_verified:
                raise EyesProtocolError("boot banner missing; reset Uno and verify installed firmware")
            if command == "STATUS":
                self.firmware_mode = reply.value
            elif command.startswith('CAL3:BEGIN:'):self.firmware_mode='CALIBRATION'
            elif command in {"START", "STOP", "MODE:IDLE", "MODE:INTERACTION", 'MODE:TRACKING',"MODE:SLEEP","MODE:WAKE"}:
                self.firmware_mode = reply.value
            elif command == 'CAPS':
                self._gaze_verified = True
            elif command=='LIDCAL:CAPS':self._lid_cal_verified=True
            elif command=='LIDCAL:BEGIN':self.firmware_mode='CALIBRATION'
            elif command.startswith(("EXPR:", "LOOK:")):
                self.firmware_mode = "INTERACTION"
            LOGGER.debug("eyes_reply command=%s reply=%s", command, reply.raw)
            return reply
        raise EyesProtocolError("too many unsolicited eyes lines")

    def _connect(self):
        if not self.enabled:
            return False
        if self._serial is not None and self._serial.is_open:
            return True
        self._disconnect()
        for attempt in range(self.connect_attempts):
            try:
                selected = "simulation" if self.simulate else self._select_port()
                self._serial = SimulatedSerial(self.firmware_version) if self.simulate else self.factory(selected, self.baudrate, self.timeout)
                self.status = "connecting"
                if not self.simulate:
                    self.sleep(self.boot_delay)
                # Keep startup lines to verify the configured firmware profile.
                self._exchange("STATUS", handshake=True)
                self.connected_port = selected
                self.status = "simulated" if self.simulate else "connected"
                self.last_error = ""
                LOGGER.info("eyes_connected port=%s simulation=%s mode=%s", selected, self.simulate, self.firmware_mode)
                return True
            except (EyesProtocolError, EyesPortSelectionError, EyesDependencyError):
                self._disconnect()
                raise
            except Exception as exc:
                self._disconnect()
                self.last_error = str(exc)
                LOGGER.warning("eyes_connect_failed attempt=%d reason=%s", attempt + 1, type(exc).__name__)
                if attempt + 1 == self.connect_attempts:
                    raise EyesConnectionError("unable to connect after %d attempts" % self.connect_attempts) from exc
                self.sleep(self.reconnect_delay)

    def connect(self):
        """Open, wait for reset, verify firmware and STATUS; never send START."""
        with self._lock:
            try:
                return self._connect()
            except EyesError as exc:
                self.last_error = str(exc)
                raise

    def send_command(self, command):
        """Return EyesResponse or None when disabled. ERR raises EyesFirmwareError.

        Requests are serialized, including setup. Transport/protocol errors close
        the link. The next call rediscovers/reconnects, but the failed intent is
        never retried, queued or replayed, even for STOP.
        """
        if not isinstance(command, str) or command not in self.commands:
            raise ValueError("unsupported eyes command for configured firmware")
        if self._intent_observer is not None:
            self._intent_observer(command)  # Preempt gaze before waiting for the serial lock.
        with self._lock:
            if self._command_guard is not None:self._command_guard(command)
            if not self.enabled:
                return None
            try:
                self._connect()
                if self._command_guard is not None:self._command_guard(command)
                if (self.firmware_version in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'} and self.firmware_mode == 'TRACKING'
                        and (command.startswith(('EXPR:', 'LOOK:')) or command == 'BLINK')):
                    self._exchange('MODE:INTERACTION')
                response = self._exchange(command)
                self.last_error = ""
                return response
            except EyesFirmwareError as exc:
                self.last_error = str(exc)
                LOGGER.warning("eyes_firmware_error command=%s code=%s", command, exc.code)
                raise
            except Exception as exc:
                self._disconnect()
                self.last_error = str(exc)
                LOGGER.warning("eyes_command_failed command=%s reason=%s", command, type(exc).__name__)
                if isinstance(exc, EyesError):
                    raise
                raise EyesConnectionError("serial I/O failed; command not replayed") from exc

    def set_intent_observer(self, callback):
        if callback is not None and not callable(callback):
            raise ValueError('intent observer must be callable')
        self._intent_observer = callback

    def set_command_guard(self, callback):
        """Optional local arbitration, checked under the serial lock before writing."""
        if callback is not None and not callable(callback):raise ValueError('invalid command guard')
        self._command_guard=callback

    @property
    def gaze_verified(self):
        return self._gaze_verified

    def send_calibration_intent(self,command):
        """Explicit calibration only. Never connects, resets, starts or retries."""
        if self.firmware_version not in {'0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'} or (command!='STOP' and not calibration_command(command)):
            raise ValueError('calibration requires approved CAL3_V1 firmware')
        with self._lock:
            if self._command_guard is not None:self._command_guard(command)
            if self.status not in {'connected','simulated'}:raise EyesConnectionError('calibration disconnected')
            try:return self._exchange(command)
            except EyesFirmwareError:raise
            except Exception:
                self._disconnect();raise

    def send_lid_calibration_intent(self,command):
        """Explicit bounded four-lid bench test; never connects or starts eyes."""
        valid=isinstance(command,str) and command in {'LIDCAL:CAPS','LIDCAL:BEGIN','LIDCAL:KEEP','LIDCAL:REST','STOP'}
        if isinstance(command,str) and lid_open_command(command,self.firmware_version):valid=True
        if self.firmware_version not in {'0.11','0.12'} or not valid:
            raise EyesProtocolError('bounded lid test requires approved Eyes V0.11 or V0.12')
        with self._lock:
            if self._command_guard is not None:self._command_guard(command)
            if self.status not in {'connected','simulated'}:raise EyesConnectionError('lid test disconnected')
            if command not in {'LIDCAL:CAPS','STOP'} and not self._lid_cal_verified:
                raise EyesProtocolError('lid capability not verified')
            try:return self._exchange(command)
            except EyesFirmwareError:raise
            except Exception:
                self._disconnect();raise

    def send_tracking_intent(self, command, guard):
        """Version-gated tracking. Atomic check, no open/reset/START/replay.

        V0.4 is refused locally, without even opening its serial device.
        A priority STOP may wait for one already-written command's bounded ACK;
        it invalidates all following gaze intentions before they acquire this lock.
        """
        if self.firmware_version not in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'}:
            raise EyesProtocolError('continuous gaze requires approved GAZE_X_V1 firmware; V0.4 unchanged')
        if gaze_xy_command(command) and self.firmware_version not in {'0.9','0.10','0.11','0.12','0.13','0.14'}:
            raise EyesProtocolError('two-axis gaze requires approved GAZE_XY_V1 firmware')
        if command not in {'CAPS', 'MODE:TRACKING', 'MODE:IDLE', 'MODE:INTERACTION'} and not gaze_command(command):
            raise ValueError('unsupported tracking intention')
        with self._lock:
            if not guard():
                return None
            if self._command_guard is not None:self._command_guard(command)
            if self.status not in {'connected', 'simulated'} or self.firmware_mode == 'STOP':
                raise EyesConnectionError('tracking never opens or starts an inactive Arduino')
            if command != 'CAPS' and not self._gaze_verified:
                raise EyesProtocolError('gaze capability not verified')
            try:
                return self._exchange(command)
            except EyesFirmwareError:
                raise
            except Exception:
                self._disconnect()
                raise

    def command(self, command):
        """Backward-compatible string API; send_command exposes parsed fields."""
        response = self.send_command(command)
        return response.raw if response is not None else "disabled"

    def start(self):
        return self.command("START")

    def stop(self):
        return self.command("STOP")

    def get_status(self):
        return self.command("STATUS")

    def idle(self):
        return self.command("MODE:IDLE")

    def interaction(self):
        return self.command("MODE:INTERACTION")

    def blink(self):
        return self.command("BLINK")

    def expression(self, name):
        if name not in EXPRESSIONS:
            raise ValueError("unsupported expression")
        return self.command("EXPR:" + name)

    def happy(self):
        return self.expression("HAPPY")

    def surprised(self):
        return self.expression("SURPRISED")

    def curious(self):
        return self.expression("CURIOUS")

    def tired(self):
        return self.expression("TIRED")

    def listening(self):
        return self.expression("LISTENING")

    def neutral(self):
        return self.expression("NEUTRAL")

    def up(self):
        """Eyelids on legacy firmware; includes calibrated vertical axis in V0.9."""
        return self.expression("UP")

    def down(self):
        """Eyelids on legacy firmware; includes calibrated vertical axis in V0.9."""
        return self.expression("DOWN")

    def look_left(self):
        return self.command("LOOK:LEFT")

    def look_right(self):
        return self.command("LOOK:RIGHT")

    def look_center(self):
        return self.command("LOOK:CENTER")

    def look_up(self):
        return self.command('LOOK:UP')

    def look_down(self):
        return self.command('LOOK:DOWN')

    def close(self):
        """Release USB only; does not send STOP or imply a physical stop."""
        with self._lock:
            self._disconnect()

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
