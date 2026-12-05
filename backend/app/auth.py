"""First-party database-backed cookie session authentication, Argon2id hashing, and CSRF utilities."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Response
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.db.database import (
    AuthRateLimitRow,
    ProfileRow,
    SessionRow,
    UserRow,
    _as_utc,
    _session,
)
from app.engines.routine_planner import default_mumbai_family
from app.schemas import HouseholdProfile

# Argon2id password hasher (maintained argon2-cffi library)
_PASSWORD_HASHER = PasswordHasher()
# Dummy hash evaluated on unknown-email login attempts to reduce timing side-channels
_DUMMY_ARGON2_HASH = _PASSWORD_HASHER.hash("vayumitra-dummy-timing-constant-password")

AUTH_WINDOW_SECONDS = 900  # 15-minute sliding/temporary abuse window


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify(password: str) -> None:
    verify_password(_DUMMY_ARGON2_HASH, password)


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def is_cookie_secure(settings: Settings) -> bool:
    if settings.session_cookie_secure is not None:
        return bool(settings.session_cookie_secure)
    return settings.app_env.strip().lower() == "production"


def set_session_cookie(response: Response, raw_token: str, settings: Settings) -> None:
    max_age = max(60, int(settings.session_lifetime_days) * 86400)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=max_age,
        expires=max_age,
        path="/",
        httponly=True,
        secure=is_cookie_secure(settings),
        samesite=settings.session_cookie_samesite,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=is_cookie_secure(settings),
        samesite=settings.session_cookie_samesite,
    )


def _hash_rate_bucket(prefix: str, key_material: str) -> str:
    digest = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:48]
    return f"{prefix}:{digest}"


def check_auth_rate_limit(bucket_key: str, max_attempts: int, window_seconds: int = AUTH_WINDOW_SECONDS) -> Tuple[bool, int]:
    """Read-only check whether a temporary abuse bucket is currently blocked."""
    now = utc_now()
    with _session() as db:
        row = db.get(AuthRateLimitRow, bucket_key)
        if not row:
            return True, 0
        blocked_until = _as_utc(row.blocked_until)
        if blocked_until is not None and blocked_until > now:
            retry_after = max(1, int((blocked_until - now).total_seconds()))
            return False, retry_after
        window_start = _as_utc(row.window_started_at)
        if window_start is None or (now - window_start).total_seconds() >= window_seconds:
            return True, 0
        if row.attempt_count >= max_attempts:
            retry_after = max(1, int(window_seconds - (now - window_start).total_seconds()))
            return False, retry_after
        return True, 0


def record_auth_attempt(bucket_key: str, max_attempts: int, window_seconds: int = AUTH_WINDOW_SECONDS) -> None:
    """Increment attempt counter and apply temporary window block if limit reached."""
    now = utc_now()
    with _session() as db:
        row = db.get(AuthRateLimitRow, bucket_key)
        if not row:
            count = 1
            blocked = (now + timedelta(seconds=window_seconds)) if count >= max_attempts else None
            db.add(
                AuthRateLimitRow(
                    bucket_key=bucket_key,
                    window_started_at=now,
                    attempt_count=count,
                    blocked_until=blocked,
                )
            )
        else:
            window_start = _as_utc(row.window_started_at)
            if window_start is None or (now - window_start).total_seconds() >= window_seconds:
                row.window_started_at = now
                row.attempt_count = 1
                row.blocked_until = (now + timedelta(seconds=window_seconds)) if max_attempts <= 1 else None
            else:
                row.attempt_count = int(row.attempt_count or 0) + 1
                if row.attempt_count >= max_attempts:
                    row.blocked_until = now + timedelta(seconds=window_seconds)
        db.commit()


def clear_auth_attempt(bucket_key: str) -> None:
    with _session() as db:
        row = db.get(AuthRateLimitRow, bucket_key)
        if row:
            db.delete(row)
            db.commit()


def login_rate_buckets(ip: str, email: str) -> Tuple[str, str]:
    norm_email = normalize_email(email)
    return (
        _hash_rate_bucket("login_ip", ip),
        _hash_rate_bucket("login_ip_email", f"{ip}|{norm_email}"),
    )


def register_rate_bucket(ip: str) -> str:
    return _hash_rate_bucket("register_ip", ip)


def google_auth_rate_bucket(ip: str) -> str:
    return _hash_rate_bucket("google_auth_ip", ip)


def create_user_account(
    email: str,
    password: str,
    display_name: Optional[str] = None,
) -> Optional[Tuple[UserRow, HouseholdProfile]]:
    """Create user with Argon2id hash and initial owned HouseholdProfile. Returns None on duplicate email."""
    norm_email = normalize_email(email)
    user_id = str(uuid.uuid4())
    now = utc_now()
    pw_hash = hash_password(password)
    effective_display = (display_name or "").strip() or norm_email.split("@", 1)[0]

    initial_profile = default_mumbai_family().model_copy(update={"profile_id": user_id})

    with _session() as db:
        existing = db.query(UserRow).filter(UserRow.email == norm_email).first()
        if existing is not None:
            return None

        user = UserRow(
            id=user_id,
            email=norm_email,
            password_hash=pw_hash,
            display_name=effective_display,
            auth_provider="local",
            google_sub=None,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        profile_row = ProfileRow(
            profile_id=user_id,
            owner_user_id=user_id,
            payload_json=initial_profile.model_dump_json(),
        )
        db.add(user)
        db.flush()
        db.add(profile_row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        db.refresh(user)
        return user, initial_profile


def authenticate_user_credentials(email: str, password: str) -> Tuple[Optional[UserRow], str]:
    """Verify email/password via Argon2id. Returns (user, reason) without leaking account existence."""
    norm_email = normalize_email(email)
    with _session() as db:
        user = db.query(UserRow).filter(UserRow.email == norm_email).first()
        if not user:
            dummy_verify(password)
            return None, "invalid_credentials"

        if not user.password_hash or user.password_hash.startswith("!"):
            dummy_verify(password)
            return None, "invalid_credentials"

        if not verify_password(user.password_hash, password):
            return None, "invalid_credentials"

        if not bool(user.is_active):
            return None, "inactive_account"

        # Upgrade hash transparently if argon2-cffi parameters evolved
        if _PASSWORD_HASHER.check_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
            user.updated_at = utc_now()
            db.commit()

        db.refresh(user)
        return user, "ok"


def verify_google_id_token(credential: str, expected_client_id: str) -> Dict[str, str]:
    """Cryptographically verify a Google Identity Services ID token and require a verified email."""
    cleaned_client_id = (expected_client_id or "").strip()
    if not cleaned_client_id:
        raise ValueError("Google Sign-In is not configured.")

    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    idinfo = google_id_token.verify_oauth2_token(
        credential.strip(),
        google_requests.Request(),
        cleaned_client_id,
    )
    issuer = (idinfo.get("iss") or "").strip()
    if issuer not in ("accounts.google.com", "https://accounts.google.com"):
        raise ValueError("Invalid Google token issuer.")
    if idinfo.get("email_verified") is not True:
        raise ValueError("Google account email is not verified.")

    google_sub = str(idinfo.get("sub") or "").strip()
    email = normalize_email(str(idinfo.get("email") or ""))
    if not google_sub or not email or "@" not in email:
        raise ValueError("Google token is missing required identity claims.")

    display_name = str(idinfo.get("name") or "").strip()[:120]
    return {
        "sub": google_sub,
        "email": email,
        "display_name": display_name,
    }


def authenticate_or_create_google_user(
    google_sub: str,
    email: str,
    display_name: str = "",
) -> Tuple[Optional[UserRow], str]:
    """Authenticate an existing Google user by `google_sub` or provision a new Google-linked account."""
    norm_email = normalize_email(email)
    sub_cleaned = google_sub.strip()
    effective_display = (display_name or "").strip()[:120] or norm_email.split("@", 1)[0]
    now = utc_now()

    with _session() as db:
        user = db.query(UserRow).filter(UserRow.google_sub == sub_cleaned).first()
        if user is not None:
            if not bool(user.is_active):
                return None, "inactive_account"
            changed = False
            if norm_email and user.email != norm_email:
                collision = db.query(UserRow).filter(UserRow.email == norm_email, UserRow.id != user.id).first()
                if collision is None:
                    user.email = norm_email
                    changed = True
            if effective_display and not user.display_name:
                user.display_name = effective_display
                changed = True
            if changed:
                user.updated_at = now
                db.commit()
                db.refresh(user)
            return user, "ok"

        # Prevent account takeover / pre-hijacking of unverified local password accounts
        existing_email_user = db.query(UserRow).filter(UserRow.email == norm_email).first()
        if existing_email_user is not None:
            return None, "email_conflict_local"

        user_id = str(uuid.uuid4())
        initial_profile = default_mumbai_family().model_copy(update={"profile_id": user_id})
        new_user = UserRow(
            id=user_id,
            email=norm_email,
            password_hash="!google-oauth-only",
            display_name=effective_display,
            auth_provider="google",
            google_sub=sub_cleaned,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        profile_row = ProfileRow(
            profile_id=user_id,
            owner_user_id=user_id,
            payload_json=initial_profile.model_dump_json(),
        )
        db.add(new_user)
        db.flush()
        db.add(profile_row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            retry_user = db.query(UserRow).filter(UserRow.google_sub == sub_cleaned).first()
            if retry_user is not None and bool(retry_user.is_active):
                return retry_user, "ok"
            return None, "email_conflict_local"
        db.refresh(new_user)
        return new_user, "ok"


def create_user_session(
    user_id: str,
    lifetime_days: int = 7,
    rotate_from_raw_token: Optional[str] = None,
) -> Tuple[str, SessionRow]:
    """Create a fresh opaque session + CSRF token, storing only SHA-256 token hash in DB."""
    now = utc_now()
    expires_at = now + timedelta(days=max(1, int(lifetime_days)))
    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    csrf_token = generate_csrf_token()
    session_id = str(uuid.uuid4())

    with _session() as db:
        if rotate_from_raw_token:
            old_hash = hash_session_token(rotate_from_raw_token)
            old_row = db.query(SessionRow).filter(SessionRow.token_hash == old_hash).first()
            if old_row and old_row.revoked_at is None:
                old_row.revoked_at = now

        row = SessionRow(
            id=session_id,
            user_id=user_id,
            token_hash=token_hash,
            csrf_token=csrf_token,
            created_at=now,
            expires_at=expires_at,
            revoked_at=None,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return raw_token, row


def validate_session_token(raw_token: Optional[str]) -> Optional[Dict[str, object]]:
    """Validate cookie token hash against active non-expired, non-revoked session and active user."""
    if not raw_token or not isinstance(raw_token, str):
        return None
    token_cleaned = raw_token.strip()
    if not token_cleaned:
        return None

    token_hash = hash_session_token(token_cleaned)
    now = utc_now()
    with _session() as db:
        sess = db.query(SessionRow).filter(SessionRow.token_hash == token_hash).first()
        if not sess:
            return None
        if sess.revoked_at is not None:
            return None
        exp = _as_utc(sess.expires_at)
        if exp is None or exp <= now:
            return None
        user = db.get(UserRow, sess.user_id)
        if not user or not bool(user.is_active):
            return None
        return {
            "user_id": user.id,
            "email": user.email,
            "display_name": user.display_name or user.email,
            "is_active": bool(user.is_active),
            "created_at": _as_utc(user.created_at).isoformat() if user.created_at else None,
            "session_id": sess.id,
            "csrf_token": sess.csrf_token,
        }


def revoke_session_by_id(session_id: str) -> None:
    if not session_id:
        return
    with _session() as db:
        row = db.get(SessionRow, session_id)
        if row and row.revoked_at is None:
            row.revoked_at = utc_now()
            db.commit()


def ensure_user_profile(user_id: str) -> HouseholdProfile:
    """Return user's owned HouseholdProfile, creating a clean initial row only if absent."""
    with _session() as db:
        row = db.get(ProfileRow, user_id)
        if row:
            if row.owner_user_id != user_id:
                raise PermissionError("Profile ownership mismatch.")
            return HouseholdProfile.model_validate_json(row.payload_json)

        initial = default_mumbai_family().model_copy(update={"profile_id": user_id})
        db.add(
            ProfileRow(
                profile_id=user_id,
                owner_user_id=user_id,
                payload_json=initial.model_dump_json(),
            )
        )
        db.commit()
        return initial


def verify_csrf_header(expected_csrf: str, presented_csrf: Optional[str]) -> bool:
    if not expected_csrf or not presented_csrf:
        return False
    return hmac.compare_digest(expected_csrf.encode("utf-8"), presented_csrf.strip().encode("utf-8"))
