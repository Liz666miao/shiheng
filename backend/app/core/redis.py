"""Redis 客户端（可选）

- 配置了 REDIS_HOST 时使用 redis.asyncio，用于缓存、限流与微信身份映射。
- 未配置、未安装或连接失败时返回 None，由调用方降级到进程内实现，不影响主流程。
"""
from __future__ import annotations

import time
from typing import Any

from app.common.logger import logger
from app.core.config import settings

_client: Any = None
_unavailable = False

# 进程内降级存储：key -> (value, expire_at)
_local: dict[str, tuple[str, float]] = {}


def get_redis():
    """返回可用的异步 Redis 客户端；不可用时返回 None。"""
    global _client, _unavailable
    if _client is not None:
        return _client
    if _unavailable or not settings.redis_host:
        return None
    try:
        from redis.asyncio import Redis
    except ImportError:
        _unavailable = True
        logger.warning("未安装 redis 客户端，缓存与限流降级为进程内实现")
        return None
    _client = Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=settings.redis_password or None,
        decode_responses=True,
        socket_connect_timeout=1.0,
        socket_timeout=1.0,
    )
    return _client


def _local_get(key: str) -> str | None:
    item = _local.get(key)
    if not item:
        return None
    value, expire_at = item
    if expire_at and expire_at <= time.time():
        _local.pop(key, None)
        return None
    return value


def _local_set(key: str, value: str, ttl: int) -> None:
    if len(_local) > 2048:
        now = time.time()
        for k in [k for k, (_, exp) in _local.items() if exp and exp <= now][:256]:
            _local.pop(k, None)
    _local[key] = (value, time.time() + ttl if ttl > 0 else 0.0)


async def cache_get(key: str) -> str | None:
    client = get_redis()
    if client is not None:
        try:
            return await client.get(key)
        except Exception as exc:  # noqa: BLE001 - 缓存失败必须降级
            logger.warning(f"Redis 读取失败，降级进程内缓存: {exc}")
    return _local_get(key)


async def cache_set(key: str, value: str, ttl: int = 300) -> None:
    client = get_redis()
    if client is not None:
        try:
            await client.set(key, value, ex=ttl if ttl > 0 else None)
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Redis 写入失败，降级进程内缓存: {exc}")
    _local_set(key, value, ttl)


async def incr_window(key: str, window_seconds: int) -> tuple[int, int] | None:
    """固定窗口计数，返回 (当前次数, 剩余秒数)；Redis 不可用时返回 None。"""
    client = get_redis()
    if client is None:
        return None
    try:
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window_seconds)
        ttl = await client.ttl(key)
        return int(count), max(int(ttl), 0)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Redis 限流不可用，降级进程内实现: {exc}")
        return None


async def close_redis() -> None:
    global _client
    if _client is not None:
        try:
            await _client.aclose()
        except Exception:  # noqa: BLE001
            pass
        _client = None
