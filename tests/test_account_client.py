import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from account.client import PortalClient,AccessError,normalize_portal
from account.config import PORTAL_URL,portal_settings
import os

class ClientTests(unittest.TestCase):
    def test_default_and_frozen_portal(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(portal_settings(),(PORTAL_URL,False))
            self.assertEqual(portal_settings("http://localhost:5000"),("http://localhost:5000",False))
        with patch.dict(os.environ,{"STENCIL_PORTAL_URL":"http://localhost:5000"}):
            self.assertEqual(portal_settings(),("http://localhost:5000",True))
            with patch.object(sys,"frozen",True,create=True):
                self.assertEqual(portal_settings("https://other.example"),(PORTAL_URL,True))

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
