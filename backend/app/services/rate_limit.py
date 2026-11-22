"""接口限流（Redis 固定窗口 + 进程内降级）"""
from __future__ import annotations

import hashlib
import time

from fastapi import HTTPException, Request

from app.core.redis import incr_window

_local: dict[str, tuple[int, float]] = {}


def _identity(request: Request) -> str:
    """优先按令牌区分用户，其次回退到来源 IP，避免共享出口误伤所有人。"""
    raw = request.headers.get("authorization") or ""
    if raw:
        return "token:" + hashlib.sha256(raw.encode()).hexdigest()[:16]
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    host = forwarded or (request.client.host if request.client else "unknown")
    return "ip:" + hashlib.sha256(host.encode()).hexdigest()[:16]


def _local_incr(key: str, window_seconds: int) -> tuple[int, int]:
    now = time.time()
    count, expire_at = _local.get(key, (0, now + window_seconds))
    if expire_at <= now:
        count, expire_at = 0, now + window_seconds
    count += 1
    _local[key] = (count, expire_at)
    if len(_local) > 4096:
        for k in [k for k, (_, exp) in _local.items() if exp <= now][:512]:
            _local.pop(k, None)
    return count, max(int(expire_at - now), 0)


def rate_limit(scope: str, limit: int, window_seconds: int = 60):
    """生成 FastAPI 依赖：超过 limit 时返回 429。"""

    async def _dep(request: Request) -> None:
        key = f"shiheng:rate:{scope}:{_identity(request)}"
        result = await incr_window(key, window_seconds)
        count, remaining = result if result is not None else _local_incr(key, window_seconds)
        if count > limit:
            raise HTTPException(
                status_code=429,
                detail="请求过于频繁，请稍后再试",
                headers={"Retry-After": str(max(remaining, 1))},
            )

    return _dep
