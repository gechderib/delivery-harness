import base64

import pytest

from harness.door.security import AuthError, sign, verify

SECRET = "whsec_" + base64.b64encode(b"super-secret-key").decode()
BODY, NOW, MID = b'{"a":1}', 1_000_000, "msg_1"


def good(t=NOW):
    return MID, str(t), sign(SECRET, MID, t, BODY)


def test_valid_call_passes():
    i, t, s = good()
    verify(SECRET, i, t, s, BODY, now=NOW)


def test_raw_string_key_is_also_accepted():
    import hashlib, hmac
    mac = base64.b64encode(hmac.new(SECRET.encode(), f"{MID}.{NOW}.".encode() + BODY, hashlib.sha256).digest()).decode()
    verify(SECRET, MID, str(NOW), "v1," + mac, BODY, now=NOW)


def test_rotation_list_with_one_good_signature_passes():
    i, t, s = good()
    verify(SECRET, i, t, "v1,AAAA " + s, BODY, now=NOW)


@pytest.mark.parametrize("case", ["no_secret", "no_id", "no_ts", "no_sig", "bad_sig", "tampered_body",
                                  "other_id", "stale_hour", "future", "malformed_ts", "wrong_version"])
def test_rejected(case):
    i, t, s = good()
    secret, body, now = SECRET, BODY, NOW
    if case == "no_secret": secret = ""
    if case == "no_id": i = None
    if case == "no_ts": t = None
    if case == "no_sig": s = None
    if case == "bad_sig": s = "v1,AAAAAAAA"
    if case == "tampered_body": body = b'{"a":2}'
    if case == "other_id": i = "msg_2"
    if case == "stale_hour": now = NOW + 3600
    if case == "future": now = NOW - 3600
    if case == "malformed_ts": t = "abc"
    if case == "wrong_version": s = s.replace("v1,", "v2,")
    with pytest.raises(AuthError):
        verify(secret, i, t, s, body, now=now)
