"""Filesystem quarantine safety on temporary trees; no Pi, sudo or deletion."""
import contextlib,io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools.pi_cleanup import plan,execute,main


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.base=self.root/'embedded';self.back=self.root/'backup'
        (self.base/'releases').mkdir(parents=True)
        self.live='a'*20;self.old='b'*20
        for name in (self.live,self.old):(self.base/'releases'/name).mkdir()
        self.unit=self.root/'core.service';self.unit.write_text('WorkingDirectory='+str(self.base/'releases'/self.live))
        self.proc=self.root/'no-proc'

    def test_only_unused_release_moves_and_restore_is_lossless(self):
        data=plan(self.base,self.back,[self.unit],process_root=self.proc)
        self.assertEqual(len(data['moves']),1)
        execute(data,process_root=self.proc)
        self.assertTrue((self.base/'releases'/self.live).exists());self.assertFalse((self.base/'releases'/self.old).exists())
        execute(data,restore=True,process_root=self.proc)
        self.assertTrue((self.base/'releases'/self.old).exists());self.assertEqual(data['applied'],[])

    def test_changed_live_config_prevents_all_moves(self):
        data=plan(self.base,self.back,[self.unit],process_root=self.proc)
        self.unit.write_text('WorkingDirectory='+str(self.base/'releases'/self.old))
        with self.assertRaises(ValueError):execute(data,process_root=self.proc)
        self.assertTrue((self.base/'releases'/self.old).exists())

    def test_path_escape_rejected_before_any_move(self):
        data=plan(self.base,self.back,[self.unit],process_root=self.proc)
        data['moves'][0]['destination']=str(self.root/'outside')
        with self.assertRaises(ValueError):execute(data,process_root=self.proc)

    def test_kept_release_and_missing_references_fail_closed(self):
        self.assertFalse(plan(self.base,self.back,[self.unit],keep=[self.old],process_root=self.proc)['moves'])
        self.unit.write_text('No releases here')
        with self.assertRaises(ValueError):plan(self.base,self.back,[self.unit],process_root=self.proc)

    def test_restore_does_not_overwrite(self):
        data=plan(self.base,self.back,[self.unit],process_root=self.proc);execute(data,process_root=self.proc)
        (self.base/'releases'/self.old).mkdir()
        with self.assertRaises(FileExistsError):execute(data,restore=True,process_root=self.proc)

    def test_live_json_dependency_also_protects_an_older_release(self):
        config=self.root/'core.json';config.write_text(json.dumps({'phrases_path':str(self.base/'releases'/self.old/'phrases.json')}))
        with self.unit.open('a') as f:f.write('\nExecStart=python -m volpe --config '+str(config))
        data=plan(self.base,self.back,[self.unit],process_root=self.proc)
        self.assertFalse(data['moves']);self.assertIn(self.old,data['protected'])

    @unittest.skipUnless(os.name=='posix','Linux CLI root guard')
    def test_cli_refuses_root_before_planning_or_filesystem_mutation(self):
        error=io.StringIO()
        with patch('sys.argv',['pi_cleanup','--plan','/unused-plan','--backup','/unused-backup']), \
             patch('tools.pi_cleanup.os.geteuid',return_value=0,create=True), \
             patch('tools.pi_cleanup.plan') as create,contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit) as caught:main()
        self.assertEqual(caught.exception.code,2);create.assert_not_called()
        self.assertIn('without sudo',error.getvalue())
