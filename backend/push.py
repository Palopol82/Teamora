"""Web Push (v1.9.4): notifications that reach a phone or PC even when Teamora is closed.

Needs the optional package `pywebpush` (pip install pywebpush). Without it everything else works and the
Account window says that notifications are not available on this server.
The server's VAPID key pair is created on first use and kept in data/vapid_private.pem - never delete it,
or every device has to switch notifications on again.
"""
import base64
import json
import os
import sqlite3
import threading
from pathlib import Path

try:
    from pywebpush import WebPushException, webpush
except Exception:                                    # not installed: push is simply off
    webpush = None
    WebPushException = Exception

CATEGORIES = ("chat", "notes", "schedule")
DEFAULT_PREFS = {"chat": 1, "notes": 1, "schedule": 1}


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def vapid_keys(data: Path):
    """(path of the private key file, public key as base64url) - created on first use. None if `cryptography` is missing."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except Exception:
        return None
    pem = data / "vapid_private.pem"
    if pem.exists():
        key = serialization.load_pem_private_key(pem.read_bytes(), None)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        try:
            os.chmod(pem, 0o600)
        except OSError:
            pass
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return pem, b64u(pub)


def default_sender(pem: Path):
    """The real sender: returns the HTTP status of the push service (0 = could not reach it)."""
    sub = os.environ.get("TEAMORA_PUSH_SUB", "mailto:admin@example.com")

    def send(endpoint: str, p256dh: str, auth: str, payload: str) -> int:
        try:
            webpush(subscription_info={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}, data=payload,
                    vapid_private_key=str(pem), vapid_claims={"sub": sub}, ttl=86400, timeout=10)
            return 201
        except WebPushException as e:
            return getattr(getattr(e, "response", None), "status_code", 0) or 0
        except Exception:
            return 0
    return send


def deliver(db_path: Path, user_ids, category: str, payload: dict, sender, exclude_endpoint: str = ""):
    """Send one notification to every subscribed device of these users who want this category. Dead subscriptions are removed."""
    ids = [int(u) for u in user_ids]
    if not ids:
        return 0
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    sent = 0
    try:
        marks = ",".join("?" * len(ids))
        text = json.dumps(payload, ensure_ascii=False)
        for r in conn.execute(f"SELECT * FROM push_subs WHERE user_id IN ({marks})", ids).fetchall():
            try:
                prefs = json.loads(r["prefs"])
            except ValueError:
                prefs = DEFAULT_PREFS
            if not prefs.get(category) or r["endpoint"] == exclude_endpoint:
                continue
            code = sender(r["endpoint"], r["p256dh"], r["auth"], text)
            if code in (404, 410):                      # the person removed the app / turned notifications off in the browser
                conn.execute("DELETE FROM push_subs WHERE id=?", (r["id"],))
            elif 200 <= code < 300:
                sent += 1
        conn.commit()
    finally:
        conn.close()
    return sent


def notify(db_path: Path, user_ids, category: str, payload: dict, sender, sync: bool = False):
    """Fire and forget (a slow push service must never slow the app down). `sync` is for tests."""
    if sender is None:
        return 0
    if sync:
        return deliver(db_path, user_ids, category, payload, sender)
    threading.Thread(target=lambda: deliver(db_path, user_ids, category, payload, sender), daemon=True).start()
    return 0
