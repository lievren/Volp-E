"""Optional authenticated HTTPS boundary; the sole Brain API stays on loopback."""
import argparse
import hmac
import ipaddress
import json
import signal
import ssl
import threading
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .api import CoreServer, CoreHandler
from .conversation_ui import HTML
from .mobile_assets import MANIFEST, WORKER, icon
from .mobile_auth import MobileAuth
from .system_control import SystemControl, SystemControlError

POSTS = {'/audio/session', '/conversation/stop', '/conversation/attention',
         '/conversation/interrupt', '/interactions/stop', '/gaze/control', '/companion/gaze', '/servos/control','/calibration/control','/sleep/control', '/companion/preferences'}


class MobileServer(CoreServer):
    def __init__(self, address, auth, context, allowed_hosts, upstream='http://127.0.0.1:8766'):
        if not upstream.startswith('http://127.0.0.1:') or '/' in upstream[len('http://127.0.0.1:'):]:
            raise ValueError('upstream must be the fixed loopback Brain')
        self.auth, self.tls, self.allowed_hosts, self.upstream = auth, context, set(allowed_hosts), upstream
        self.system_control=SystemControl()
        self.proxy_slots=threading.BoundedSemaphore(3)
        super().__init__(address, None, handler=MobileHandler, max_workers=6)

    def process_request_thread(self, request, client_address):
        try:
            if not ipaddress.ip_address(client_address[0]).is_private:
                raise ValueError('non-private source')
            request = self.tls.wrap_socket(request, server_side=True)
        except (OSError, ValueError):
            self.shutdown_request(request)
            self.slots.release()
            return
        super().process_request_thread(request, client_address)


class MobileHandler(CoreHandler):
    def _host(self):
        host = self.headers.get('Host', '')
        return host if host in self.server.allowed_hosts else None

    def _token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', '')[:2048])
            return cookie['__Host-volpe'].value if '__Host-volpe' in cookie else ''
        except Exception:
            return ''

    def _static(self, body, mime):
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._host():
            return self.send_json({'ok': False}, 403)
        if self.path in {'/', '/conversation'}:
            return self._static(HTML.encode(), 'text/html; charset=utf-8')
        assets = {'/manifest.webmanifest': (MANIFEST, 'application/manifest+json'),
                  '/sw.js': (WORKER, 'text/javascript')}
        if self.path in assets:
            return self._static(*assets[self.path])
        if self.path in {'/icon192.png', '/icon512.png'}:
            return self._static(icon(192 if '192' in self.path else 512), 'image/png')
        token = self._token()
        authenticated = self.server.auth.authenticated(token)
        if self.path == '/auth/state':
            return self.send_json({'ok': True, 'required': True, 'authenticated': authenticated,
                                   'csrf': self.server.auth.csrf(token) if authenticated else None})
        if not authenticated:
            return self.send_json({'ok': False, 'error': 'pairing required'}, 401)
        if self.path=='/system/state':
            return self.send_json(self.server.system_control.status())
        if self.path not in {'/conversation/state', '/components/state','/calibration/state','/performance/state'}:
            return self.send_json({'ok': False}, 404)
        self._proxy()

    def _proxy(self, data=None):
        # Leave workers available for authentication/system controls when Brain
        # requests are stalled. No extra permanent service or network port.
        if not self.server.proxy_slots.acquire(False):
            return self.send_json({'ok':False,'code':'brain_unavailable'},503)
        try:self._proxy_request(data)
        finally:self.server.proxy_slots.release()

    def _proxy_request(self, data=None):
        # No browser-supplied URL, credentials or proxy headers reach the Brain.
        try:
            request = Request(self.server.upstream+self.path, data=data,
                              headers={'Content-Type': 'application/json'})
            with urlopen(request, timeout=8 if data is not None else 3) as response:
                body = response.read(65537)
                if len(body) > 65536:
                    raise ValueError('oversized response')
                self.send_json(json.loads(body), response.status)
        except HTTPError as exc:
            code = None
            try:
                value=json.loads(exc.read(2048))
                if value.get('code') in {'shutdown_in_progress','eyes_unavailable','quiet_eyes_unsupported','conversation_busy',
                        'servo_maintenance','servo_unavailable','maintenance_busy','maintenance_interrupted',
                        'stop_conversation_for_maintenance','maintenance_state_unwritable','maintenance_state_unreadable',
                        'maintenance_firmware_unsupported','servo_stop_unconfirmed','servo_neutral_unconfirmed',
                        'calibration_busy','calibration_firmware_required','calibration_expired','calibration_session_invalid',
                        'calibration_sequence','calibration_marks_invalid','calibration_unconfirmed'}:
                    code=value['code']
            except (ValueError,OSError):pass
            exc.close()
            self.send_json({'ok': False, 'error': 'Brain refused command', 'code':code}, exc.code)
        except (OSError, ValueError):
            self.send_json({'ok': False, 'error': 'Brain unavailable', 'code':'brain_unavailable'}, 503)

    def do_POST(self):
        host = self._host()
        if (not host or self.headers.get('Origin') != 'https://'+host
                or self.headers.get('Content-Type', '').split(';')[0] != 'application/json'):
            return self.send_json({'ok': False}, 403)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if self.headers.get('Transfer-Encoding') or not 0 < length <= (12288 if self.path == '/companion/preferences' else 1024):
                raise ValueError('invalid body')
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError('incomplete body')
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError('invalid object')
        except (ValueError, UnicodeError):
            return self.send_json({'ok': False}, 400)
        if self.path == '/auth/pair':
            token = self.server.auth.pair(payload.get('code'))
            if token is None:
                return self.send_json({'ok': False, 'error': 'code invalid, expired or rate limited'}, 403)
            result = json.dumps({'ok': True}).encode()
            self.send_response(200)
            self.send_header('Set-Cookie', '__Host-volpe='+token+'; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000')
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(result)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(result)
            return
        token = self._token()
        if not self.server.auth.authenticated(token):
            return self.send_json({'ok': False}, 401)
        csrf = self.headers.get('X-Volpe-CSRF', '')
        if not csrf.isascii() or not hmac.compare_digest(csrf, self.server.auth.csrf(token)):
            return self.send_json({'ok': False, 'code':'csrf_expired'}, 403)
        if self.path == '/auth/logout':
            self.server.auth.revoke(token)
            return self.send_json({'ok': True})
        if self.path=='/system/control':
            try:return self.send_json(self.server.system_control.schedule(payload),202)
            except SystemControlError as error:
                status=400 if error.code in {'control_invalid_request','control_power_off_required'} else 409 if error.code in {'control_busy','control_rate_limited','control_id_conflict'} else 503
                return self.send_json({'ok':False,'code':error.code},status)
        if self.path not in POSTS:
            return self.send_json({'ok': False}, 404)
        if self.path=='/sleep/control' and (set(payload)!={'action'} or type(payload.get('action')) is not str or payload['action'] not in {'sleep','wake'}):
            return self.send_json({'ok':False},400)
        if self.path=='/servos/control':
            if (type(payload.get('action')) is not str or payload.get('action') not in {'neutral','release','finish'}
                    or set(payload)!=( {'action','mechanisms_clear'} if payload.get('action')=='neutral' else {'action'})
                    or (payload.get('action')=='neutral' and payload.get('mechanisms_clear') is not True)):
                return self.send_json({'ok':False,'error':'invalid maintenance action'},400)
        # Raw gaze commands remain restricted to the existing enable switch.
        if self.path == '/gaze/control' and (set(payload) != {'enabled'} or type(payload['enabled']) is not bool):
            return self.send_json({'ok': False}, 400)
        self._proxy(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args()
    data = json.loads(args.config.read_text())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(data['certificate'], data['key'])
    auth = MobileAuth(data['auth_directory'])
    server = MobileServer((data['host'], data['port']), auth, context, data['allowed_hosts'])
    from .mobile_network import watch
    stop_network = threading.Event()
    watcher = threading.Thread(target=watch, args=(server, args.config, stop_network), daemon=True, name='volpe-mobile-address')
    watcher.start()
    def stop(*_):
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever(poll_interval=.2)
    finally:
        stop_network.set()
        watcher.join(2)
        server.server_close()
        auth.close()


if __name__ == '__main__':
    main()
