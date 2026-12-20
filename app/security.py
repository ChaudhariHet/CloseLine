"""Authentication, password hashing, API key helpers, and sliding-window rate limiting."""
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque

import bcrypt
from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

COOKIE_NAME = "closeline_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7
UNSUBSCRIBE_DEFAULT_MAX_AGE = 60 * 60 * 24 * 30
_EPHEMERAL_SECRET = secrets.token_urlsafe(32)


def is_production() -> bool:
    env = os.getenv("ENV", "").strip().lower()
    secure = os.getenv("SECURE_COOKIES", "").strip().lower()
    return env in ("prod", "production") or secure in ("1", "true", "yes")


def get_session_secret() -> str:
    val = os.getenv("SECRET_KEY", "").strip() or os.getenv("SESSION_SECRET", "").strip()
    if val:
        return val
    if is_production():
        raise RuntimeError("SECRET_KEY (or SESSION_SECRET) must be set when ENV=production.")
    return _EPHEMERAL_SECRET


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_session_secret(), salt="closeline-session")


def sign_session(user_id: int) -> str:
    return _serializer().dumps({"uid": int(user_id)})


def verify_session(token: str) -> int | None:
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
        uid = data.get("uid") if isinstance(data, dict) else None
        return int(uid) if uid is not None else None
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return None


def _unsubscribe_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_session_secret(), salt="closeline-unsubscribe")


def sign_unsubscribe_token(owner_id: int, email: str, lead_id: int | None = None) -> str:
    return _unsubscribe_serializer().dumps({
        "uid": int(owner_id),
        "email": email.strip().lower(),
        "lid": int(lead_id) if lead_id is not None else None,
    })


def verify_unsubscribe_token(token: str, max_age: int | None = None) -> tuple[dict | None, str | None]:
    if not token:
        return None, "invalid"
    age = max_age if max_age is not None else env_int("UNSUBSCRIBE_TOKEN_MAX_AGE_SECONDS", UNSUBSCRIBE_DEFAULT_MAX_AGE)
    try:
        data = _unsubscribe_serializer().loads(token, max_age=age)
        if not isinstance(data, dict):
            return None, "invalid"
        uid = data.get("uid")
        email = data.get("email")
        lid = data.get("lid")
        if uid is None or not isinstance(email, str) or not email.strip():
            return None, "invalid"
        return {
            "uid": int(uid),
            "email": email.strip().lower(),
            "lid": int(lid) if lid is not None else None,
        }, None
    except SignatureExpired:
        return None, "expired"
    except (BadSignature, ValueError, TypeError):
        return None, "invalid"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    if not password or not hashed:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


_DUMMY_PASSWORD_HASH = hash_password("closeline-dummy-timing-guard")


def verify_dummy_password(password: str) -> None:
    """Run bcrypt verification for non-existent users to reduce login timing differences."""
    verify_password(password or "invalid", _DUMMY_PASSWORD_HASH)


def verify_invite_code(code: str) -> bool:
    expected = os.getenv("SIGNUP_CODE", "").strip()
    if not expected:
        raise HTTPException(503, "Signup is disabled: SIGNUP_CODE is not configured.")
    return hmac.compare_digest((code or "").strip(), expected)


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    raw = "cl_" + secrets.token_urlsafe(32)
    return raw, hash_api_key(raw), raw[:12]


def env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def client_ip(request: Request) -> str:
    return request.client.host if request.client and request.client.host else "unknown"


class RateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self):
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, bucket: str, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if len(self._buckets) > 10_000:
                stale_keys = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
                for k in stale_keys:
                    self._buckets.pop(k, None)
            q = self._buckets[(bucket, key)]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "Too many requests. Please try again shortly.")
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = RateLimiter()
