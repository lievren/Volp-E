"""Actual TLS + cookie/CSRF boundary, using an explicitly trusted test certificate."""
import json
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import BaseHTTPRequestHandler, HTTPServer

from volpe.mobile_auth import MobileAuth
from volpe.mobile_gateway import MobileServer


@unittest.skipUnless(shutil.which('openssl'), 'OpenSSL required for real TLS test')
class MobileGatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = tempfile.TemporaryDirectory()
        cls.root = Path(cls.files.name)
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-keyout',str(cls.root/'key.pem'),'-out',str(cls.root/'cert.pem'),'-subj','/CN=localhost',
            '-addext','subjectAltName=IP:127.0.0.1,DNS:localhost'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):cls.files.cleanup()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.auth = MobileAuth(self.folder.name)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(self.root/'cert.pem'),str(self.root/'key.pem'))
        self.server = MobileServer(('127.0.0.1',0),self.auth,context,[])
        self.host = '127.0.0.1:'+str(self.server.server_port)
        self.server.allowed_hosts = {self.host}
        self.base = 'https://'+self.host
        self.client = ssl.create_default_context(cafile=str(self.root/'cert.pem'))
        self.thread = threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.01})
        self.thread.start()

    def tearDown(self):
        self.server.shutdown();self.thread.join(3);self.server.server_close()
        self.auth.close();self.folder.cleanup()

    def request(self,path,data=None,headers=None):
        return urlopen(Request(self.base+path,data=None if data is None else json.dumps(data).encode(),
            headers={'Content-Type':'application/json','Origin':self.base,**(headers or {})}),context=self.client,timeout=4)

    def test_assets_are_public_state_is_private_and_origin_is_checked(self):
        for path in ('/','/manifest.webmanifest','/sw.js','/icon192.png'):
            with self.request(path) as response:self.assertEqual(response.status,200)
        for path,data,headers,status in (
                ('/conversation/state',None,{},401),
                ('/components/state',None,{},401),
                ('/companion/preferences',{'action':'list','offset':0},{},401),
                ('/system/state',None,{},401),
                ('/system/control',{'target':'shutdown'},{},401),
                ('/performance/state',None,{},401),
                ('/calibration/state',None,{},401),
                ('/calibration/control',{'action':'stop'},{},401),
                ('/sleep/control',{'action':'sleep'},{},401),
                ('/auth/pair',{'code':'12345678'},{'Origin':'https://evil.invalid'},403),
                ('/',None,{'Host':'evil.invalid'},403)):
            with self.assertRaises(HTTPError) as caught:self.request(path,data,headers)
            self.assertEqual(caught.exception.code,status);caught.exception.close()

    def test_preferences_via_paired_gateway(self):
        from dataclasses import replace
        from volpe.api import CoreServer
        from volpe.config import load_config
        from volpe.core import BrainCore
        cfg = load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json')
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        core = BrainCore.from_config(replace(cfg, memory_path=Path(storage.name)/'test.db'))
        self.addCleanup(core.close)
        brain = CoreServer(('127.0.0.1',0),core)
        self.addCleanup(brain.server_close)
        threading.Thread(target=brain.serve_forever,daemon=True).start()
        self.addCleanup(brain.shutdown)
        self.server.upstream = 'http://127.0.0.1:'+str(brain.server_port)
        with self.request('/auth/pair',{'code':self.auth.pairing_code()['code']}) as response:
            headers = {'Cookie':response.headers['Set-Cookie'].split(';')[0]}
        with self.request('/auth/state',headers=headers) as response:
            headers['X-Volpe-CSRF'] = json.load(response)['csrf']
        def submit(data):
            with self.request('/companion/preferences',data,headers) as response:
                return json.load(response)
        self.assertEqual(submit({'action':'save','values':{'volume':48}})['values']['volume'],48)
        self.assertEqual(core.audio.companion_volume,48)
        core.memory.add('Projet Atlas')
        entry=submit({'action':'list','offset':0})['notes'][0]
        submit({'action':'edit','id':entry['id'],'version':entry['version'],'text':'été '*350})
        self.assertEqual(core.memory.get(entry['id']).text,('été '*350).strip())
        with self.assertRaises(HTTPError) as caught:
            submit({'action':'save','values':{'vertical_max_us':2000}})
        self.assertEqual(caught.exception.code,400)
        caught.exception.close()

    def test_pair_cookie_csrf_and_restricted_proxy(self):
        code = self.auth.pairing_code()['code']
        with self.request('/auth/pair',{'code':code}) as response:
            cookie = response.headers['Set-Cookie']
            self.assertIn('HttpOnly',cookie);self.assertIn('Secure',cookie);self.assertIn('SameSite=Strict',cookie)
            token_cookie = cookie.split(';')[0]
        with self.request('/auth/state',headers={'Cookie':token_cookie}) as response:
            auth = json.load(response)
            self.assertTrue(auth['authenticated'])
        for path,data,headers,status in (
                ('/conversation/stop',{}, {'Cookie':token_cookie},403),
                ('/companion/preferences',{'action':'list','offset':0},{'Cookie':token_cookie},403),
                ('/system/control',{'target':'shutdown','confirmed':True},{'Cookie':token_cookie},403),
                ('/power/prepare',{'request_id':'a'*32,'simulate':False},{'Cookie':token_cookie,'X-Volpe-CSRF':auth['csrf']},404),
                ('/sleep/control',{'action':'sleep'}, {'Cookie':token_cookie},403),
                ('/sleep/control',{'action':'sleep','channel':4}, {'Cookie':token_cookie,'X-Volpe-CSRF':auth['csrf']},400),
                ('/calibration/control',{'action':'begin','initial_us':1500,'mechanically_prepared':True},{'Cookie':token_cookie},403),
                ('/mobile/pairing',{}, {'Cookie':token_cookie,'X-Volpe-CSRF':auth['csrf']},404),
                ('/gaze/control',{'range_fraction':1}, {'Cookie':token_cookie,'X-Volpe-CSRF':auth['csrf']},400)):
            with self.assertRaises(HTTPError) as caught:self.request(path,data,headers)
            self.assertEqual(caught.exception.code,status);caught.exception.close()
        for payload in ({'action':'neutral'},{'action':'neutral','mechanisms_clear':True,'channel':3},
                        {'action':[]},{'action':'PWM','pulse':1500}):
            with self.assertRaises(HTTPError) as caught:
                self.request('/servos/control',payload,{'Cookie':token_cookie,'X-Volpe-CSRF':auth['csrf']})
            self.assertEqual(caught.exception.code,400);caught.exception.close()
        with self.request('/auth/logout',{}, {'Cookie':token_cookie,'X-Volpe-CSRF':auth['csrf']}) as response:
            self.assertTrue(json.load(response)['ok'])
        with self.request('/auth/state',headers={'Cookie':token_cookie}) as response:self.assertFalse(json.load(response)['authenticated'])

    def test_authenticated_proxy_reuses_fixed_brain_and_does_not_expose_other_routes(self):
        class Upstream(BaseHTTPRequestHandler):
            def do_GET(self):
                data=b'{"ok":true,"components":"read-only"}'
                self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                data = b'{"ok":true,"test":"same-Brain"}'
                self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def log_message(self,*args):pass
        upstream = HTTPServer(('127.0.0.1',0),Upstream)
        thread = threading.Thread(target=upstream.serve_forever,kwargs={'poll_interval':.01});thread.start()
        self.server.upstream = 'http://127.0.0.1:'+str(upstream.server_port)
        token = self.auth.pair(self.auth.pairing_code()['code'])
        headers = {'Cookie':'__Host-volpe='+token,'X-Volpe-CSRF':self.auth.csrf(token)}
        try:
            with self.request('/components/state',headers=headers) as response:
                self.assertEqual(json.load(response)['components'],'read-only')
            for action in ('sleep','wake'):
                with self.request('/sleep/control',{'action':action},headers) as response:self.assertEqual(json.load(response)['test'],'same-Brain')
            with self.request('/conversation/stop',{},headers) as response:
                self.assertEqual(json.load(response)['test'],'same-Brain')
            with self.request('/calibration/state',headers=headers) as response:
                self.assertEqual(response.status,200)
            with self.request('/calibration/control',{'action':'stop'},headers) as response:
                self.assertEqual(json.load(response)['test'],'same-Brain')
            with self.request('/servos/control',{'action':'neutral','mechanisms_clear':True},headers) as response:
                self.assertEqual(json.load(response)['test'],'same-Brain')
            with self.assertRaises(HTTPError) as caught:self.request('/chat',{'text':'ignored'},headers)
            self.assertEqual(caught.exception.code,404);caught.exception.close()
            with self.assertRaises(HTTPError) as caught:self.request('/mobile/ca.key',headers=headers)
            self.assertEqual(caught.exception.code,404);caught.exception.close()
        finally:upstream.shutdown();thread.join(3);upstream.server_close()

    def test_fixed_error_code_reaches_browser_without_private_upstream_details(self):
        class Upstream(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                body=b'{"ok":false,"code":"eyes_unavailable","error":"PRIVATE PATH AND TOKEN"}'
                self.send_response(503);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            def log_message(self,*args):pass
        upstream=HTTPServer(('127.0.0.1',0),Upstream)
        thread=threading.Thread(target=upstream.serve_forever,kwargs={'poll_interval':.01});thread.start()
        self.server.upstream='http://127.0.0.1:'+str(upstream.server_port)
        token=self.auth.pair(self.auth.pairing_code()['code'])
        headers={'Cookie':'__Host-volpe='+token,'X-Volpe-CSRF':self.auth.csrf(token)}
        try:
            with self.assertRaises(HTTPError) as caught:self.request('/audio/session',{'mode':'continuous','attention_confirmed':True},headers)
            value=json.load(caught.exception);caught.exception.close()
            self.assertEqual(value['code'],'eyes_unavailable');self.assertNotIn('PRIVATE',json.dumps(value))
        finally:upstream.shutdown();thread.join(3);upstream.server_close()

    def test_management_stays_authenticated_and_never_proxies_to_brain(self):
        from unittest.mock import Mock
        self.server.system_control.status=Mock(return_value={'ok':True,'available':True,'jobs':[]})
        self.server.system_control.schedule=Mock(return_value={'ok':True,'status':'scheduled'})
        payload={'target':'mouth','request_id':'a'*32,'confirmed':True,'power_off_confirmed':False}
        with self.assertRaises(HTTPError) as caught:self.request('/system/control',payload)
        self.assertEqual(caught.exception.code,401);caught.exception.close()
        self.server.system_control.schedule.assert_not_called()
        token=self.auth.pair(self.auth.pairing_code()['code']);headers={'Cookie':'__Host-volpe='+token}
        with self.assertRaises(HTTPError) as caught:self.request('/system/control',payload,headers)
        self.assertEqual(caught.exception.code,403);caught.exception.close()
        self.server.system_control.schedule.assert_not_called()
        headers['X-Volpe-CSRF']=self.auth.csrf(token)
        with self.request('/system/state',headers=headers) as response:self.assertTrue(json.load(response)['available'])
        with self.request('/system/control',payload,headers) as response:self.assertEqual(response.status,202)
        self.server.system_control.schedule.assert_called_once_with(payload)
        for _ in range(3):self.assertTrue(self.server.proxy_slots.acquire(False))
        try:
            with self.assertRaises(HTTPError) as caught:self.request('/conversation/state',headers=headers)
            self.assertEqual(caught.exception.code,503);caught.exception.close()
            with self.request('/system/state',headers=headers) as response:self.assertTrue(json.load(response)['available'])
        finally:
            for _ in range(3):self.server.proxy_slots.release()
