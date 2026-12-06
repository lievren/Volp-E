"""Network-risk guardrails, with a fake supplicant and no real network edits."""
import copy
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tools import pi_hotspot_setup as wifi


class FakeControl:
    def __init__(self):
        self.networks={0:{'ssid':'"Maison"','disabled':'0','priority':'0'}}
        self.saved=copy.deepcopy(self.networks);self.active=0;self.commands=[]

    def request(self,command):
        self.commands.append(command)
        if command=='STATUS':return 'wpa_state=COMPLETED\nid='+str(self.active)
        if command=='GET_CAPABILITY key_mgmt':return 'WPA-PSK'
        if command=='LIST_NETWORKS':return 'network id / ssid / bssid / flags\n'+'\n'.join(str(n)+'\tname\tany\t'+('[DISABLED]' if data['disabled']=='1' else '[CURRENT]') for n,data in self.networks.items())
        if command=='ADD_NETWORK':
            number=max(self.networks)+1;self.networks[number]={'disabled':'1'};return str(number)
        if command.startswith('GET_NETWORK '):
            _,number,key=command.split(' ',2);return self.networks[int(number)].get(key,'FAIL')
        if command.startswith('SET_NETWORK '):
            _,number,key,value=command.split(' ',3)
            if key=='ssid':value=json.dumps(bytes.fromhex(value).decode())
            self.networks[int(number)][key]=value;return 'OK'
        if command=='SAVE_CONFIG':self.saved=copy.deepcopy(self.networks);return 'OK'
        if command.startswith('REMOVE_NETWORK '):self.networks.pop(int(command.split()[1]));return 'OK'
        if command.startswith('SELECT_NETWORK '):self.active=int(command.split()[1]);return 'OK'
        if command.startswith('ENABLE_NETWORK '):self.networks[int(command.split()[1])]['disabled']='0';return 'OK'
        if command=='RECONFIGURE':self.networks=copy.deepcopy(self.saved);return 'OK'
        if command=='REASSOCIATE':self.active=next(n for n,d in self.networks.items() if d['disabled']=='0');return 'OK'
        raise AssertionError('unexpected fake operation')

    def ok(self,command):
        if self.request(command)!='OK':raise wifi.WifiError('refused')


class HotspotTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name);self.config=self.root/'wpa.conf';self.config.write_text('ORIGINAL HOME SETTINGS')
        self.state=self.root/'private';self.ctrl=FakeControl()

    def prepare(self):return wifi.prepare(self.ctrl,'Mon Samsung','test-password-123',self.state,self.config)

    def test_prepare_adds_disabled_profile_preserves_home_and_never_sends_plain_password(self):
        self.assertFalse(self.prepare()['connection_changed'])
        self.assertEqual(self.ctrl.active,0)
        self.assertEqual(self.ctrl.networks[1]['disabled'],'1')
        self.assertEqual(self.ctrl.networks[1]['priority'],'-10')
        self.assertEqual((self.state/'before-setup.conf').read_bytes(),self.config.read_bytes())
        self.assertNotIn('test-password-123','\n'.join(self.ctrl.commands))
        expected=hashlib.pbkdf2_hmac('sha1',b'test-password-123',b'Mon Samsung',4096,32).hex()
        self.assertEqual(self.ctrl.networks[1]['psk'],expected)
        self.assertNotIn(expected,(self.state/'state.json').read_text())

    def test_invalid_inputs_never_add_network(self):
        for ssid,password in (('x'*33,'password-ok'),('Nom\nSSID','password-ok'),('Samsung','short')):
            with self.assertRaises(wifi.WifiError):wifi.prepare(self.ctrl,ssid,password,self.state,self.config)
        self.assertEqual(len(self.ctrl.networks),1)

    def test_timer_is_armed_and_checked_before_test_worker_and_no_inline_switch(self):
        self.prepare()
        calls=[]
        def run(command,**kwargs):calls.append(command);return SimpleNamespace(returncode=0)
        with patch.object(wifi.subprocess,'run',side_effect=run):wifi.arm_test(self.ctrl,self.state,self.config)
        self.assertIn('--on-active=180s',calls[0]);self.assertIn('--restore',calls[0])
        self.assertEqual(calls[1][:2],['systemctl','is-active'])
        self.assertIn('--execute-test',calls[2])
        self.assertFalse(any(c.startswith('SELECT_NETWORK') for c in self.ctrl.commands))

    def test_timer_failure_never_switches(self):
        self.prepare()
        with patch.object(wifi.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'fixture')):
            with self.assertRaises(subprocess.CalledProcessError):wifi.arm_test(self.ctrl,self.state,self.config)
        self.assertEqual(self.ctrl.active,0)

    def test_return_reloads_saved_configuration_without_losing_original_home(self):
        self.prepare();self.ctrl.ok('SELECT_NETWORK 1')
        with patch.object(wifi,'core',return_value={'ok':True}):wifi.restore(self.ctrl,self.state,self.config)
        self.assertEqual(self.ctrl.active,0)
        self.assertEqual(self.ctrl.networks[1]['disabled'],'1')
        self.assertTrue((self.state/'return.json').exists())
        self.config.write_text('EXTERNAL CHANGE')
        with self.assertRaises(wifi.WifiError):wifi.restore(self.ctrl,self.state,self.config)

    def test_auto_roaming_requires_finished_successful_test_and_home_connection(self):
        self.prepare()
        wifi.private_json(self.state/'test.json',{'hotspot_connected':True,'https_verified_on_hotspot':True})
        wifi.private_json(self.state/'return.json',{'return_home_requested':True})
        wifi.enable_roaming(self.ctrl,self.state,self.config)
        self.assertEqual(self.ctrl.networks[1]['disabled'],'0')
        self.assertEqual(self.ctrl.active,0)
