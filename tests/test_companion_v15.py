"""Companion 1.5: simulated controllers, isolated storage, no real speech."""
import json
import tempfile
import threading
import unittest
from array import array
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from volpe.api import CoreServer
from volpe.audio import attenuate_pcm
from volpe.config import load_config
from volpe.core import BrainCore, BusyError
from volpe.conversation_ui import HTML


class CompanionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
                           memory_path=Path(folder.name)/'test.db')
        self.core = BrainCore.from_config(self.cfg)
        self.addCleanup(self.core.close)
        self.control = self.core.companion

    def test_profile_restore_and_bounds(self):
        for bad in ({'volume':101}, {'rate':True}, {'vertical_min_us':1200},
                    {'vertical_max_speed':21}, {'hardware_authorized':True}, {'humor':-1}):
            with self.assertRaises(ValueError):
                self.control.handle({'action':'save','values':bad})
        self.assertFalse(self.control.path.exists())
        self.control.handle({'action':'save','values':{
            'volume':45,'rate':145,'humor':2,'vertical_anchor_fraction':38}})
        other = BrainCore.from_config(self.cfg)
        self.addCleanup(other.close)
        self.assertEqual(other.audio.companion_volume,45)
        self.assertEqual(other.audio.local_tts_rate,145)
        self.assertIn('humour',other.companion.prompt())
        self.assertEqual(other.gaze.tracker.settings,replace(self.cfg.gaze,vertical_anchor_fraction=.38))
        self.assertTrue(other.gaze.simulation)

    def test_notes_stale_edit_and_confirmation(self):
        self.core.memory.add('Essai')
        listing = {'action':'list','offset':0}
        n = self.control.handle(listing)['notes'][0]
        key = dict(id=n['id'],version=n['version'])
        with self.assertRaises(ValueError):
            self.control.handle(dict(key,action='delete',confirm=False))
        with patch.object(self.core.memory,'clock',return_value=n['version']+1):
            self.control.handle(dict(key,action='edit',text='Essai corrigé'))
        self.assertTrue(self.control.handle(dict(key,action='delete',confirm=True))['conflict'])
        n = self.control.handle(listing)['notes'][0]
        self.assertEqual(n['text'],'Essai corrigé')
        self.control.handle(dict(key,action='delete',confirm=True,version=n['version']))
        self.assertEqual(self.control.handle(listing)['notes'],[])

    def test_no_expression_without_explicit_clearance_or_after_stop(self):
        data = {'action':'expression','name':'HAPPY','clear':True}
        with patch.object(self.core.behavior,'apply_expression_intent',return_value='OK:EXPR') as send:
            for bad in [dict(data,clear=False),dict(data,name='START'),dict(data,channel=3)]:
                with self.assertRaises(ValueError):
                    self.control.handle(bad)
            self.core.gaze.tracker.stopped=True
            with self.assertRaises(BusyError):
                self.control.handle(data)
            send.assert_not_called()
            self.core.gaze.tracker.stopped=False
            self.control.handle(data)
            with self.assertRaises(BusyError):
                self.control.handle(data)
            send.assert_called_once_with('HAPPY',self.core.eyes)

    def test_only_volume_changes_during_listening(self):
        with patch.object(self.core.voice_session,'snapshot',return_value={'active':True}):
            with self.assertRaises(BusyError):
                self.control.handle({'action':'save','values':{'rate':145}})
            self.assertFalse(self.control.path.exists())
            self.control.handle({'action':'save','values':{'volume':20}})
            self.assertEqual(self.core.audio.companion_volume,20)

    def test_volume_never_boosts(self):
        raw=array('h',[-12000,0,12000]).tobytes()
        self.assertEqual(attenuate_pcm(raw,0),bytes(len(raw)))
        self.assertEqual(max(array('h',attenuate_pcm(raw,50))),6000)
        self.assertEqual(attenuate_pcm(raw,100),raw)
        with self.assertRaises(ValueError):
            attenuate_pcm(raw,110)

    def test_loopback_contract(self):
        server=CoreServer(('127.0.0.1',0), self.core)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        def call(payload):
            req=Request('http://127.0.0.1:%d/companion/preferences'%server.server_port,
                        data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
            with urlopen(req,timeout=3) as response:
                self.assertEqual(response.headers['Cache-Control'],'no-store')
                return json.load(response)
        self.assertEqual(call({'action':'read'})['values']['vertical_anchor_fraction'],35)
        with self.assertRaises(HTTPError) as err:
            call({'action':'save','values':{'port':'invalid'}})
        self.assertEqual(err.exception.code,400)
        err.exception.close()

    def test_all_panels_and_safety_controls(self):
        for name in ('home','conversation','notes','look','personality','faces','status','control','servos','calibration'):
            self.assertEqual(HTML.count('id="'+name+'-panel"'),1)
        for name in ('emergency','sleep','pair','stop','cal-begin','poweroff','recovery','logout'):
            self.assertEqual(HTML.count('id="'+name+'"'),1)
