"""Reversible deployment filesystem logic; systemctl is always mocked."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from tools import pi_audit_deploy as deploy

class DeploymentRollbackTests(unittest.TestCase):
    def test_restore_keeps_old_override_and_removes_only_its_new_override(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);backup=root/'backup';backup.mkdir()
            helper=root/'control.py';helper.write_bytes(b'new helper')
            (backup/'control.py').write_bytes(b'previous helper')
            (backup/'plan.json').write_text(json.dumps({'release':'fixture'}))
            units=root/'units';units.mkdir()
            for unit in deploy.UNITS:(units/unit).write_bytes(b'new override')
            (backup/(deploy.UNITS[0]+'.dropin')).write_bytes(b'previous override')
            execute=Mock()
            with patch.object(deploy,'HELPER',helper),patch.object(deploy,'drop',side_effect=lambda unit:units/unit),patch.object(deploy,'run',execute):
                self.assertEqual(deploy.restore(backup),{'release':'fixture'})
            self.assertEqual(helper.read_bytes(),b'previous helper')
            self.assertEqual((units/deploy.UNITS[0]).read_bytes(),b'previous override')
            self.assertFalse((units/deploy.UNITS[1]).exists())
            self.assertEqual(execute.call_args_list[0].args,('/usr/bin/systemctl','stop',*deploy.UNITS))
            self.assertEqual(execute.call_args_list[-1].args,('/usr/bin/systemctl','start',*deploy.UNITS))
    def test_existing_temporary_file_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.py';target.write_bytes(b'previous')
            target.with_name('control.py.audit-tmp').write_bytes(b'unrelated')
            with self.assertRaises(RuntimeError):deploy.atomic(target,b'new',0o755)
            self.assertEqual(target.read_bytes(),b'previous')
            self.assertEqual(target.with_name('control.py.audit-tmp').read_bytes(),b'unrelated')
