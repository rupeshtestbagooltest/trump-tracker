import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import time
import threading
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid, VapidException
from pywebpush import WebPushException, webpush
from requests.exceptions import RequestException


ROOT = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.environ.get("PUSH_DATABASE", ROOT / "signal-desk-push.sqlite3"))
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "").replace("\\n", "\n").strip()
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "").strip()
SIGNAL_INGEST_TOKEN = os.environ.get("SIGNAL_INGEST_TOKEN", "").strip()
PUSH_ALLOWED_ORIGINS = tuple(
    origin.strip().rstrip("/")
    for origin in os.environ.get("PUSH_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
)
PORT = int(os.environ.get("PORT", "8000"))
MAX_REQUEST_SIZE = 16_384
LIVE_POLL_SECONDS = max(60, int(os.environ.get("LIVE_POLL_SECONDS", "300")))
NEWS_API_POLL_SECONDS = max(300, int(os.environ.get("NEWS_API_POLL_SECONDS", "900")))
NEWS_API_KEY = os.environ.get("NEWS_API_KEY", "").strip()
FEDERAL_REGISTER_API_URL = "https://www.federalregister.gov/api/v1/documents.json"
WHITE_HOUSE_NEWS_URL = "https://www.whitehouse.gov/news/"
NEWS_API_URL = "https://newsapi.org/v2/everything"
LIVE_SOURCE_STATUS = {
    "federal_register": {
        "name": "Federal Register",
        "enabled": True,
        "lastChecked": None,
        "lastSuccess": None,
        "error": None,
    },
    "white_house": {
        "name": "White House",
        "enabled": True,
        "lastChecked": None,
        "lastSuccess": None,
        "error": None,
    },
    "news_api": {
        "name": "Independent news",
        "enabled": bool(NEWS_API_KEY),
        "lastChecked": None,
        "lastSuccess": None,
        "error": None if NEWS_API_KEY else "Configure NEWS_API_KEY to enable.",
    },
}
LIVE_SOURCE_STATUS_LOCK = threading.Lock()
ALLOWED_SIGNAL_TYPES = {"trades", "mentions", "people", "analysis"}
ALLOWED_PUSH_HOSTS = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "push.apple.com",
    "notify.windows.com",
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def load_vapid_private_key():
    if not VAPID_PRIVATE_KEY:
        raise ApiError(
            "Push is not configured. Set VAPID_PRIVATE_KEY to the PEM-encoded private key.",
            status=503,
        )
    try:
        return Vapid.from_pem(VAPID_PRIVATE_KEY.encode("utf-8"))
    except (binascii.Error, TypeError, ValueError, VapidException) as error:
        raise ApiError("The VAPID private key is invalid.", status=503) from error


def get_vapid_configuration():
    if not VAPID_SUBJECT.startswith(("mailto:", "https://")):
        raise ApiError(
            "Push is not configured. Set VAPID_SUBJECT to a mailto: contact or HTTPS URL.",
            status=503,
        )
    vapid = load_vapid_private_key()
    public_key = vapid.public_key.public_bytes(
        encoding=Encoding.X962,
        format=PublicFormat.UncompressedPoint,
    )
    return {
        "publicKey": base64.urlsafe_b64encode(public_key).decode("ascii").rstrip("="),
        "subject": VAPID_SUBJECT,
    }


def initialize_database(path=DATABASE_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id INTEGER PRIMARY KEY,
                endpoint TEXT NOT NULL UNIQUE,
                subscription_json TEXT NOT NULL,
                signal_types TEXT NOT NULL,
                test_token_hash TEXT NOT NULL UNIQUE,
                last_test_at INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS live_signals (
                id TEXT PRIMARY KEY,
                signal_json TEXT NOT NULL,
                published_at INTEGER NOT NULL,
                received_at INTEGER NOT NULL
            )
            """
        )


def is_allowed_push_endpoint(endpoint):
    try:
        parsed = urlparse(endpoint)
        hostname = (parsed.hostname or "").lower()
        return (
            parsed.scheme == "https"
            and bool(hostname)
            and parsed.username is None
            and parsed.password is None
            and (hostname in ALLOWED_PUSH_HOSTS or any(hostname.endswith(f".{domain}") for domain in ALLOWED_PUSH_HOSTS))
        )
    except ValueError:
        return False


def validate_subscription(subscription):
    if not isinstance(subscription, dict):
        raise ApiError("Invalid push subscription.")
    endpoint = subscription.get("endpoint")
    keys = subscription.get("keys")
    if not isinstance(endpoint, str) or len(endpoint) > 4096 or not is_allowed_push_endpoint(endpoint):
        raise ApiError("The browser returned an unsupported push service endpoint.")
    if not isinstance(keys, dict):
        raise ApiError("The browser returned an invalid push subscription.")
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    if not isinstance(p256dh, str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}", p256dh):
        raise ApiError("The browser returned an invalid subscription encryption key.")
    if not isinstance(auth, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", auth):
        raise ApiError("The browser returned an invalid subscription authentication key.")
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


def normalize_signal(payload):
    if not isinstance(payload, dict):
        raise ApiError("The signal must be a JSON object.")
    signal_type = payload.get("type")
    title = payload.get("title")
    body = payload.get("body")
    if not isinstance(signal_type, str) or signal_type not in ALLOWED_SIGNAL_TYPES:
        raise ApiError("Signal type must be trades, mentions, people, or analysis.")
    if not isinstance(title, str) or not title.strip() or len(title) > 120:
        raise ApiError("Signal title must contain 1 to 120 characters.")
    if not isinstance(body, str) or not body.strip() or len(body) > 240:
        raise ApiError("Signal body must contain 1 to 240 characters.")
    url = payload.get("url", "/")
    if not isinstance(url, str) or not url.startswith("/") or url.startswith("//") or "\\" in url or len(url) > 512:
        raise ApiError("Signal URL must be a relative path on this app.")
    return {
        "type": signal_type,
        "title": title.strip(),
        "body": body.strip(),
        "url": url,
    }


def store_live_signal(signal, signal_id, published_at=None, path=DATABASE_PATH):
    published = int(published_at or time.time())
    with sqlite3.connect(path) as connection:
        existing = connection.execute(
            "SELECT 1 FROM live_signals WHERE id = ?", (signal_id,)
        ).fetchone()
        if existing:
            return False
        connection.execute(
            """
            INSERT INTO live_signals (id, signal_json, published_at, received_at)
            VALUES (?, ?, ?, ?)
            """,
            (signal_id, json.dumps(signal), published, int(time.time())),
        )
    return True


def get_live_signals(limit=50, path=DATABASE_PATH):
    limit = max(1, min(int(limit), 100))
    with sqlite3.connect(path) as connection:
        rows = connection.execute(
            """
            SELECT signal_json, published_at
            FROM live_signals
            ORDER BY published_at DESC, received_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {**json.loads(signal_json), "publishedAt": published_at}
        for signal_json, published_at in rows
    ]


def parse_published_at(value, fallback=None):
    if not isinstance(value, str) or not value.strip():
        return int(fallback or time.time())
    try:
        published = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        return int(published.timestamp())
    except ValueError:
        return int(fallback or time.time())


def is_https_source_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        parsed = urlparse(value)
        return parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None and parsed.password is None
    except ValueError:
        return False


def store_source_item(
    source_type,
    source_id,
    title,
    body,
    source_url,
    source_name,
    category,
    signal_type,
    published_at,
    path=DATABASE_PATH,
    sender=webpush,
    notify=True,
    published_date=None,
):
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    body = re.sub(r"\s+", " ", str(body or "")).strip()
    if not title or not is_https_source_url(source_url):
        return False, 0
    signal = normalize_signal({
        "type": signal_type,
        "title": title[:120],
        "body": (body or title)[:240],
        "url": "/",
    })
    signal.update({
        "sourceUrl": source_url,
        "source": source_name,
        "sourceType": source_type,
        "category": category,
        "publishedDate": published_date,
    })
    stable_id = hashlib.sha256(f"{source_type}:{source_id}".encode("utf-8")).hexdigest()
    if not store_live_signal(signal, stable_id, published_at, path=path):
        return False, 0

    delivered = 0
    if notify and published_at >= int(time.time()) - max(LIVE_POLL_SECONDS * 2, 900):
        delivered = deliver_to_subscriptions(signal, path=path, sender=sender)["delivered"]
    return True, delivered


def fetch_federal_register_signals(path=DATABASE_PATH, sender=webpush, notify=True):
    response = requests.get(
        FEDERAL_REGISTER_API_URL,
        params={
            "conditions[president]": "donald-trump",
            "per_page": 20,
            "order": "newest",
        },
        timeout=20,
        headers={"User-Agent": "Signal-Desk/1.0", "Accept": "application/json"},
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        raise ValueError("Federal Register API returned an unexpected response.")

    accepted = 0
    delivered = 0
    for item in results:
        if not isinstance(item, dict):
            continue
        document_number = item.get("document_number")
        source_url = item.get("html_url")
        title = item.get("title")
        if not isinstance(document_number, str) or not isinstance(title, str):
            continue
        if not isinstance(source_url, str) or urlparse(source_url).hostname != "www.federalregister.gov":
            continue
        publication_date = item.get("publication_date")
        body = item.get("abstract") or f"Presidential document published {publication_date}."
        added, pushes = store_source_item(
            "official_action",
            document_number,
            title,
            body,
            source_url,
            "Federal Register",
            "OFFICIAL ACTION",
            "analysis",
            parse_published_at(publication_date),
            path=path,
            sender=sender,
            notify=notify,
            published_date=publication_date,
        )
        accepted += int(added)
        delivered += pushes
    return {"accepted": accepted, "delivered": delivered}


class WhiteHouseNewsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.current = None
        self.capture_title = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "h2" and "wp-block-post-title" in attributes.get("class", "").split():
            self._save_current()
            self.current = {"title_parts": [], "url": "", "published_at": ""}
            self.capture_title = True
        elif self.current and self.capture_title and tag == "a":
            self.current["url"] = attributes.get("href", "")
        elif self.current and tag == "time":
            self.current["published_at"] = attributes.get("datetime", "")

    def handle_data(self, data):
        if self.current and self.capture_title:
            self.current["title_parts"].append(data)

    def handle_endtag(self, tag):
        if tag == "h2" and self.capture_title:
            self.capture_title = False

    def close(self):
        super().close()
        self._save_current()

    def _save_current(self):
        if self.current:
            title = re.sub(r"\s+", " ", " ".join(self.current["title_parts"])).strip()
            if title and self.current["url"]:
                self.items.append({
                    "title": title,
                    "url": self.current["url"],
                    "published_at": self.current["published_at"],
                })
        self.current = None


def fetch_white_house_signals(path=DATABASE_PATH, sender=webpush, notify=True):
    response = requests.get(
        WHITE_HOUSE_NEWS_URL,
        timeout=20,
        headers={"User-Agent": "Signal-Desk/1.0", "Accept": "text/html"},
    )
    response.raise_for_status()
    parser = WhiteHouseNewsParser()
    parser.feed(response.text)
    parser.close()
    if not parser.items:
        raise ValueError("White House News page structure changed; no article listings were found.")

    accepted = 0
    delivered = 0
    for item in parser.items:
        source_url = item["url"]
        if urlparse(source_url).hostname != "www.whitehouse.gov":
            continue
        published_at = parse_published_at(item["published_at"])
        added, pushes = store_source_item(
            "white_house",
            source_url,
            item["title"],
            f"White House announcement published {item['published_at'][:10] or 'recently'}.",
            source_url,
            "White House",
            "WHITE HOUSE UPDATE",
            "analysis",
            published_at,
            path=path,
            sender=sender,
            notify=notify,
        )
        accepted += int(added)
        delivered += pushes
    return {"accepted": accepted, "delivered": delivered}


def fetch_news_api_signals(path=DATABASE_PATH, sender=webpush, notify=True):
    if not NEWS_API_KEY:
        return {"accepted": 0, "delivered": 0}
    response = requests.get(
        NEWS_API_URL,
        params={
            "q": 'Trump OR "White House" OR "U.S. government"',
            "language": "en",
            "sortBy": "publishedAt",
            "pageSize": 50,
        },
        timeout=20,
        headers={"X-Api-Key": NEWS_API_KEY, "Accept": "application/json"},
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("status") != "ok" or not isinstance(payload.get("articles"), list):
        message = payload.get("message", "News provider returned an unexpected response.") if isinstance(payload, dict) else "News provider returned an unexpected response."
        raise ValueError(message)

    accepted = 0
    delivered = 0
    for article in payload["articles"]:
        if not isinstance(article, dict):
            continue
        source = article.get("source")
        source_name = source.get("name") if isinstance(source, dict) else None
        source_url = article.get("url")
        title = article.get("title")
        if not isinstance(title, str) or title == "[Removed]" or not isinstance(source_url, str):
            continue
        added, pushes = store_source_item(
            "news",
            source_url,
            title,
            article.get("description") or f"News report from {source_name or 'an external publisher'}.",
            source_url,
            source_name or "News provider",
            "US & TRUMP NEWS",
            "mentions",
            parse_published_at(article.get("publishedAt")),
            path=path,
            sender=sender,
            notify=notify,
        )
        accepted += int(added)
        delivered += pushes
    return {"accepted": accepted, "delivered": delivered}


def get_live_source_status():
    with LIVE_SOURCE_STATUS_LOCK:
        return [dict(source) for source in LIVE_SOURCE_STATUS.values()]


def update_live_source_status(source_key, error=None):
    now = int(time.time())
    with LIVE_SOURCE_STATUS_LOCK:
        status = LIVE_SOURCE_STATUS[source_key]
        status["lastChecked"] = now
        status["error"] = str(error)[:240] if error else None
        if not error:
            status["lastSuccess"] = now


def is_allowed_request_origin(origin, host, allowed_origins, forwarded_proto=""):
    if not origin:
        return True
    try:
        parsed = urlparse(origin)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return False
        normalized_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        if normalized_origin in allowed_origins:
            return True
        request_scheme = forwarded_proto.split(",", 1)[0].strip().lower()
        return parsed.netloc.lower() == host.lower() and (
            not request_scheme or parsed.scheme == request_scheme
        )
    except ValueError:
        return False


def store_subscription(subscription, signal_types, test_token, path=DATABASE_PATH):
    validated = validate_subscription(subscription)
    if not isinstance(signal_types, list):
        raise ApiError("Alert types must be a list.")
    if any(not isinstance(item, str) or item not in ALLOWED_SIGNAL_TYPES for item in signal_types):
        raise ApiError("One or more alert types are invalid.")
    types = sorted(set(signal_types))
    if len(types) != len(signal_types):
        raise ApiError("Alert types must not contain duplicates.")
    if not isinstance(test_token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", test_token):
        raise ApiError("Invalid device test token.")

    token_hash = hashlib.sha256(test_token.encode("ascii")).hexdigest()
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            INSERT INTO push_subscriptions
                (endpoint, subscription_json, signal_types, test_token_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                subscription_json = excluded.subscription_json,
                signal_types = excluded.signal_types,
                test_token_hash = excluded.test_token_hash
            """,
            (
                validated["endpoint"],
                json.dumps(validated, separators=(",", ":")),
                json.dumps(types),
                token_hash,
                int(time.time()),
            ),
        )


def remove_subscription(endpoint, path=DATABASE_PATH):
    with sqlite3.connect(path) as connection:
        connection.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))


def deliver_to_subscriptions(signal, path=DATABASE_PATH, sender=webpush):
    with sqlite3.connect(path) as connection:
        rows = connection.execute(
            "SELECT id, endpoint, subscription_json, signal_types FROM push_subscriptions"
        ).fetchall()
    selected_rows = [
        row for row in rows
        if signal["type"] in json.loads(row[3])
    ]
    if not selected_rows:
        return {"delivered": 0, "failed": 0}
    try:
        vapid_private_key = load_vapid_private_key()
    except ApiError as error:
        logging.error("Push delivery is not configured: %s", error)
        return {"delivered": 0, "failed": len(selected_rows)}
    delivered = 0
    failed = 0
    expired_ids = []
    message = json.dumps({
        "title": signal["title"],
        "body": signal["body"],
        "url": signal["url"],
        "type": signal["type"],
    })
    for subscription_id, endpoint, subscription_json, _ in selected_rows:
        try:
            sender(
                subscription_info=json.loads(subscription_json),
                data=message,
                vapid_private_key=vapid_private_key,
                vapid_claims={"sub": VAPID_SUBJECT},
                ttl=60 * 60,
                timeout=10,
            )
            delivered += 1
        except WebPushException as error:
            failed += 1
            status_code = getattr(getattr(error, "response", None), "status_code", None)
            logging.warning("Push delivery failed (HTTP %s) for subscription %s.", status_code, subscription_id)
            if status_code in (404, 410):
                expired_ids.append(subscription_id)
        except (OSError, ValueError, RequestException) as error:
            failed += 1
            logging.warning("Push delivery failed for subscription %s: %s", subscription_id, error)
    if expired_ids:
        with sqlite3.connect(path) as connection:
            connection.executemany("DELETE FROM push_subscriptions WHERE id = ?", ((item,) for item in expired_ids))
    return {"delivered": delivered, "failed": failed}


def send_test_push(test_token, path=DATABASE_PATH, sender=webpush):
    if not isinstance(test_token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", test_token):
        raise ApiError("Invalid device test token.")
    token_hash = hashlib.sha256(test_token.encode("ascii")).hexdigest()
    now = int(time.time())
    with sqlite3.connect(path) as connection:
        row = connection.execute(
            "SELECT id, endpoint, subscription_json, last_test_at FROM push_subscriptions WHERE test_token_hash = ?",
            (token_hash,),
        ).fetchone()
        if row is None:
            raise ApiError("This device is not subscribed. Enable push notifications first.", status=404)
        subscription_id, endpoint, subscription_json, last_test_at = row
        if now - last_test_at < 30:
            raise ApiError("Please wait a few seconds before sending another test notification.", status=429)
        vapid_private_key = load_vapid_private_key()
        connection.execute("UPDATE push_subscriptions SET last_test_at = ? WHERE id = ?", (now, subscription_id))
    try:
        sender(
            subscription_info=json.loads(subscription_json),
            data=json.dumps({
                "title": "Signal Desk notifications are on",
                "body": "This is a test push. Live source monitoring is active.",
                "url": "/",
                "type": "test",
            }),
            vapid_private_key=vapid_private_key,
            vapid_claims={"sub": VAPID_SUBJECT},
            ttl=60,
            timeout=10,
        )
    except WebPushException as error:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
        logging.warning("Test push failed (HTTP %s) for subscription %s.", status_code, subscription_id)
        if status_code in (404, 410):
            remove_subscription(endpoint, path=path)
        raise ApiError("The push service could not deliver the test. Check notification permission and try subscribing again.", status=502) from error
    except (OSError, ValueError, RequestException) as error:
        logging.warning("Test push failed for subscription %s: %s", subscription_id, error)
        raise ApiError("Could not send the test notification. Please try again.", status=502) from error
    return {"sent": True}


class PushAppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _origin_allowed(self):
        return is_allowed_request_origin(
            self.headers.get("Origin", ""),
            self.headers.get("Host", ""),
            PUSH_ALLOWED_ORIGINS,
            self.headers.get("X-Forwarded-Proto", ""),
        )

    def _send_cors_preflight(self):
        origin = self.headers.get("Origin", "")
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.end_headers()

    def do_OPTIONS(self):
        if not self.path.startswith("/api/"):
            self.send_error(404)
            return
        if not self._origin_allowed():
            self._send_json({"error": "This website is not allowed to use the push service."}, status=403)
            return
        self._send_cors_preflight()

    def do_GET(self):
        if self.path.startswith("/api/") and not self._origin_allowed():
            self._send_json({"error": "This website is not allowed to use the push service."}, status=403)
            return
        if self.path == "/api/push/config":
            try:
                self._send_json(get_vapid_configuration())
            except ApiError as error:
                self._send_json({"error": str(error)}, status=error.status)
            return
        if urlparse(self.path).path == "/api/live/signals":
            try:
                query = urlparse(self.path)
                limit = parse_qs(query.query).get("limit", ["50"])[0]
                self._send_json({
                    "signals": get_live_signals(limit, path=DATABASE_PATH),
                    "sources": get_live_source_status(),
                })
            except (sqlite3.Error, ValueError):
                self._send_json({"error": "Could not load live signals."}, status=500)
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/") and not self._origin_allowed():
            self._send_json({"error": "This website is not allowed to use the push service."}, status=403)
            return
        try:
            payload = self._read_json()
            if parsed.path == "/api/push/subscribe":
                get_vapid_configuration()
                store_subscription(
                    payload.get("subscription"),
                    payload.get("types"),
                    payload.get("test_token"),
                )
                self._send_json({"subscribed": True})
            elif parsed.path == "/api/push/unsubscribe":
                endpoint = payload.get("endpoint")
                if not isinstance(endpoint, str) or len(endpoint) > 4096 or not is_allowed_push_endpoint(endpoint):
                    raise ApiError("Invalid push endpoint.")
                remove_subscription(endpoint)
                self._send_json({"unsubscribed": True})
            elif parsed.path == "/api/push/test":
                self._send_json(send_test_push(payload.get("test_token")))
            elif parsed.path == "/api/signals":
                self._require_ingest_token()
                signal = normalize_signal(payload)
                signal_id = hashlib.sha256(
                    json.dumps(signal, sort_keys=True).encode("utf-8")
                ).hexdigest()
                store_live_signal(signal, signal_id)
                result = deliver_to_subscriptions(signal)
                self._send_json(result, status=200 if result["failed"] == 0 else 502)
            else:
                self._send_json({"error": "Not found."}, status=404)
        except ApiError as error:
            self._send_json({"error": str(error)}, status=error.status)
        except (sqlite3.Error, OSError) as error:
            logging.exception("Push API storage or delivery failure.")
            self._send_json({"error": "The push service encountered a server error."}, status=500)

    def _read_json(self):
        content_length = self.headers.get("Content-Length")
        if content_length is None:
            raise ApiError("Content-Length is required.")
        try:
            length = int(content_length)
        except ValueError as error:
            raise ApiError("Invalid Content-Length.") from error
        if length < 1 or length > MAX_REQUEST_SIZE:
            raise ApiError("Request body must be between 1 and 16 KB.", status=413)
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ApiError("Request body must be valid JSON.") from error
        if not isinstance(payload, dict):
            raise ApiError("Request body must be a JSON object.")
        return payload

    def _require_ingest_token(self):
        if not SIGNAL_INGEST_TOKEN:
            raise ApiError("The signal-ingest endpoint is not configured.", status=503)
        provided = self.headers.get("Authorization", "")
        expected = f"Bearer {SIGNAL_INGEST_TOKEN}"
        if not hmac.compare_digest(provided, expected):
            raise ApiError("Invalid signal-ingest authorization.", status=401)

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        origin = self.headers.get("Origin", "")
        if origin and self._origin_allowed():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    initialize_database()
    monitor_stop = threading.Event()

    def refresh_source(source_key, fetcher, notify):
        source_name = LIVE_SOURCE_STATUS[source_key]["name"]
        try:
            result = fetcher(notify=notify)
        except (requests.RequestException, ValueError, sqlite3.Error, OSError) as error:
            update_live_source_status(source_key, error)
            logging.warning("Could not refresh %s source: %s", source_name, error)
            return
        update_live_source_status(source_key)
        if result["accepted"]:
            logging.info(
                "%s refresh accepted %s signal(s), delivered %s push(es).",
                source_name,
                result["accepted"],
                result["delivered"],
            )

    def monitor_feeds():
        initial_refresh = True
        last_news_poll = 0
        while not monitor_stop.is_set():
            refresh_source("federal_register", fetch_federal_register_signals, not initial_refresh)
            refresh_source("white_house", fetch_white_house_signals, not initial_refresh)
            now = time.monotonic()
            if NEWS_API_KEY and now - last_news_poll >= NEWS_API_POLL_SECONDS:
                refresh_source("news_api", fetch_news_api_signals, not initial_refresh)
                last_news_poll = now
            initial_refresh = False
            monitor_stop.wait(LIVE_POLL_SECONDS)

    monitor_thread = threading.Thread(target=monitor_feeds, name="live-feed-monitor", daemon=True)
    monitor_thread.start()
    logging.info("Signal Desk push server starting on 127.0.0.1:%s", PORT)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), PushAppHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Stopping Signal Desk push server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
