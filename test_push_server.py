import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from py_vapid import Vapid

import push_server


class PushServerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "push.sqlite3"
        push_server.initialize_database(self.database)
        self.subscription = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/test-endpoint",
            "keys": {
                "p256dh": "A" * 40,
                "auth": "B" * 16,
            },
        }
        self.test_token = "a" * 64

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_subscription_rejects_non_https_or_untrusted_endpoints(self):
        self.assertFalse(push_server.is_allowed_push_endpoint("http://fcm.googleapis.com/send/token"))
        self.assertFalse(push_server.is_allowed_push_endpoint("https://attacker.example/send/token"))
        self.assertTrue(push_server.is_allowed_push_endpoint("https://fcm.googleapis.com/send/token"))
        self.assertTrue(push_server.is_allowed_push_endpoint("https://web.push.apple.com/token"))

    def test_signal_validation_rejects_external_notification_urls(self):
        with self.assertRaises(push_server.ApiError):
            push_server.normalize_signal({
                "type": "mentions",
                "title": "Company news",
                "body": "A sample signal.",
                "url": "https://attacker.example",
            })
        with self.assertRaises(push_server.ApiError):
            push_server.normalize_signal({
                "type": "mentions",
                "title": "Company news",
                "body": "A sample signal.",
                "url": "/\\attacker.example",
            })

    def test_cross_origin_requests_require_an_explicit_allowed_origin(self):
        allowed = ("https://signal-desk.netlify.app",)
        self.assertTrue(push_server.is_allowed_request_origin(
            "https://signal-desk.netlify.app",
            "push-service.onrender.com",
            allowed,
        ))
        self.assertFalse(push_server.is_allowed_request_origin(
            "https://another-site.example",
            "push-service.onrender.com",
            allowed,
        ))
        self.assertFalse(push_server.is_allowed_request_origin(
            "http://signal-desk.netlify.app",
            "push-service.onrender.com",
            allowed,
        ))
        self.assertTrue(push_server.is_allowed_request_origin(
            "https://push-service.onrender.com",
            "push-service.onrender.com",
            (),
            forwarded_proto="https",
        ))

    def test_pushes_only_signal_types_selected_by_device(self):
        push_server.store_subscription(
            self.subscription,
            ["mentions"],
            self.test_token,
            path=self.database,
        )
        sent = []
        sent_vapid_keys = []

        def fake_sender(**kwargs):
            sent.append(json.loads(kwargs["data"]))
            sent_vapid_keys.append(kwargs["vapid_private_key"])

        result = push_server.deliver_to_subscriptions(
            {"type": "trades", "title": "Trade", "body": "Details", "url": "/"},
            path=self.database,
            sender=fake_sender,
        )
        self.assertEqual(result, {"delivered": 0, "failed": 0})
        self.assertEqual(sent, [])

        vapid = Vapid()
        vapid.generate_keys()
        with patch.object(push_server, "VAPID_PRIVATE_KEY", vapid.private_pem().decode("ascii")):
            result = push_server.deliver_to_subscriptions(
                {"type": "mentions", "title": "Mention", "body": "Details", "url": "/"},
                path=self.database,
                sender=fake_sender,
            )
        self.assertEqual(result, {"delivered": 1, "failed": 0})
        self.assertEqual(sent[0]["type"], "mentions")
        self.assertIsInstance(sent_vapid_keys[0], Vapid)

    def test_test_push_requires_registered_device_token(self):
        with self.assertRaises(push_server.ApiError) as raised:
            push_server.send_test_push(self.test_token, path=self.database, sender=lambda **_kwargs: None)
        self.assertEqual(raised.exception.status, 404)

    def test_device_can_subscribe_without_signal_types_for_test_pushes_only(self):
        push_server.store_subscription(
            self.subscription,
            [],
            self.test_token,
            path=self.database,
        )
        result = push_server.deliver_to_subscriptions(
            {"type": "mentions", "title": "Mention", "body": "Details", "url": "/"},
            path=self.database,
            sender=lambda **_kwargs: self.fail("No signal push should be sent."),
        )
        self.assertEqual(result, {"delivered": 0, "failed": 0})

    def test_federal_register_api_items_are_stored_and_deduplicated(self):
        response = Mock()
        response.json.return_value = {
            "results": [{
                "document_number": "2026-12345",
                "title": "A presidential action",
                "abstract": "An official summary.",
                "publication_date": "2026-12-20",
                "html_url": "https://www.federalregister.gov/documents/2026/12/20/2026-12345/example",
            }],
        }
        response.raise_for_status = lambda: None

        with patch.object(push_server.requests, "get", return_value=response):
            first = push_server.fetch_federal_register_signals(
                path=self.database,
                sender=lambda **_kwargs: None,
                notify=False,
            )
            second = push_server.fetch_federal_register_signals(
                path=self.database,
                sender=lambda **_kwargs: None,
                notify=False,
            )

        self.assertEqual(first["accepted"], 1)
        self.assertEqual(second["accepted"], 0)
        signals = push_server.get_live_signals(path=self.database)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0]["sourceType"], "official_action")
        self.assertEqual(signals[0]["sourceUrl"], response.json.return_value["results"][0]["html_url"])
        self.assertEqual(signals[0]["publishedDate"], "2026-12-20")

    def test_white_house_news_page_parser_extracts_title_link_and_date(self):
        response = Mock()
        response.text = """
          <h2 class="has-reduced-mobile-size wp-block-post-title">
            <a href="https://www.whitehouse.gov/releases/2026/12/example/">President&#8217;s update</a>
          </h2>
          <div class="wp-block-post-date"><time datetime="2026-12-20T10:00:00-05:00">December 20</time></div>
        """
        response.raise_for_status = lambda: None

        with patch.object(push_server.requests, "get", return_value=response):
            result = push_server.fetch_white_house_signals(
                path=self.database,
                sender=lambda **_kwargs: None,
                notify=False,
            )

        self.assertEqual(result["accepted"], 1)
        signal = push_server.get_live_signals(path=self.database)[0]
        self.assertEqual(signal["title"], "President’s update")
        self.assertEqual(signal["sourceType"], "white_house")
        self.assertEqual(signal["publishedAt"], push_server.parse_published_at("2026-12-20T10:00:00-05:00"))

    def test_optional_news_api_items_are_labeled_as_news(self):
        response = Mock()
        response.json.return_value = {
            "status": "ok",
            "articles": [{
                "title": "A news report about Trump",
                "description": "A report summary.",
                "url": "https://news.example.com/report",
                "publishedAt": "2026-12-20T10:00:00Z",
                "source": {"name": "Example News"},
            }],
        }
        response.raise_for_status = lambda: None

        with (
            patch.object(push_server, "NEWS_API_KEY", "test-key"),
            patch.object(push_server.requests, "get", return_value=response),
        ):
            result = push_server.fetch_news_api_signals(
                path=self.database,
                sender=lambda **_kwargs: None,
                notify=False,
            )

        self.assertEqual(result["accepted"], 1)
        signal = push_server.get_live_signals(path=self.database)[0]
        self.assertEqual(signal["type"], "mentions")
        self.assertEqual(signal["category"], "US & TRUMP NEWS")
        self.assertEqual(signal["source"], "Example News")

    def test_vapid_configuration_exposes_only_derived_public_key(self):
        vapid = Vapid()
        vapid.generate_keys()
        with (
            patch.object(push_server, "VAPID_PRIVATE_KEY", vapid.private_pem().decode("ascii")),
            patch.object(push_server, "VAPID_SUBJECT", "mailto:push@example.com"),
        ):
            config = push_server.get_vapid_configuration()
        self.assertIn("publicKey", config)
        self.assertNotIn("private", json.dumps(config).lower())
        self.assertEqual(config["subject"], "mailto:push@example.com")

    def test_vapid_configuration_requires_a_private_key_value(self):
        with (
            patch.object(push_server, "VAPID_PRIVATE_KEY", ""),
            patch.object(push_server, "VAPID_SUBJECT", "mailto:push@example.com"),
        ):
            with self.assertRaises(push_server.ApiError) as raised:
                push_server.get_vapid_configuration()
        self.assertEqual(raised.exception.status, 503)

    def test_vapid_configuration_requires_a_valid_private_key_value(self):
        with (
            patch.object(push_server, "VAPID_PRIVATE_KEY", "not a PEM key"),
            patch.object(push_server, "VAPID_SUBJECT", "mailto:push@example.com"),
        ):
            with self.assertRaises(push_server.ApiError) as raised:
                push_server.get_vapid_configuration()
        self.assertEqual(raised.exception.status, 503)


if __name__ == "__main__":
    unittest.main()
