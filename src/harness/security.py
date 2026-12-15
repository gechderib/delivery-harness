"""Verify that a call really comes from Sim Hours and is fresh (Factory contract v1 guide).

Standard Webhooks headers:
  webhook-id, webhook-timestamp, webhook-signature: "v1,<base64 HMAC-SHA256 of '{id}.{timestamp}.{raw body}'>"
keyed with the whsec_... secret. Timestamps more than 5 minutes off are refused.
Fails closed: an empty secret rejects everything. Over Relay nothing is signed; this is HTTPS only.
"""
import base64
import hashlib
import hmac
import time

MAX_SKEW_SECONDS = 300


class AuthError(Exception):
    pass


def _keys(secret: str) -> list[bytes]:
    """Standard Webhooks keys with base64(secret minus 'whsec_'); also accept the raw string, since the
    guide only says 'keyed with your whsec_ secret'. A wrong guess just fails to match."""
    keys = []
    raw = secret[6:] if secret.startswith("whsec_") else secret
    try:
        keys.append(base64.b64decode(raw, validate=True))
    except ValueError:
        pass
    keys.append(secret.encode())
    return keys


def sign(secret: str, msg_id: str, timestamp: int, body: bytes) -> str:
    key = _keys(secret)[0]
    mac = hmac.new(key, f"{msg_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode()


def verify(secret: str, msg_id: str | None, timestamp: str | None, signature: str | None,
           body: bytes, now: float | None = None) -> None:
    if not secret:
        raise AuthError("signing secret not configured")
    if not (msg_id and timestamp and signature):
        raise AuthError("missing webhook headers")
    try:
        t = int(timestamp)
    except ValueError:
        raise AuthError("malformed timestamp")
    if abs((now if now is not None else time.time()) - t) > MAX_SKEW_SECONDS:
        raise AuthError("stale timestamp")
    signed = f"{msg_id}.{t}.".encode() + body
    candidates = [base64.b64encode(hmac.new(k, signed, hashlib.sha256).digest()).decode() for k in _keys(secret)]
    for part in signature.split():  # several signatures may be listed during key rotation
        version, _, value = part.partition(",")
        if version == "v1" and any(hmac.compare_digest(value, c) for c in candidates):
            return
    raise AuthError("bad signature")
