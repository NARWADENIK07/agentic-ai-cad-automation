"""F14: pure auth pieces: role table, password hashing, tokens, rate limiter."""

from __future__ import annotations

import time

import jwt

from backend.app.auth import passwords, tokens
from backend.app.auth.limiter import RateLimiter
from backend.app.auth.permissions import ROLE_ACTIONS, Action, Role, allows

SECRET = "s" * 48


def test_role_table_matches_the_documented_rules():
    assert set(ROLE_ACTIONS) == set(Role)
    assert not allows("viewer", Action.REQUEST_APPROVE) and allows(
        "viewer", Action.REQUEST_READ
    )
    assert allows("reviewer", Action.REQUEST_APPROVE) and allows(
        "reviewer", Action.REQUEST_REJECT
    )
    for edit in (
        Action.REQUEST_EDIT,
        Action.REQUEST_CREATE,
        Action.REQUEST_CLARIFY,
        Action.DOCUMENT_IMPORT,
        Action.JOB_CANCEL,
    ):
        assert not allows("reviewer", edit) and allows("engineer", edit)
    assert all(allows("owner", a) and allows("admin", a) for a in Action)
    assert not allows("member", Action.PROJECT_READ) and not allows(
        None, Action.PROJECT_READ
    )  # unknown roles allow nothing


def test_viewer_is_read_only():
    writes = {a for a in Action if not a.value.endswith((".read", ".download"))}
    assert not any(allows("viewer", a) for a in writes)


def test_passwords_use_argon2id_and_verify():
    stored = passwords.hash_password("correct horse battery")
    assert stored.startswith("$argon2id$") and "correct" not in stored
    assert passwords.verify_password(stored, "correct horse battery")
    assert not passwords.verify_password(stored, "wrong")
    assert not passwords.verify_password(
        None, "anything"
    ) and not passwords.verify_password("garbage", "x")


def test_access_token_round_trip_and_rejections():
    good = tokens.issue_access_token(SECRET, "usr_1", "sess1", 60)
    claims = tokens.read_access_token(SECRET, good)
    assert claims and (claims.user_id, claims.session_id) == ("usr_1", "sess1")
    assert (
        tokens.read_access_token(
            SECRET,
            tokens.issue_access_token(SECRET, "usr_1", "s", 60, now=time.time() - 3600),
        )
        is None
    )
    assert tokens.read_access_token("x" * 48, good) is None
    assert tokens.read_access_token(SECRET, good[:-3] + "abc") is None
    assert tokens.read_access_token(SECRET, "not a token") is None
    unsigned = jwt.encode(
        {
            "sub": "usr_1",
            "sid": "s",
            "iss": tokens.ISSUER,
            "typ": "access",
            "iat": 1,
            "exp": 4102444800,
        },
        None,
        algorithm="none",
    )
    assert tokens.read_access_token(SECRET, unsigned) is None
    refresh_typed = jwt.encode(
        {
            "sub": "u",
            "sid": "s",
            "iss": tokens.ISSUER,
            "typ": "refresh",
            "iat": 1,
            "exp": 4102444800,
        },
        SECRET,
        algorithm="HS256",
    )
    assert tokens.read_access_token(SECRET, refresh_typed) is None


def test_refresh_tokens_are_random_and_digested():
    a, b = tokens.new_refresh_token(), tokens.new_refresh_token()
    assert (
        a != b
        and len(a) >= 43
        and tokens.digest(a) != a
        and len(tokens.digest(a)) == 64
    )


def test_rate_limiter_window():
    now = [0.0]
    limiter = RateLimiter(2, 10.0, clock=lambda: now[0])
    assert limiter.check("k") is None and limiter.check("k") is None
    assert limiter.check("k") == 10.0 and limiter.check("other") is None
    now[0] = 10.5
    assert limiter.check("k") is None
