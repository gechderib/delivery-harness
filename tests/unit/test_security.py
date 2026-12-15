import pytest

from harness.security import AuthError, sign, verify

S, BODY, NOW = "s3cret", b'{"a":1}', 1_000_000


def hdr(secret=S, body=BODY, t=NOW):
    return f"Bearer {secret}", sign(secret, body, t)


def test_valid_call_passes():
    a, sig = hdr()
    verify(S, a, sig, BODY, now=NOW)


@pytest.mark.parametrize("case", ["no_secret", "no_bearer", "wrong_bearer", "no_sig", "bad_sig",
                                  "tampered_body", "stale", "future", "malformed"])
def test_rejected(case):
    a, sig = hdr()
    secret, body, now = S, BODY, NOW
    if case == "no_secret": secret = ""
    if case == "no_bearer": a = None
    if case == "wrong_bearer": a = "Bearer nope"
    if case == "no_sig": sig = None
    if case == "bad_sig": sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    if case == "tampered_body": body = b'{"a":2}'
    if case == "stale": now = NOW + 3600  # an hour-old timestamp
    if case == "future": now = NOW - 3600
    if case == "malformed": sig = "garbage"
    with pytest.raises(AuthError):
        verify(secret, a, sig, body, now=now)
