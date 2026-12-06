import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from volpe.mobile_network import wifi_addresses, refresh_if_needed


class MobileNetworkTests(unittest.TestCase):
    def test_reads_wifi_without_network_mutations_and_skips_known_ip(self):
        frame = [{'addr_info':[{'local':'192.168.43.12'},{'local':'8.8.8.8'},{'local':'127.0.0.1'}]}]
        with patch('volpe.mobile_network.subprocess.check_output',return_value=json.dumps(frame).encode()) as run:
            self.assertEqual(wifi_addresses(),['192.168.43.12'])
            self.assertEqual(run.call_args.args[0],['ip','-j','-4','address','show','dev','wlan0'])
        server = Mock(allowed_hosts={'192.168.43.12:9443'})
        self.assertFalse(refresh_if_needed(server,Path('not-read'),['192.168.43.12']))

    def test_new_ip_refreshes_certificate_and_allowed_hosts_only(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder)/'gateway.json'
            config.write_text(json.dumps({'certificate':'cert','key':'key','allowed_hosts':['192.168.44.2:9443']}))
            server = Mock(allowed_hosts={'192.168.1.101:9443'})
            with patch('tools.pi_mobile_setup.setup') as setup, patch('volpe.mobile_network.ssl.SSLContext') as tls:
                self.assertTrue(refresh_if_needed(server,config,['192.168.44.2']))
                setup.assert_called_once_with(config.parent,['192.168.44.2'],add=True)
                self.assertEqual(server.allowed_hosts,{'192.168.44.2:9443'})
                self.assertEqual(server.tls,tls.return_value)
