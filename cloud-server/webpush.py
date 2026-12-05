"""Web Push for the website's notifications (1.2.0), on `cryptography` alone.

- RFC 8030: the message is a POST to the endpoint of the browser's push service, with TTL,
  Urgency and Topic.
- RFC 8291: the payload is encrypted for the subscription (ECDH with its p256dh key and its auth
  secret, HKDF, AES-128-GCM, Content-Encoding aes128gcm of RFC 8188 in a single record).
- RFC 8292: the server proves itself with VAPID, a JWT signed with ES256 by its P-256 key; the
  browser was given the public half (applicationServerKey) when it subscribed.

Nothing here knows the queue: app.py decides what is sent to whom.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# RFC 8291 section 4: one record of this size holds every message the push services accept.
RECORD_SIZE = 4096
# What the push services must accept as the body (RFC 8030 section 7.2), header included.
MAX_BODY_BYTES = 4096
P256_POINT_BYTES = 65
AUTH_SECRET_BYTES = 16
SALT_BYTES = 16
TAG_BYTES = 16
# salt, rs, idlen and keyid of the aes128gcm header (RFC 8188 section 2.1).
HEADER_BYTES = SALT_BYTES + 4 + 1 + P256_POINT_BYTES
# The longest plaintext that fits the body: the header, the tag and the padding delimiter less.
MAX_PLAINTEXT_BYTES = MAX_BODY_BYTES - HEADER_BYTES - TAG_BYTES - 1
# RFC 8292 section 2: no more than 24 hours.
VAPID_TOKEN_SECONDS = 12 * 60 * 60
TOPIC_MAX_CHARACTERS = 32
URGENCIES = {"very-low", "low", "normal", "high"}
BASE64URL_PATTERN = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")


class WebPushError(ValueError):
    """A key, a subscription or a message that cannot be used."""


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    """Strict base64url, with or without the padding."""
    if not isinstance(text, str) or not BASE64URL_PATTERN.fullmatch(text):
        raise WebPushError("not base64url")
    unpadded = text.rstrip("=")
    if len(unpadded) % 4 == 1:
        raise WebPushError("not base64url")
    try:
        decoded = base64.urlsafe_b64decode(unpadded + "=" * (-len(unpadded) % 4))
    except (ValueError, TypeError) as error:
        raise WebPushError("not base64url") from error
    if b64url_encode(decoded) != unpadded:
        # Left-over bits: another text would decode to the same bytes.
        raise WebPushError("not base64url")
    return decoded


def p256_public_key(point: bytes) -> ec.EllipticCurvePublicKey:
    """The browser's p256dh key: an uncompressed point on P-256."""
    if len(point) != P256_POINT_BYTES or point[0] != 0x04:
        raise WebPushError("not an uncompressed P-256 point")
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError as error:
        raise WebPushError("not a point on P-256") from error


def uncompressed_point(public_key: ec.EllipticCurvePublicKey) -> bytes:
    return public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


# --- VAPID (RFC 8292) ----------------------------------------------------------------------------


class VapidKey:
    """The server's P-256 key pair."""

    def __init__(self, private_key: ec.EllipticCurvePrivateKey):
        if not isinstance(private_key, ec.EllipticCurvePrivateKey) or not isinstance(
            private_key.curve, ec.SECP256R1
        ):
            raise WebPushError("the VAPID key must be a P-256 private key")
        self.private_key = private_key
        self.public_point = uncompressed_point(private_key.public_key())

    @classmethod
    def from_pem(cls, data: bytes) -> "VapidKey":
        try:
            key = serialization.load_pem_private_key(data, password=None)
        except (ValueError, TypeError) as error:
            raise WebPushError("the VAPID key file is not an unencrypted PEM private key") from error
        return cls(key)

    @classmethod
    def from_file(cls, path: str | os.PathLike) -> "VapidKey":
        return cls.from_pem(Path(path).read_bytes())

    @property
    def application_server_key(self) -> str:
        """What the browser is given to subscribe with: base64url of the uncompressed point."""
        return b64url_encode(self.public_point)

    def jwt(self, audience: str, subject: str, *, now: float | None = None,
            lifetime: int = VAPID_TOKEN_SECONDS) -> str:
        if not 0 < lifetime <= 24 * 60 * 60:
            raise WebPushError("a VAPID token lasts at most 24 hours")
        issued = int(time.time() if now is None else now)
        header = {"typ": "JWT", "alg": "ES256"}
        claims = {"aud": audience, "exp": issued + lifetime, "sub": subject}
        signing_input = ".".join(
            b64url_encode(json.dumps(part, separators=(",", ":")).encode("utf-8"))
            for part in (header, claims)
        ).encode("ascii")
        der = self.private_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return f"{signing_input.decode('ascii')}.{b64url_encode(signature)}"

    def authorization(self, endpoint: str, subject: str, *, now: float | None = None) -> str:
        """The Authorization header for a message to [endpoint] (RFC 8292 section 3)."""
        token = self.jwt(endpoint_audience(endpoint), subject, now=now)
        return f"vapid t={token}, k={self.application_server_key}"


def generate_private_key_pem() -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def endpoint_audience(endpoint: str) -> str:
    """The origin of the push service: scheme and host (and a port that is not the default)."""
    parts = urlsplit(endpoint)
    if parts.scheme != "https" or not parts.hostname:
        raise WebPushError("the endpoint is not an https URL")
    host = parts.hostname
    if ":" in host:
        host = f"[{host}]"
    port = parts.port
    return f"https://{host}" if port in (None, 443) else f"https://{host}:{port}"


def valid_subject(subject: str) -> bool:
    """RFC 8292 section 2.1: a mailto: address or an https: URL."""
    if not isinstance(subject, str):
        return False
    if subject.startswith("mailto:"):
        return len(subject) > len("mailto:") and "@" in subject
    parts = urlsplit(subject)
    return parts.scheme == "https" and bool(parts.hostname)


# --- message encryption (RFC 8291) ---------------------------------------------------------------


def encrypt(
    plaintext: bytes,
    user_agent_public: bytes,
    auth_secret: bytes,
    *,
    server_private_key: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """The aes128gcm body of one message: the header, then a single record.

    A new key pair and salt are made for every message; the two keyword arguments are there for
    the test vector of RFC 8291 Appendix A.
    """
    if len(plaintext) > MAX_PLAINTEXT_BYTES:
        raise WebPushError("the message is too long for one record")
    if len(auth_secret) != AUTH_SECRET_BYTES:
        raise WebPushError("the auth secret is not 16 bytes")
    receiver = p256_public_key(user_agent_public)
    sender = server_private_key or ec.generate_private_key(ec.SECP256R1())
    sender_public = uncompressed_point(sender.public_key())
    salt = os.urandom(SALT_BYTES) if salt is None else salt
    if len(salt) != SALT_BYTES:
        raise WebPushError("the salt is not 16 bytes")

    ecdh_secret = sender.exchange(ec.ECDH(), receiver)
    # PRK_key = HMAC(auth_secret, ecdh_secret); IKM = HMAC(PRK_key, key_info || 0x01)
    key_info = b"WebPush: info\x00" + user_agent_public + sender_public
    ikm = HKDF(hashes.SHA256(), 32, salt=auth_secret, info=key_info).derive(ecdh_secret)
    # PRK = HMAC(salt, IKM); CEK and NONCE are expanded from it.
    cek = HKDF(
        hashes.SHA256(), 16, salt=salt, info=b"Content-Encoding: aes128gcm\x00"
    ).derive(ikm)
    nonce = HKDF(
        hashes.SHA256(), 12, salt=salt, info=b"Content-Encoding: nonce\x00"
    ).derive(ikm)
    # The only record is the last one: delimiter 0x02, no further padding. Its sequence number
    # is 0, so the nonce is used as it is.
    record = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_public)]) + sender_public
    return header + record


# --- the message ---------------------------------------------------------------------------------


def topic_header(*parts: str) -> str:
    """RFC 8030 section 5.4: at most 32 characters of the URL-safe base64 alphabet.

    Made from a digest, so that any text gives a valid and stable topic.
    """
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).digest()
    return b64url_encode(digest)[:TOPIC_MAX_CHARACTERS]


def fit_payload(fields: dict, body_key: str = "body") -> bytes:
    """The JSON of [fields], its body shortened when the whole would not fit one record."""
    def encoded(values: dict) -> bytes:
        return json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    data = encoded(fields)
    if len(data) <= MAX_PLAINTEXT_BYTES:
        return data
    body = str(fields.get(body_key) or "")
    low, high = 0, len(body)
    best = encoded({**fields, body_key: "…"})
    while low <= high:
        middle = (low + high) // 2
        candidate = encoded({**fields, body_key: body[:middle].rstrip() + "…"})
        if len(candidate) <= MAX_PLAINTEXT_BYTES:
            best = candidate
            low = middle + 1
        else:
            high = middle - 1
    if len(best) > MAX_PLAINTEXT_BYTES:
        raise WebPushError("the message is too long for one record")
    return best


class PushResult:
    """What the push service answered: a status code, or None when it was not reached."""

    def __init__(self, status: int | None, detail: str = ""):
        self.status = status
        self.detail = detail

    @property
    def delivered(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    @property
    def gone(self) -> bool:
        """The subscription no longer exists (RFC 8030 section 7.3)."""
        return self.status in (404, 410)

    def __repr__(self) -> str:
        return f"PushResult({self.status!r})"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirects())


def post_message(endpoint: str, body: bytes, headers: dict[str, str], timeout: float) -> PushResult:
    """POSTs one message. Redirects are not followed: the endpoint came from a browser."""
    request = urllib.request.Request(endpoint, data=body, method="POST", headers=headers)
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            response.read(1024)
            return PushResult(response.status)
    except urllib.error.HTTPError as error:
        try:
            error.read(1024)
        except Exception:
            pass
        return PushResult(error.code)
    except (urllib.error.URLError, OSError, ValueError) as error:
        return PushResult(None, type(error).__name__)


def message_headers(
    vapid: VapidKey,
    endpoint: str,
    subject: str,
    *,
    ttl: int,
    urgency: str,
    topic: str | None,
    now: float | None = None,
) -> dict[str, str]:
    if urgency not in URGENCIES:
        raise WebPushError("unknown urgency")
    headers = {
        "Authorization": vapid.authorization(endpoint, subject, now=now),
        "TTL": str(max(0, int(ttl))),
        "Urgency": urgency,
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
    }
    if topic:
        headers["Topic"] = topic
    return headers
