import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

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
    def __init__(self, settings: Settings):
        self.settings = settings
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
        token = jwt.encode(
            {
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

    def user(self, authorization: str | None) -> str:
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
            return subject
        except (jwt.PyJWTError, ValueError) as exc:
            raise HTTPException(401, "会话无效或已过期") from exc
