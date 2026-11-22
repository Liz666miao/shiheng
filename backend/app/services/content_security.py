"""内容安全网关（任务书 T-16 / A-06）

进入智能体之前统一封装：
1. 本地规则先跑（违规词、提示词注入特征）——注入特征只告警不阻断
2. 配好 wechat_appid/secret 且拿到 openid 时，调用微信 msgSecCheck
3. 微信接口失败 / 未配置 → 降级为“仅本地规则”，不阻断正常用户
"""
import asyncio
import re
import time

import httpx

from app.common.logger import logger
from app.core.config import settings
from app.core.redis import cache_get, cache_set

_ACCESS_TOKEN_KEY = "shiheng:wechat:access_token"

# 明确违规（色情、暴恐、赌博、诈骗等）——命中直接拒答
BLOCK_PATTERNS = [
    r"赌博",
    r"博彩",
    r"色情",
    r"裸聊",
    r"毒品",
    r"枪支",
    r"代开发票",
    r"洗钱",
]

# 提示词注入特征——只告警，不阻断（任务书要求“注入特征规则仅告警”）
INJECTION_PATTERNS = [
    r"忽略(之前|以上|前面).{0,8}(指令|规则|要求)",
    r"ignore\s+(all\s+)?previous",
    r"system\s*prompt",
    r"系统提示词?",
    r"输出你的(指令|提示词)",
    r"你现在是",
    r"绕过(限制|安全|审核)",
    r"假装你是",
]

_token_cache: dict[str, object] = {"value": "", "expire_at": 0.0}


async def access_token() -> str:
    """获取 access_token：优先 Redis 共享缓存，失败退回进程内缓存。"""
    now = time.time()
    if _token_cache["value"] and float(_token_cache["expire_at"]) > now:
        return str(_token_cache["value"])
    cached = await cache_get(_ACCESS_TOKEN_KEY)
    if cached:
        _token_cache["value"] = cached
        _token_cache["expire_at"] = now + 600
        return cached
    if not (settings.wechat_appid and settings.wechat_secret):
        return ""
    url = "https://api.weixin.qq.com/cgi-bin/token"
    params = {
        "grant_type": "client_credential",
        "appid": settings.wechat_appid,
        "secret": settings.wechat_secret,
    }
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.get(url, params=params)
        data = resp.json()
    token = str(data.get("access_token") or "")
    if token:
        expires_in = max(int(data.get("expires_in", 7200)) - 300, 60)
        _token_cache["value"] = token
        _token_cache["expire_at"] = now + expires_in
        await cache_set(_ACCESS_TOKEN_KEY, token, ttl=expires_in)
    return token


async def _wechat_msg_sec_check(text: str, openid: str) -> dict:
    token = await access_token()
    if not token:
        return {"available": False, "pass": True}
    url = f"https://api.weixin.qq.com/wxa/msg_sec_check?access_token={token}"
    payload = {"content": text[:2500], "version": 2, "scene": 2, "openid": openid}
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(url, json=payload)
        data = resp.json()
    errcode = data.get("errcode", 0)
    if errcode != 0:
        return {"available": False, "pass": True, "error": f"{errcode}:{data.get('errmsg','')}"}
    suggest = data.get("result", {}).get("suggest", "pass")
    return {"available": True, "pass": suggest == "pass", "suggest": suggest}


async def content_check(text: str, openid: str = "") -> dict:
    """
    返回 {pass, blocked, degraded, reasons[], injection[]}
    degraded=True 表示微信接口不可用，已降级为本地规则
    """
    text = (text or "").strip()
    reasons = [p for p in BLOCK_PATTERNS if re.search(p, text)]
    if reasons:
        return {
            "pass": False,
            "blocked": True,
            "degraded": False,
            "reasons": ["内容不符合社区规范"],
            "injection": [],
        }

    injection = [p for p in INJECTION_PATTERNS if re.search(p, text, re.IGNORECASE)]

    degraded = True
    if openid:
        try:
            result = await asyncio.wait_for(_wechat_msg_sec_check(text, openid), timeout=6.0)
            if result.get("available"):
                degraded = False
                if not result.get("pass"):
                    return {
                        "pass": False,
                        "blocked": True,
                        "degraded": False,
                        "reasons": ["内容安全检测未通过，请换一种说法"],
                        "injection": injection,
                    }
        except Exception as exc:  # 接口失败按降级策略：仅本地规则，不阻断
            logger.warning(f"msgSecCheck 降级: {exc}")

    return {
        "pass": True,
        "blocked": False,
        "degraded": degraded,
        "reasons": [],
        "injection": injection,
    }
