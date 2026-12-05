import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import webpush
from webpush import b64url_decode, b64url_encode


def decrypt_message(body: bytes, receiver: ec.EllipticCurvePrivateKey, auth_secret: bytes) -> bytes:
    """What the browser does with a message (RFC 8291), for the tests."""
    salt = body[:16]
    record_size = int.from_bytes(body[16:20], "big")
    key_length = body[20]
    sender_public = body[21:21 + key_length]
    record = body[21 + key_length:]
    assert record_size == 4096 and len(record) <= record_size
    receiver_public = webpush.uncompressed_point(receiver.public_key())
    secret = receiver.exchange(ec.ECDH(), webpush.p256_public_key(sender_public))
    ikm = HKDF(
        hashes.SHA256(), 32, salt=auth_secret,
        info=b"WebPush: info\x00" + receiver_public + sender_public,
    ).derive(secret)
    cek = HKDF(hashes.SHA256(), 16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
    padded = AESGCM(cek).decrypt(nonce, record, None)
    content = padded.rstrip(b"\x00")
    assert content.endswith(b"\x02"), "a single record ends with the delimiter 0x02"
    return content[:-1]


def verify_vapid_token(token: str, public_point: bytes) -> dict:
    """Checks the ES256 signature of a VAPID JWT and answers its claims."""
    header, claims, signature = token.split(".")
    raw = b64url_decode(signature)
    assert len(raw) == 64
    webpush.p256_public_key(public_point).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
        f"{header}.{claims}".encode("ascii"),
        ec.ECDSA(hashes.SHA256()),
    )
    assert json.loads(b64url_decode(header)) == {"typ": "JWT", "alg": "ES256"}
    return json.loads(b64url_decode(claims))


class Rfc8291TestVector(unittest.TestCase):
    """RFC 8291 Appendix A."""

    plaintext = b"When I grow up, I want to be a watermelon"
    server_private = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
    server_public = (
        "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"
    )
    receiver_private = "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"
    receiver_public = (
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
    )
    salt = "DGv6ra1nlYgDCS1FRnbzlw"
    auth_secret = "BTBZMqHH6r4Tts7J_aSIgg"
    message = (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLoc"
        "InmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLV"
        "WGNWQexSgSxsj_Qulcy4a-fN"
    )

    @staticmethod
    def private_key(text: str) -> ec.EllipticCurvePrivateKey:
        return ec.derive_private_key(int.from_bytes(b64url_decode(text), "big"), ec.SECP256R1())

    def test_the_message_of_the_rfc_is_made_byte_for_byte(self):
        server = self.private_key(self.server_private)
        self.assertEqual(self.server_public, b64url_encode(webpush.uncompressed_point(server.public_key())))
        body = webpush.encrypt(
            self.plaintext,
            b64url_decode(self.receiver_public),
            b64url_decode(self.auth_secret),
            server_private_key=server,
            salt=b64url_decode(self.salt),
        )
        self.assertEqual(self.message, b64url_encode(body))

    def test_the_browser_reads_the_message_of_the_rfc(self):
        self.assertEqual(
            self.plaintext,
            decrypt_message(
                b64url_decode(self.message),
                self.private_key(self.receiver_private),
                b64url_decode(self.auth_secret),
            ),
        )

    def test_every_message_has_a_key_and_salt_of_its_own(self):
        receiver = ec.generate_private_key(ec.SECP256R1())
        point = webpush.uncompressed_point(receiver.public_key())
        auth = os.urandom(16)
        first = webpush.encrypt(b"{}", point, auth)
        second = webpush.encrypt(b"{}", point, auth)
        self.assertNotEqual(first[:86], second[:86])
        self.assertEqual(b"{}", decrypt_message(first, receiver, auth))

    def test_what_cannot_be_encrypted_is_refused(self):
        point = webpush.uncompressed_point(ec.generate_private_key(ec.SECP256R1()).public_key())
        with self.assertRaises(webpush.WebPushError):
            webpush.encrypt(b"x" * (webpush.MAX_PLAINTEXT_BYTES + 1), point, os.urandom(16))
        with self.assertRaises(webpush.WebPushError):
            webpush.encrypt(b"x", point, os.urandom(15))
        with self.assertRaises(webpush.WebPushError):
            webpush.encrypt(b"x", b"\x04" + b"\x01" * 64, os.urandom(16))
        # The longest message fits the 4096 bytes every push service takes.
        longest = webpush.encrypt(b"x" * webpush.MAX_PLAINTEXT_BYTES, point, os.urandom(16))
        self.assertEqual(webpush.MAX_BODY_BYTES, len(longest))


class VapidTest(unittest.TestCase):
    def setUp(self):
        self.key = webpush.VapidKey.from_pem(webpush.generate_private_key_pem())

    def test_the_public_key_is_the_uncompressed_point(self):
        public = b64url_decode(self.key.application_server_key)
        self.assertEqual(65, len(public))
        self.assertEqual(4, public[0])
        self.assertNotIn("=", self.key.application_server_key)

    def test_the_token_is_signed_by_the_key_for_the_push_service(self):
        header = self.key.authorization(
            "https://fcm.googleapis.com/fcm/send/abc:def?x=1", "mailto:admin@example.test", now=1_000
        )
        self.assertTrue(header.startswith("vapid t="))
        token, public = header[len("vapid t="):].split(", k=")
        self.assertEqual(self.key.application_server_key, public)
        claims = verify_vapid_token(token, b64url_decode(public))
        self.assertEqual(
            {"aud": "https://fcm.googleapis.com", "exp": 1_000 + 12 * 3600, "sub": "mailto:admin@example.test"},
            claims,
        )
        self.assertLessEqual(claims["exp"] - 1_000, 24 * 3600)
        # Another key's signature does not pass.
        other = webpush.VapidKey.from_pem(webpush.generate_private_key_pem())
        with self.assertRaises(InvalidSignature):
            verify_vapid_token(token, other.public_point)

    def test_the_audience_is_the_origin_of_the_endpoint(self):
        self.assertEqual("https://push.example.test", webpush.endpoint_audience("https://push.example.test/a/b"))
        self.assertEqual(
            "https://push.example.test:8443", webpush.endpoint_audience("https://push.example.test:8443/a")
        )
        with self.assertRaises(webpush.WebPushError):
            webpush.endpoint_audience("http://push.example.test/a")
        with self.assertRaises(webpush.WebPushError):
            self.key.jwt("https://push.example.test", "mailto:a@b.test", lifetime=24 * 3600 + 1)

    def test_subjects(self):
        self.assertTrue(webpush.valid_subject("mailto:admin@example.test"))
        self.assertTrue(webpush.valid_subject("https://queue.example.test/queue-status"))
        for subject in ("", "mailto:", "http://queue.example.test", "admin@example.test"):
            self.assertFalse(webpush.valid_subject(subject), subject)

    def test_only_a_p256_private_key_in_pem_is_taken(self):
        with self.assertRaises(webpush.WebPushError):
            webpush.VapidKey.from_pem(b"-----BEGIN PRIVATE KEY-----\nnope\n-----END PRIVATE KEY-----\n")
        from cryptography.hazmat.primitives import serialization

        other_curve = ec.generate_private_key(ec.SECP384R1()).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        with self.assertRaises(webpush.WebPushError):
            webpush.VapidKey.from_pem(other_curve)


class MessageTest(unittest.TestCase):
    def test_base64url_is_read_strictly(self):
        self.assertEqual(b"\xfb\xff", b64url_decode("-_8"))
        self.assertEqual(b"\xfb\xff", b64url_decode("-_8="))
        for text in ("+/8", "a", "ab$", "", "-_9"):
            with self.assertRaises(webpush.WebPushError, msg=text):
                b64url_decode(text)

    def test_the_topic_is_short_and_url_safe(self):
        topic = webpush.topic_header("a" * 24, "turn")
        self.assertEqual(32, len(topic))
        self.assertRegex(topic, r"^[A-Za-z0-9_-]+$")
        self.assertEqual(topic, webpush.topic_header("a" * 24, "turn"))
        self.assertNotEqual(topic, webpush.topic_header("b" * 24, "turn"))

    def test_a_long_body_is_shortened_to_fit_one_record(self):
        fields = {"title": "标题", "body": "长" * 2000, "url": None}
        data = webpush.fit_payload(fields)
        self.assertLessEqual(len(data), webpush.MAX_PLAINTEXT_BYTES)
        decoded = json.loads(data)
        self.assertTrue(decoded["body"].endswith("…"))
        self.assertGreater(len(decoded["body"]), 1000)
        short = {"title": "标题", "body": "短句。"}
        self.assertEqual(short, json.loads(webpush.fit_payload(short)))

    def test_headers(self):
        key = webpush.VapidKey.from_pem(webpush.generate_private_key_pem())
        headers = webpush.message_headers(
            key, "https://push.example.test/x", "mailto:a@b.test", ttl=600, urgency="high", topic="abc"
        )
        self.assertEqual("600", headers["TTL"])
        self.assertEqual("high", headers["Urgency"])
        self.assertEqual("abc", headers["Topic"])
        self.assertEqual("aes128gcm", headers["Content-Encoding"])
        with self.assertRaises(webpush.WebPushError):
            webpush.message_headers(
                key, "https://push.example.test/x", "mailto:a@b.test", ttl=1, urgency="urgent", topic=None
            )


class KeyScriptTest(unittest.TestCase):
    def test_the_script_writes_a_private_key_only_for_its_owner_and_prints_the_public_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "vapid.pem"
            script = Path(__file__).resolve().parent / "generate_vapid_key.py"
            run = subprocess.run(
                [sys.executable, str(script), str(path)],
                capture_output=True, text=True, check=True, cwd=script.parent,
            )
            self.assertEqual(0o600, stat.S_IMODE(path.stat().st_mode))
            key = webpush.VapidKey.from_file(path)
            self.assertEqual(key.application_server_key, run.stdout.strip())
            self.assertNotIn("PRIVATE", run.stdout)
            # An existing file is never overwritten.
            again = subprocess.run(
                [sys.executable, str(script), str(path)],
                capture_output=True, text=True, cwd=script.parent,
            )
            self.assertEqual(1, again.returncode)
            self.assertEqual(key.application_server_key, webpush.VapidKey.from_file(path).application_server_key)


if __name__ == "__main__":
    unittest.main()
