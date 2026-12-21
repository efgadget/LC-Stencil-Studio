import json
import unittest
from unittest.mock import patch, MagicMock

from portal.app import send_brevo


class BrevoMailTests(unittest.TestCase):
    def test_https_request_uses_verified_sender_and_content(self):
        with patch("portal.app.build_opener") as opener:
            ctx = opener.return_value.open.return_value
            ctx.__enter__.return_value.status = 201
            send_brevo("fixture-only-key", "sender@example.test", "client@example.test", "Conferma", "Link di prova")
            args, kwargs = opener.return_value.open.call_args
            req = args[0]
            self.assertEqual(req.full_url, "https://api.brevo.com/v3/smtp/email")
            self.assertEqual(req.get_method(), "POST")
            self.assertEqual(req.get_header("Api-key"), "fixture-only-key")
            self.assertEqual(json.loads(req.data)["to"], [{"email": "client@example.test"}])
            self.assertEqual(json.loads(req.data)["sender"]["email"], "sender@example.test")
            self.assertEqual(kwargs["timeout"], 12)

    def test_non_success_status_fails_closed(self):
        with patch("portal.app.build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.status = 202
            with self.assertRaises(OSError):
                send_brevo("fixture-key", "sender@example.test", "client@example.test", "Conferma", "Test")
