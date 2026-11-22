"""微信内容安全网关（统一封装 + 降级）

- 文本：本地规则 → msgSecCheck v2（openid/scene 已带）
- 媒体：mediaCheckAsync 异步提交，结果由 /api/v1/wechat/media-check-callback 回收
- 任何微信接口失败、未配置或超时，都降级为“仅本地规则”，不阻断正常用户
"""
from __future__ import annotations

import hashlib
import json
import time

import httpx

from app.common.logger import logger
from app.core.config import settings
from app.core.redis import cache_get, cache_set
from app.services import content_security, wechat_identity

MEDIA_TYPES = {"image": 2, "audio": 3}


async def check_text(text: str, user_id: str = "") -> dict:
    """统一文本安检入口；拿到真实 openid 才会调用微信接口。"""
    openid = await wechat_identity.resolve_openid(user_id) if user_id else ""
    result = await content_security.content_check(text, openid=openid)
    result["openid_bound"] = bool(openid)
    if result.get("degraded"):
        logger.info(f"内容安全降级：仅本地规则（openid={'有' if openid else '无'}）")
    return result


def verify_signature(token: str, timestamp: str, nonce: str, signature: str) -> bool:
    if not token:
        return True  # 未配置 Token 时放行并记录，避免开发环境完全不可用
    raw = "".join(sorted([token, timestamp, nonce]))
    return hashlib.sha1(raw.encode()).hexdigest() == signature


def _callback_url() -> str:
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/api/v1/wechat/media-check-callback" if base else ""


async def check_media_async(
    media_url: str, media_type: str, user_id: str = "", scene: int = 1
) -> dict:
    """提交异步媒体检测，返回 {submitted, degraded, trace_id}。"""
    kind = MEDIA_TYPES.get(media_type)
    if kind is None:
        return {"submitted": False, "degraded": True, "reason": "unsupported_media_type"}
    if not media_url.startswith(("http://", "https://")):
        return {"submitted": False, "degraded": True, "reason": "invalid_media_url"}
    openid = await wechat_identity.resolve_openid(user_id) if user_id else ""
    if not openid:
        return {"submitted": False, "degraded": True, "reason": "missing_openid"}

    token = await content_security.access_token()
    if not token:
        return {"submitted": False, "degraded": True, "reason": "wechat_not_configured"}

    url = f"https://api.weixin.qq.com/wxa/media_check_async?access_token={token}"
    payload = {
        "media_url": media_url,
        "media_type": kind,
        "version": 2,
        "scene": scene,
        "openid": openid,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json=payload)
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(f"mediaCheckAsync 降级: {exc}")
        return {"submitted": False, "degraded": True, "reason": "request_failed"}

    if data.get("errcode"):
        logger.warning(f"mediaCheckAsync 降级: {data.get('errcode')} {data.get('errmsg')}")
        return {"submitted": False, "degraded": True, "reason": "wechat_rejected"}

    trace_id = str(data.get("trace_id") or "")
    if trace_id:
        await cache_set(
            f"shiheng:media_check:{trace_id}",
            json.dumps({"status": "pending", "submitted_at": int(time.time())}),
            ttl=7 * 86400,
        )
    return {"submitted": True, "degraded": False, "trace_id": trace_id}


async def save_media_result(trace_id: str, payload: dict) -> None:
    if not trace_id:
        return
    await cache_set(
        f"shiheng:media_check:{trace_id}",
        json.dumps({"status": "done", "received_at": int(time.time()), **payload}, ensure_ascii=False),
        ttl=7 * 86400,
    )


async def get_media_result(trace_id: str) -> dict | None:
    raw = await cache_get(f"shiheng:media_check:{trace_id}")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None
