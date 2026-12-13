import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from uuid import UUID

import jwt
from fastapi import HTTPException

from .config import Settings


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    value = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000).hex()
    return f"pbkdf2_sha256${salt}${value}"


def password_valid(password: str, stored: str) -> bool:
    try:
        method, salt, _ = stored.split("$")
        return method == "pbkdf2_sha256" and hmac.compare_digest(password_hash(password, salt), stored)
    except (ValueError, TypeError):
        return False


class Auth:
    def __init__(self, settings: Settings, db=None):
        self.settings = settings
        self.db = db
        self.attempts: dict[str, deque] = defaultdict(deque)
        self.dummy_hash = password_hash(secrets.token_urlsafe(32))

    def login(self, username: str, password: str, client: str) -> dict:
        if self.settings.environment == "production":
            raise HTTPException(404, "本地账号登录仅用于开发，生产环境请由身份网关签发会话")
        attempts = self.attempts[client]
        while attempts and attempts[0] < time.monotonic() - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, "登录尝试过多，请稍后重试")
        attempts.append(time.monotonic())
        user = self.settings.auth_users.get(username, {})
        valid = password_valid(password, user.get("password_hash", self.dummy_hash))
        if not user or not valid:
            raise HTTPException(401, "用户名或密码错误")
        issued = int(time.time())
        session_claims = {}
        if self.db is not None:
            from datetime import timedelta

            from sqlalchemy import delete

            from .storage import LocalDeviceSession, now

            with self.db.session.begin() as session:
                session.execute(delete(LocalDeviceSession).where(LocalDeviceSession.refresh_until <= now()))
                device = LocalDeviceSession(user_id=user["user_id"],
                                            refresh_until=now() + timedelta(seconds=self.settings.token_expire_seconds))
                session.add(device)
                session.flush()
                session_claims = {"sid": device.id, "session_kind": "local"}
        token = jwt.encode(
            {
                **session_claims,
                "sub": user["user_id"],
                "iat": issued,
                "exp": issued + self.settings.token_expire_seconds,
                "iss": "bioradar-mobile",
                "aud": "bioradar-app",
            },
            self.settings.auth_secret,
            algorithm="HS256",
        )
        return {
            "token": token,
            "access_token": token,
            "token_type": "bearer",
            "expires_in": self.settings.token_expire_seconds,
            "user": {"user_id": user["user_id"], "name": username},
        }

    def claims(self, authorization: str | None) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "请先登录", headers={"WWW-Authenticate": "Bearer"})
        try:
            claims = jwt.decode(
                authorization[7:],
                self.settings.auth_secret,
                algorithms=["HS256"],
                audience="bioradar-app",
                issuer="bioradar-mobile",
                options={"require": ["sub", "exp", "iat", "iss", "aud"]},
            )
            subject = claims["sub"]
            if not isinstance(subject, str) or not 1 <= len(subject) <= 128:
                raise ValueError("Invalid subject")
            if claims.get("session_kind") == "local":
                from .storage import LocalDeviceSession, now

                if self.db is None or self.settings.environment == "production":
                    raise ValueError("Local login unavailable")
                with self.db.session() as session:
                    device = session.get(LocalDeviceSession, str(UUID(claims.get("sid", ""))))
                    if device is None or device.user_id != subject or device.refresh_until <= now():
                        raise ValueError("Local session expired or revoked")
            if claims.get("session_kind") == "campus":
                from .storage import CampusDeviceSession, now

                if self.db is None or not self.settings.campus_login_enabled:
                    raise ValueError("Campus sessions unavailable")
                session_id = str(UUID(claims.get("sid", "")))
                with self.db.session() as session:
                    state = session.get(CampusDeviceSession, session_id)
                    if (state is None or state.user_id != subject or state.access_id != claims.get("jti")
                            or state.refresh_until <= now()):
                        raise ValueError("Campus session expired or revoked")
            return claims
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(401, "会话无效或已过期") from exc

    def user(self, authorization: str | None) -> str:
        return self.claims(authorization)["sub"]
