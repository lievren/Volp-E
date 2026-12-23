"""Privileged action logic uses fake runners only; never restart the test host."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from tools.pi_system_control import ControlStore,ControlError,dispatch,TARGETS
from volpe.system_control import SystemControl,SystemControlError

class ControlStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.now=[1000.];self.boot=['boot-a'];self.run=Mock(return_value=SimpleNamespace(returncode=0))
        self.prepare=Mock(return_value={'prepared':True,'servo_stop_confirmed':True})
        self.store=ControlStore(self.folder.name,self.run,lambda:self.now[0],lambda:self.boot[0],self.prepare);self.addCleanup(self.store.close)

    def test_no_confirmation_or_unknown_inputs_cannot_schedule(self):
        for body in ({}, {'op':'execute','request_id':'a'*32},
            {'op':'schedule','target':'pi','request_id':'a'*32,'confirmed':False,'power_off_confirmed':True},
            {'op':'schedule','target':'pi; shutdown now','request_id':'a'*32,'confirmed':True,'power_off_confirmed':True}):
            with self.assertRaises(ControlError):dispatch(self.store,body)
        with self.assertRaises(ControlError):self.store.schedule('pi','a'*32,False)
        self.run.assert_not_called()

    def test_deferred_schedule_is_idempotent_and_other_pending_action_is_refused(self):
        self.store.schedule('mouth','a'*32)
        command=self.run.call_args.args[0]
        self.assertIn('--on-active=3s',command)
        self.assertNotIn('restart',command)
        self.assertTrue(self.store.schedule('mouth','a'*32)['duplicate'])
        self.assertEqual(self.run.call_count,1)
        with self.assertRaises(ControlError):self.store.schedule('vision','b'*32,True)
        self.store.execute('a'*32)
        self.assertEqual(self.run.call_args.args[0],['/usr/bin/systemctl','restart','volpe-embedded-mouth.service'])
        self.store.execute('a'*32);self.assertEqual(self.run.call_count,2)
        self.assertEqual(self.store.status()[0]['status'],'completed')

    def test_pi_completion_requires_a_different_boot(self):
        self.store.schedule('pi','a'*32,True);self.store.execute('a'*32)
        self.assertEqual(self.run.call_args.args[0],['/usr/bin/systemctl','reboot'])
        self.assertEqual(self.store.status()[0]['status'],'reboot_requested')
        self.boot[0]='boot-b'
        self.assertEqual(self.store.status()[0]['status'],'completed')

    def test_expired_or_failed_actions_are_not_replayed(self):
        self.store.schedule('mouth','a'*32);self.now[0]+=121
        self.store.execute('a'*32);self.assertEqual(self.run.call_count,1)
        self.assertEqual(self.store.status()[0]['status'],'failed')
        self.run.side_effect=subprocess.TimeoutExpired('fake',3)
        with self.assertRaises(ControlError):self.store.schedule('mobile','b'*32)
        self.assertEqual(self.store.status()[0]['error'],'control_schedule_failed')

    def test_store_survives_restart_and_keeps_history_bounded(self):
        for i in range(55):
            self.now[0]+=61;job=format(i,'032x');self.store.schedule('mouth',job);self.store.execute(job)
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM actions').fetchone()[0],50)
        other=ControlStore(self.folder.name,self.run,lambda:self.now[0],lambda:self.boot[0])
        try:self.assertEqual(other.status()[0]['status'],'completed')
        finally:other.close()

    def test_only_fixed_units_can_be_executed(self):
        for i,target in enumerate(TARGETS):
            self.now[0]+=61;job=format(i,'032x');self.store.schedule(target,job,True);self.store.execute(job)
            command=self.run.call_args.args[0]
            expected=['/usr/bin/systemctl','poweroff','--no-block'] if target=='shutdown' else (['/usr/bin/systemctl','reboot'] if target=='pi' else ['/usr/bin/systemctl','restart',TARGETS[target]])
            self.assertEqual(command,expected)
            if target=='pi':self.boot[0]+='-new';self.store.status()

    def test_shutdown_cancels_before_any_host_action_when_preparation_fails(self):
        self.prepare.side_effect=RuntimeError('unconfirmed STOP')
        self.store.schedule('shutdown','a'*32);self.store.execute('a'*32)
        self.assertEqual(self.run.call_count,1)  # Only the inert timer scheduling fake.
        self.assertEqual(self.store.status()[0]['error'],'control_prepare_failed')

    def test_shutdown_order_and_disconnect_is_never_reported_as_success(self):
        self.store.schedule('shutdown','a'*32);self.store.execute('a'*32)
        commands=[c.args[0] for c in self.run.call_args_list]
        self.prepare.assert_called_once_with('a'*32)
        self.assertEqual(commands[-3:],[['/usr/bin/systemctl','stop','volpe-embedded-vision.service','volpe-embedded-core.service'],['/usr/bin/systemctl','stop','volpe-embedded-mouth.service'],['/usr/bin/systemctl','poweroff','--no-block']])
        self.assertEqual(self.store.status()[0]['status'],'poweroff_requested')
        self.boot[0]='boot-b'
        self.assertEqual(self.store.status()[0]['status'],'power_cycle_observed')

class ClientTests(unittest.TestCase):
    def test_unpaired_loopback_api_cannot_restart_the_host(self):
        import threading,json
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError
        from volpe.api import CoreServer
        server=CoreServer(('127.0.0.1',0),None)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01});thread.start()
        try:
            base='http://127.0.0.1:'+str(server.server_port)
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(base+'/system/control',data=b'{}',headers={'Content-Type':'application/json'}),timeout=3)
            self.assertEqual(caught.exception.code,404);caught.exception.close()
            with urlopen(base+'/system/state',timeout=3) as response:self.assertEqual(json.load(response)['reason'],'control_https_required')
        finally:server.shutdown();thread.join(3);server.server_close()

    def test_optional_installation_and_power_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            control=SystemControl(Path(folder)/'absent.sock')
            self.assertFalse(control.status()['available'])
            with patch.object(control,'_call') as call:
                with self.assertRaises(SystemControlError):control.schedule({'target':'pi','request_id':'a'*32,'confirmed':True,'power_off_confirmed':False})
                with self.assertRaises(SystemControlError):control.schedule({'target':'mouth','request_id':'bad','confirmed':True,'power_off_confirmed':False})
                call.assert_not_called()

    def test_client_sends_only_validated_bounded_payload(self):
        control=SystemControl()
        with patch.object(control,'_call',return_value={'ok':True}) as call:
            control.schedule({'target':'brain','request_id':'a'*32,'confirmed':True,'power_off_confirmed':True})
            self.assertEqual(call.call_args.args[0]['op'],'schedule')
            self.assertEqual(set(call.call_args.args[0]),{'op','target','request_id','confirmed','power_off_confirmed'})
