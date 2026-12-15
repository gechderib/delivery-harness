"""Verify that a call really comes from Sim Hours and is fresh (Factory contract v1).

Every call carries:
  Authorization: Bearer <registration secret>
  X-SimHours-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">  (RFC 2104)
Fails closed: an empty secret rejects everything.
"""
import hashlib
import hmac
import time

MAX_SKEW_SECONDS = 300


class AuthError(Exception):
    pass


def sign(secret: str, body: bytes, t: int) -> str:
    mac = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256)
    return f"t={t},v1={mac.hexdigest()}"


def verify(secret: str, authorization: str | None, signature: str | None,
           body: bytes, now: float | None = None) -> None:
    if not secret:
        raise AuthError("registration secret not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError("missing bearer token")
    if not hmac.compare_digest(authorization[7:].encode(), secret.encode()):
        raise AuthError("bad bearer token")
    if not signature:
        raise AuthError("missing signature")
    try:
        parts = dict(p.split("=", 1) for p in signature.split(","))
        t = int(parts["t"])
        v1 = parts["v1"]
    except (ValueError, KeyError):
        raise AuthError("malformed signature")
    if abs((now if now is not None else time.time()) - t) > MAX_SKEW_SECONDS:
        raise AuthError("stale timestamp")
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(v1, expected):
        raise AuthError("bad signature")
