"""API 共用身份依赖。"""
from fastapi import Header, HTTPException

from app.services import auth
from app.services.profile import DEFAULT_USER


async def current_user(authorization: str | None = Header(default=None)) -> str:
    # 只有缺少请求头且未启用微信时才允许共享开发身份；坏令牌绝不能降级。
    if authorization is None and not auth.is_wechat_ready():
        return DEFAULT_USER
    user_id = auth.parse_bearer(authorization)
    if not user_id or (user_id == DEFAULT_USER and auth.is_wechat_ready()):
        raise HTTPException(
            status_code=401,
            detail="登录凭证缺失、无效或已过期，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id
