"""微信身份映射：内部 user_id ↔ openid

令牌中只保存派生的 user_id，不把 openid 下发到客户端。
登录时把 openid 写入 Redis（30 天），内容安全接口需要真实 openid 时再取回；
Redis 不可用时退回进程内映射，保证单进程开发环境仍可工作。
"""
from __future__ import annotations

from app.core.redis import cache_get, cache_set

_TTL = 30 * 86400


def _key(user_id: str) -> str:
    return f"shiheng:openid:{user_id}"


async def remember_openid(user_id: str, openid: str) -> None:
    if user_id and openid:
        await cache_set(_key(user_id), openid, ttl=_TTL)


async def resolve_openid(user_id: str) -> str:
    if not user_id:
        return ""
    return await cache_get(_key(user_id)) or ""
