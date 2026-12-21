import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from account.client import PortalClient,AccessError,normalize_portal

class ClientTests(unittest.TestCase):
    def test_https_and_loopback(self):
        self.assertEqual(normalize_portal(" https://test.example/ "), "https://test.example")
        self.assertEqual(normalize_portal("http://127.0.0.1:5000"),"http://127.0.0.1:5000")
        for invalid in ("http://test.example","https://user:pass@test.example","https://test.example/path","https://[","https://test.example:bad"):
            with self.assertRaises(AccessError):
                normalize_portal(invalid)

    def test_token_memory_and_logout(self):
        c=PortalClient("https://test.example")
        with patch.object(c,"_post",side_effect=[{"token":"test","name":"Cliente","role":"user","expires":100},{"ok":True},{"ok":True}]):
            self.assertIs(c.login("test","test"),c)
            self.assertTrue(c.check())
            c.logout()
            self.assertIsNone(c.token)
            with self.assertRaises(AccessError):
                c.check()
