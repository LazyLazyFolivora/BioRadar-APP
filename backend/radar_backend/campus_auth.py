"""Exchange a school-verified portal session for a revocable BioRadar device session."""

import hashlib
import json
import re
import secrets
from uuid import UUID
from datetime import timedelta

import httpx
import jwt
from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from .faculty import can_view_faculty
from .navigation import HOME_COLUMNS
from .schemas import Envelope
from .storage import CampusDeviceSession, LocalDeviceSession, now

SCHOOL_IDENTITY = "https://i.cpu.edu.cn/sopplus/_web/customized/loginInfo.jsp"
SCHOOL_PARAMS = {"_p": "YXM9MiZ0PTUmZD05NyZwPTEmZj0yMiZtPU4m", "callback": "cpubrain"}
PORTAL_TOKEN = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
ACCESS_SECONDS = 900


class SchoolExchange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portal_token: SecretStr = Field(min_length=20, max_length=16384)


class DeviceRefresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: SecretStr = Field(min_length=30, max_length=100)


def capabilities(settings, effective):
    return {
        "reader_tools": True, "calendar_follows": True, "reader_actions": True, "generated_content": True, "async_jobs": True,
        "is_demo": effective.mcp_mode == "fixture" or effective.llm_mode == "fixture",
        "resumable_ask": bool(settings.app_service_token.get_secret_value()),
        "home_columns": HOME_COLUMNS, "hosted_topics": bool(settings.app_service_token.get_secret_value()),
    }


async def school_identity(token):
    if not PORTAL_TOKEN.fullmatch(token):
        raise HTTPException(401, "学校会话无效，请重新登录")
    try:
        async with httpx.AsyncClient(timeout=12, trust_env=False, follow_redirects=False) as client:
            async with client.stream("GET", SCHOOL_IDENTITY, params=SCHOOL_PARAMS,
                                     headers={"Cookie": "_sop_session_=" + token}) as response:
                if response.status_code >= 500 or response.status_code == 429:
                    raise HTTPException(503, "学校身份服务暂不可用")
                if response.status_code != 200:
                    raise HTTPException(401, "学校会话已失效，请重新登录")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > 65536:
                        raise HTTPException(502, "学校身份服务响应无法识别")
                    body.extend(chunk)
        wrapper = re.fullmatch(r"\s*cpubrain\((\{.*\})\);?\s*", body.decode("utf-8-sig"), re.S)
        payload = json.loads(wrapper[1]) if wrapper else {}
    except httpx.HTTPError as exc:
        raise HTTPException(503, "学校身份服务暂不可用") from exc
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(502, "学校身份服务响应无法识别") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or str(payload.get("result")) != "1":
        raise HTTPException(401, "学校未确认当前身份，请重新登录")
    subject, name, department = (data.get(key) for key in ("loginName", "userName", "userDept"))
    if not isinstance(subject, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", subject):
        raise HTTPException(401, "学校返回的账号无法识别")
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(401, "学校返回的账号无法识别")
    return {"user_id": "cpu:" + subject, "name": name.strip()[:80],
            "department": department.strip()[:120] if isinstance(department, str) else ""}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def profile(device):
    return {"user_id": device.user_id, "name": device.name, "department": device.department}


def issue(device, refresh, settings, effective, session):
    issued = int(now().timestamp())
    access = jwt.encode({
        "sub": device.user_id, "sid": device.id, "jti": device.access_id, "session_kind": "campus",
        "iat": issued, "exp": issued + ACCESS_SECONDS, "iss": "bioradar-mobile", "aud": "bioradar-app",
    }, settings.auth_secret, algorithm="HS256")
    return Envelope(data={
        "token": access, "access_token": access, "refresh_token": refresh,
        "expires_at": issued + ACCESS_SECONDS, "user": profile(device),
        "capabilities": {**capabilities(settings, effective), "faculty": can_view_faculty(session, settings, device)},
    })


def campus_router(db, config, auth):
    router = APIRouter(prefix="/api/v1/mobile")
    settings = config.settings

    def secure(request, response):
        response.headers["Cache-Control"] = "no-store"
        if not settings.campus_login_enabled:
            raise HTTPException(503, "校园登录暂未启用")
        if request.url.scheme != "https":
            raise HTTPException(400, "校园登录需要 HTTPS 服务地址")

    def exchange_device(identity):
        refresh = secrets.token_urlsafe(48)
        with db.session.begin() as session:
            session.execute(delete(CampusDeviceSession).where(CampusDeviceSession.refresh_until <= now()))
            effective = config.effective(db, session=session).settings
            device = CampusDeviceSession(**identity, refresh_hash=digest(refresh),
                                         access_id=secrets.token_urlsafe(24), refresh_until=now() + timedelta(days=30))
            session.add(device)
            session.flush()
            return issue(device, refresh, settings, effective, session)

    @router.post("/auth/school", response_model=Envelope[dict])
    async def exchange(body: SchoolExchange, request: Request, response: Response):
        secure(request, response)
        identity = await school_identity(body.portal_token.get_secret_value())
        return await run_in_threadpool(exchange_device, identity)

    @router.post("/auth/refresh", response_model=Envelope[dict])
    def refresh(body: DeviceRefresh, request: Request, response: Response):
        secure(request, response)
        with db.session.begin() as session:
            device = session.scalar(select(CampusDeviceSession).where(
                CampusDeviceSession.refresh_hash == digest(body.refresh_token.get_secret_value()),
                CampusDeviceSession.refresh_until > now(),
            ).with_for_update())
            if device is None:
                raise HTTPException(401, "本设备登录已过期，请重新登录")
            new_refresh = secrets.token_urlsafe(48)
            device.refresh_hash = digest(new_refresh)
            device.access_id = secrets.token_urlsafe(24)
            return issue(device, new_refresh, settings, config.effective(db, session=session).settings, session)

    @router.post("/auth/logout", response_model=Envelope[dict])
    def logout(body: DeviceRefresh, request: Request, response: Response):
        secure(request, response)
        with db.session.begin() as session:
            session.execute(delete(CampusDeviceSession).where(
                CampusDeviceSession.refresh_hash == digest(body.refresh_token.get_secret_value())
            ))
        return Envelope(data={"ok": True})

    def device_context(request, response, authorization):
        response.headers["Cache-Control"] = "no-store"
        claims = auth.claims(authorization)
        if claims.get("session_kind") == "local":
            return claims, LocalDeviceSession
        if claims.get("session_kind") == "campus":
            secure(request, response)
            return claims, CampusDeviceSession
        raise HTTPException(403, "请重新登录后管理设备")

    @router.get("/me/devices", response_model=Envelope[dict])
    def devices(request: Request, response: Response, authorization: str | None = Header(None)):
        claims, model = device_context(request, response, authorization)
        with db.session() as session:
            rows = session.scalars(select(model).where(
                model.user_id == claims["sub"], model.refresh_until > now()
            ).order_by(model.created_at.desc()))
            return Envelope(data={"items": [
                {"id": row.id, "current": row.id == claims["sid"], "created_at": row.created_at,
                 "expires_at": row.refresh_until} for row in rows
            ]})

    @router.post("/me/devices/{device_id}/revoke", response_model=Envelope[dict])
    def revoke_device(device_id: UUID, request: Request, response: Response, authorization: str | None = Header(None)):
        claims, model = device_context(request, response, authorization)
        if str(device_id) == claims["sid"]:
            raise HTTPException(403, "仅可下线其他登录设备")
        with db.session.begin() as session:
            session.execute(delete(model).where(model.user_id == claims["sub"], model.id == str(device_id)))
        return Envelope(data={"revoked": True})

    @router.post("/me/logout", response_model=Envelope[dict])
    def logout_current(request: Request, response: Response, authorization: str | None = Header(None)):
        claims, model = device_context(request, response, authorization)
        with db.session.begin() as session:
            session.execute(delete(model).where(model.user_id == claims["sub"], model.id == claims["sid"]))
        return Envelope(data={"revoked": True})

    @router.get("/me", response_model=Envelope[dict])
    def me(request: Request, response: Response, authorization: str | None = Header(None)):
        secure(request, response)
        claims = auth.claims(authorization)
        if claims.get("session_kind") != "campus":
            return Envelope(data={"user_id": claims["sub"]})
        with db.session() as session:
            device = session.get(CampusDeviceSession, claims["sid"])
            if device is None or device.access_id != claims["jti"]:
                raise HTTPException(401, "会话无效或已过期")
            return Envelope(data=profile(device))

    return router
