"""Verify real private CA -> leaf chain, including OpenSSL 1.1 distro defaults."""
import json
import shutil
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from tools.pi_mobile_setup import setup


@unittest.skipUnless(shutil.which('openssl'), 'OpenSSL required for certificate integration')
class MobileTlsTests(unittest.TestCase):
    def test_initial_chain_and_new_ip_keep_authority_and_previous_leaf(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)/'mobile'
            first = setup(directory,['192.168.1.101'])
            ca_before = (directory/'tls/ca.crt').read_bytes()
            with self.assertRaises(FileExistsError):setup(directory,['192.168.1.101'])
            second = setup(directory,['192.168.43.12'],add=True)
            self.assertEqual(first['ca_sha256'],second['ca_sha256'])
            self.assertEqual(ca_before,(directory/'tls/ca.crt').read_bytes())
            self.assertTrue(list((directory/'tls').glob('*-previous.key')))
            data = json.loads((directory/'gateway.json').read_text())
            self.assertIn('192.168.43.12:9443',data['allowed_hosts'])
            for ip in ('192.168.1.101','192.168.43.12'):
                subprocess.run(['openssl','verify','-purpose','sslserver','-verify_ip',ip,
                    '-CAfile',str(directory/'tls/ca.crt'),str(directory/'tls/server.crt')],
                    check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=5)
            ssl.create_default_context(cafile=str(directory/'tls/ca.crt'))
