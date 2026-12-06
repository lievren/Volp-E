"""Credential handling with dummy keys, never network requests."""
import os
import tempfile
import unittest
from pathlib import Path
from tools.pi_openai_key import validate_key, store_key


class KeySetupTests(unittest.TestCase):
    def test_terminal_paste_wrappers_and_outer_whitespace_are_removed(self):
        dummy='sk-dummy-only-'+'x'*32
        self.assertEqual(validate_key('  '+dummy+'\r\n'),dummy)
        self.assertEqual(validate_key('\x1b[200~'+dummy+'\x1b[201~'),dummy)
        with self.assertRaises(ValueError):validate_key('\x1b[200~'+dummy)
        with self.assertRaises(ValueError):validate_key(dummy+'\x1b[201~')

    def test_no_shell_syntax_or_newlines_and_no_value_in_error(self):
        for value in ('', 'secret\nOPENAI_API_KEY=other', 'x'*513, '$(private)', None):
            with self.assertRaises(ValueError) as caught:
                validate_key(value)
            if isinstance(value,str) and value:
                self.assertNotIn(value,str(caught.exception))

    @unittest.skipUnless(os.name=='posix','POSIX private permissions')
    def test_private_atomic_file_and_explicit_rotation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'openai.env'
            dummy='sk-dummy-only-'+'x'*32
            store_key(path,'\x1b[200~'+dummy+'\x1b[201~')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(path.read_text(),'OPENAI_API_KEY='+dummy+'\n')
            with self.assertRaises(FileExistsError):store_key(path,dummy)
            store_key(path,'sk-dummy-only-'+'y'*32,replace=True)
            link=Path(folder)/'link.env';link.symlink_to(path)
            with self.assertRaises(ValueError):store_key(link,dummy,replace=True)


if __name__=='__main__':unittest.main()
