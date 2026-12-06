import tempfile
import unittest
from volpe.mobile_auth import MobileAuth


class MobileAuthTests(unittest.TestCase):
    def test_one_time_pairing_persistence_csrf_and_revocation(self):
        with tempfile.TemporaryDirectory() as folder:
            auth = MobileAuth(folder)
            code = auth.pairing_code()['code']
            token = auth.pair(code)
            self.assertTrue(auth.authenticated(token))
            self.assertIsNone(auth.pair(code))
            csrf = auth.csrf(token)
            self.assertNotEqual(csrf, token)
            auth.close()
            auth = MobileAuth(folder)
            try:
                self.assertTrue(auth.authenticated(token))
                self.assertEqual(csrf, auth.csrf(token))
                auth.revoke(token)
                self.assertFalse(auth.authenticated(token))
            finally:auth.close()

    def test_attempt_limit_code_expiry_and_device_expiry(self):
        now = [100.]
        with tempfile.TemporaryDirectory() as folder:
            auth = MobileAuth(folder, clock=lambda:now[0])
            try:
                code = auth.pairing_code()['code']
                for _ in range(5):self.assertIsNone(auth.pair('invalid'))
                self.assertIsNone(auth.pair(code))
                now[0] += 61
                token = auth.pair(code)
                self.assertTrue(auth.authenticated(token))
                code = auth.pairing_code()['code']
                now[0] += 601
                self.assertIsNone(auth.pair(code))
                now[0] += 31*86400
                self.assertFalse(auth.authenticated(token))
            finally:auth.close()

    def test_code_is_not_stored_in_plaintext(self):
        with tempfile.TemporaryDirectory() as folder:
            auth = MobileAuth(folder)
            try:
                code = auth.pairing_code()['code']
                self.assertNotEqual(code, auth.db.execute('SELECT code FROM control').fetchone()[0])
            finally:auth.close()

    def test_recovery_can_pair_after_ip_change_but_can_be_rotated(self):
        with tempfile.TemporaryDirectory() as folder:
            auth = MobileAuth(folder)
            try:
                first = auth.recovery_code()['code']
                self.assertEqual(len(first),24)
                self.assertTrue(auth.authenticated(auth.pair(first)))
                self.assertTrue(auth.authenticated(auth.pair(first)))
                second = auth.recovery_code()['code']
                self.assertIsNone(auth.pair(first))
                self.assertTrue(auth.authenticated(auth.pair(second)))
            finally:auth.close()
