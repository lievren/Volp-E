"""Small loopback-only foundation API, separate from legacy :8765."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, parse_qs

from .core import BusyError
from .ai_types import TurnCancelled
from .voice_session import VoiceSessionBusy, CapturePreparationError
from .servo_maintenance import ServoMaintenanceError
from .eyes import EyesError
from .power import PowerError


class CoreServer(ThreadingHTTPServer):
    daemon_threads = False
    block_on_close = True

    def __init__(self, address, core, handler=None, max_workers=4):
        self.core = core
        self.slots = threading.BoundedSemaphore(max_workers)
        # CPython 3.9.2 retains every completed non-daemon request Thread until
        # server_close(). Vision observations arrive for hours: reuse at most
        # a bounded worker pool instead, while retaining clean in-flight shutdown.
        self._workers = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix='volpe-http')
        super().__init__(address, handler or CoreHandler)

    def get_request(self):
        request, address = super().get_request()
        request.settimeout(3)
        return request, address

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n")
            finally:
                self.shutdown_request(request)
            return
        try:
            self._workers.submit(self.process_request_thread, request, client_address)
        except Exception:
            self.slots.release()
            raise

    def server_close(self):
        try:
            super().server_close()
        finally:
            self._workers.shutdown(wait=True)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class CoreHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Do not log request URLs, text, memories, or credentials.
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path in {'/', '/conversation', '/gaze'}:
            if parsed.path == '/gaze':
                from .gaze_ui import HTML
            else:
                from .conversation_ui import HTML
            body = HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == '/auth/state':
            self.send_json({'ok': True, 'required': False, 'authenticated': True, 'csrf': None})
        elif parsed.path == '/mobile/ca.crt' and self.server.core.mobile_pairing_directory is not None:
            path = self.server.core.mobile_pairing_directory.parent / 'tls' / 'ca.crt'
            try:
                body = path.read_bytes()
            except OSError:
                self.send_json({'ok': False}, 404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-x509-ca-cert')
            self.send_header('Content-Disposition', 'attachment; filename="Volp-E-CA.crt"')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path in {'/manifest.webmanifest', '/sw.js', '/icon192.png', '/icon512.png'}:
            from .mobile_assets import MANIFEST, WORKER, icon
            body, mime = ((MANIFEST, 'application/manifest+json') if parsed.path == '/manifest.webmanifest' else
                          (WORKER, 'text/javascript') if parsed.path == '/sw.js' else
                          (icon(192 if '192' in parsed.path else 512), 'image/png'))
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == '/conversation/state':
            core = self.server.core
            self.send_json(core.companion_state())
        elif parsed.path == '/performance/state':
            self.send_json({'ok':True,**self.server.core.performance.snapshot()})
        elif parsed.path == '/components/state':
            self.send_json(self.server.core.components_state())
        elif parsed.path == '/system/state':
            # Privileged commands are intentionally not exposed by the
            # unauthenticated loopback API/SSH page. Use paired HTTPS instead.
            self.send_json({'ok':True,'available':False,'reason':'control_https_required','jobs':[]})
        elif parsed.path == '/api/vision':
            # Legacy local detector compatibility: presence is not attention,
            # identity, a speech request, or permission to move hardware.
            try:
                if len(self.path) > 2048:
                    raise ValueError('oversized observation')
                query = parse_qs(parsed.query, max_num_fields=8)
                if query.get('face') not in (['0'], ['1']):
                    raise ValueError('invalid presence')
                self.server.core.observe_presence(query['face'][0] == '1')
                self.send_json({'ok': True})
            except ValueError:
                self.send_json({'ok': False, 'error': 'invalid presence'}, 400)
        elif parsed.path == '/sensors/state':
            self.send_json({'ok': True, **self.server.core.context()})
        elif parsed.path == '/gaze/state':
            self.send_json({'ok': True, **self.server.core.gaze.snapshot()})
        elif parsed.path == "/health":
            self.send_json(self.server.core.health())
        elif parsed.path == '/mouth/state':
            mouth = self.server.core.mouth
            self.send_json({'ok': True, 'enabled': mouth is not None,
                            **(mouth.status() if mouth is not None else {})})
        elif parsed.path == '/eyes/state':
            eyes = self.server.core.eyes
            self.send_json({'ok': True, 'connection': eyes.status,
                            'firmware_profile': eyes.firmware_version,
                            'boot_banner_verified': eyes._firmware_verified,
                            'mode': eyes.firmware_mode})
        elif parsed.path=='/calibration/state':
            self.send_json({'ok':True,**self.server.core.calibration.snapshot()})
        elif urlsplit(self.path).path == "/audio/state":
            self.send_json({"ok": True, **self.server.core.audio.listening_status()})
        elif parsed.path == '/audio/session':
            self.send_json({'ok': True, **self.server.core.voice_session.snapshot()})
        elif urlsplit(self.path).path == "/ai/usage":
            self.send_json({"ok": True, **self.server.core.ai_usage()})
        elif urlsplit(self.path).path == "/network/state":
            self.send_json({"ok": True, **self.server.core.offline.snapshot()})
        elif urlsplit(self.path).path == "/behavior/state":
            self.send_json({"ok": True, **self.server.core.behavior.snapshot()})
        elif urlsplit(self.path).path == "/behavior/presentation":
            self.send_json(self.server.core.behavior.presentation())
        else:
            self.send_json({"ok": False, "error": "unknown route"}, 404)

    def do_POST(self):
        # Browsers may control the robot only from this local page. CLI/vision
        # clients without Origin retain their existing loopback interface.
        origin = self.headers.get('Origin')
        if origin is not None and origin != 'http://' + self.headers.get('Host', ''):
            self.send_json({'ok': False, 'error': 'foreign origin refused'}, 403)
            return
        if self.path not in {"/chat", "/chat/interrupt", "/audio/microphone", "/audio/silent",
                             "/behavior/initiatives", "/behavior/night", '/api/vision', '/gaze/control', '/eyes/stop', '/eyes/connect', '/audio/session', '/conversation/stop', '/conversation/attention', '/conversation/interrupt', '/interactions/stop', '/mobile/pairing', '/mobile/recovery', '/companion/gaze', '/servos/control','/calibration/control','/sleep/control','/power/prepare','/companion/preferences'}:
            self.send_json({"ok": False, "error": "unknown route"}, 404)
            return
        try:
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("transfer encoding unsupported")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                self.send_json({"ok": False, "error": "body must contain 1 to 16384 bytes"}, 413)
                return
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("incomplete body")
            payload = json.loads(body)
            if self.path=='/power/prepare':
                if not isinstance(payload,dict) or set(payload)!={'request_id','simulate'}:raise ValueError('invalid power preparation')
                self.send_json(self.server.core.power.prepare(payload['request_id'],payload['simulate']));return
            if self.server.core.power.active and self.path not in {'/interactions/stop','/eyes/stop','/conversation/stop'}:
                raise PowerError('shutdown_in_progress')
            if self.path == '/companion/preferences':
                if (self.client_address[0] not in {'127.0.0.1', '::1'} or
                        urlsplit('//' + self.headers.get('Host', '')).hostname not in {'localhost', '127.0.0.1', '::1'}):
                    self.send_json({'ok': False}, 403)
                    return
                if self.headers.get('Content-Type','').split(';')[0] != 'application/json':
                    raise ValueError('json required')
                self.send_json({'ok': True, **self.server.core.companion.handle(payload)})
                return
            if self.path=='/sleep/control':
                if not isinstance(payload,dict) or set(payload)!={'action'} or type(payload.get('action')) is not str:raise ValueError('invalid sleep payload')
                self.send_json({'ok':True,**self.server.core.sleep_mode.control(payload['action'])});return
            if self.path=='/calibration/control':
                self.send_json({'ok':True,**self.server.core.calibration.control(payload)})
                return
            if self.path=='/servos/control':
                if (not isinstance(payload,dict) or type(payload.get('action')) is not str or payload.get('action') not in {'neutral','release','finish'}
                        or set(payload)!=( {'action','mechanisms_clear'} if payload.get('action')=='neutral' else {'action'})
                        or (payload.get('action')=='neutral' and payload.get('mechanisms_clear') is not True)):
                    raise ValueError('invalid maintenance action')
                self.send_json({'ok':True,**self.server.core.servos.control(payload['action'],
                    mechanisms_clear=payload.get('mechanisms_clear',False))})
                return
            if self.path == '/eyes/connect':
                if not isinstance(payload, dict) or payload:
                    raise ValueError('empty object required')
                self.server.core.eyes.connect()
                self.send_json({'ok': True, 'status': str(self.server.core.eyes.get_status())})
                return
            if self.path in {'/mobile/pairing','/mobile/recovery'}:
                if not isinstance(payload, dict) or payload:
                    raise ValueError('empty object required')
                self.send_json({'ok': True, **self.server.core.mobile_pairing(recovery=self.path=='/mobile/recovery')})
                return
            if self.path == '/companion/gaze':
                if not isinstance(payload, dict) or set(payload) != {'enabled'}:
                    raise ValueError('enabled required')
                self.send_json({'ok': True, **self.server.core.control_companion_gaze(payload['enabled'])})
                return
            if self.path in {'/conversation/attention', '/conversation/interrupt', '/interactions/stop'}:
                if not isinstance(payload, dict) or payload:
                    raise ValueError('empty object required')
                core = self.server.core
                if self.path == '/conversation/attention':
                    state = core.voice_session.confirm_attention()
                elif self.path == '/conversation/interrupt':
                    core.interrupt()
                    state = core.voice_session.snapshot()
                else:
                    # Latch gaze STOP before any serial wait or slow capture close.
                    core.servos.cancel()
                    with core.gaze._lock:
                        core.gaze.tracker.stopped = True
                        core.gaze.tracker.epoch += 1
                    core.interrupt()
                    core.set_initiatives(False)
                    try:
                        core.eyes.stop()
                    except EyesError:
                        raise ServoMaintenanceError('servo_stop_unconfirmed') from None
                    finally:
                        core.voice_session.stop()
                        core.audio.disable_microphone()
                    state = core.voice_session.snapshot()
                self.send_json({'ok': True, **state})
                return
            if self.path == '/conversation/stop':
                if not isinstance(payload, dict) or payload:
                    raise ValueError('stop takes an empty object')
                self.server.core.interrupt()
                state = self.server.core.voice_session.stop()
                self.server.core.audio.disable_microphone()
                self.send_json({'ok': True, **state})
                return
            if self.path == '/audio/session':
                if not isinstance(payload, dict):
                    raise ValueError('invalid session')
                if payload == {'enabled': False}:
                    state = self.server.core.voice_session.stop()
                elif set(payload) == {'seconds', 'attention_confirmed'}:
                    if self.server.core.state != 'idle':
                        raise VoiceSessionBusy('conversation already active')
                    state = self.server.core.start_voice_session(payload['seconds'],
                              attention_confirmed=payload['attention_confirmed'])
                elif (set(payload) == {'mode', 'attention_confirmed'} and payload['mode'] == 'continuous'
                      and payload['attention_confirmed'] is True):
                    if self.server.core.state != 'idle':
                        raise VoiceSessionBusy('conversation already active')
                    state = self.server.core.start_voice_session(continuous=True, attention_confirmed=True)
                else:
                    raise ValueError('invalid session')
                self.send_json({'ok': True, **state})
                return
            if self.path == '/eyes/stop':
                if not isinstance(payload, dict) or payload:
                    raise ValueError('STOP takes an empty object')
                # This route deliberately bypasses the conversation lock. The
                # driver's observer latches STOP before waiting for serial I/O.
                self.send_json({'ok': True, 'reply': self.server.core.eyes.stop()})
                return
            if self.path == '/api/vision':
                try:
                    self.server.core.observe_vision(payload)
                except (TypeError, ValueError):
                    self.send_json({'ok': False, 'error': 'invalid vision frame'}, 400)
                    return
                self.send_json({'ok': True})
                return
            if self.path == '/gaze/control':
                if self.server.core.sleep_mode.active and payload.get('mode')!='STOP':raise ServoMaintenanceError('robot_sleeping')
                if self.server.core.servos.active and payload.get('mode')!='STOP':
                    raise ServoMaintenanceError('servo_maintenance')
                if not isinstance(payload, dict) or set(payload) - {'enabled', 'simulation', 'mode', 'target_id', 'target_point', 'resume', 'range_fraction'}:
                    raise ValueError('invalid gaze control')
                try:
                    state = self.server.core.gaze.control(enabled=payload.get('enabled'),
                        simulation=payload.get('simulation'), mode=payload.get('mode'),
                        target_id=payload.get('target_id'), select='target_id' in payload,
                        target_point=payload.get('target_point'),
                        resume=payload.get('resume', False), range_fraction=payload.get('range_fraction'))
                except PermissionError:
                    self.send_json({'ok': False, 'error': 'real gaze requires approved firmware and configuration'}, 409)
                    return
                self.send_json({'ok': True, **state})
                return
            if self.path.startswith("/behavior/"):
                if not isinstance(payload, dict):
                    raise ValueError("invalid behavior payload")
                if self.path == "/behavior/initiatives":
                    self.server.core.set_initiatives(payload.get("enabled"))
                else:
                    self.server.core.behavior.set_night_mode(payload.get("mode"))
                self.send_json({"ok": True, **self.server.core.behavior.snapshot()})
                return
            if self.path == "/chat/interrupt":
                if not isinstance(payload, dict):
                    raise ValueError("invalid interrupt payload")
                self.send_json({"ok": True, "interrupted": self.server.core.interrupt()})
                return
            if self.path.startswith("/audio/"):
                if not isinstance(payload, dict) or type(payload.get("enabled")) is not bool:
                    raise ValueError("enabled must be boolean")
                audio = self.server.core.audio
                if self.path == "/audio/silent":
                    audio.set_silent(payload["enabled"])
                elif payload["enabled"]:
                    with self.server.core.servos.action_lock:
                        if self.server.core.sleep_mode.active:raise CapturePreparationError('robot_sleeping')
                        if self.server.core.servos.active:raise CapturePreparationError('servo_maintenance')
                        audio.enable_microphone()
                else:
                    self.server.core.voice_session.stop()
                    audio.disable_microphone()
                self.send_json({"ok": True, **audio.listening_status()})
                return
            if not isinstance(payload, dict) or type(payload.get("speak", False)) is not bool:
                raise ValueError("invalid chat payload")
            result = self.server.core.chat(payload.get("text"), speak=payload.get("speak", False))
            self.send_json({"ok": True, **result})
        except PowerError as exc:
            self.send_json({'ok':False,'code':exc.code},503 if exc.code!='shutdown_in_progress' else 409)
        except ServoMaintenanceError as exc:
            self.send_json({'ok':False,'code':exc.code,'error':'maintenance command refused'},
                           503 if exc.code in {'servo_unavailable','servo_stop_unconfirmed','servo_neutral_unconfirmed','sleep_unconfirmed','sleep_state_unwritable'} else 409)
        except CapturePreparationError as exc:
            self.send_json({'ok': False, 'code': exc.code, 'error': 'capture preparation unavailable'}, 503)
        except (BusyError, VoiceSessionBusy):
            self.send_json({"ok": False, "code": "conversation_busy", "error": "conversation busy"}, 409)
        except TurnCancelled:
            self.send_json({"ok": False, "error": "conversation interrupted"}, 409)
        except (ValueError, UnicodeError):
            self.send_json({"ok": False, "error": "invalid chat payload"}, 400)
        except Exception as exc:
            logging.getLogger(__name__).error("chat_failed reason=%s", type(exc).__name__)
            self.send_json({"ok": False, "error": "local service failure"}, 500)
