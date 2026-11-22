"""登录令牌与用户身份（U-P1 / U-04）

- 配好 wechat_appid/secret 时，用 wx.login 的 code 换 openid，再由 openid 派生稳定 user_id。
- 未配置微信时走开发模式，统一回退到 local，保证本机演示数据不丢。
- 令牌用 HMAC-SHA256 自签，不引入额外依赖；过期时间取 settings.jwt_expire_days。
"""
import base64
import hashlib
import hmac
import json
import time

from app.core.config import settings


class WechatLoginRejected(ValueError):
    """微信登录 code 无效或过期。"""


class WechatServiceError(RuntimeError):
    """微信换码服务不可用或响应异常。"""


def _sign(body: str) -> str:
    return hmac.new(
        settings.jwt_secret_key.encode(), body.encode(), hashlib.sha256
    ).hexdigest()[:32]


def issue_token(user_id: str) -> str:
    payload = {"uid": user_id, "exp": int(time.time()) + settings.jwt_expire_days * 86400}
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode().rstrip("=")
    return f"{body}.{_sign(body)}"


def verify_token(token: str) -> str | None:
    if not token or len(token) > 4096:
        return None
    try:
        body, sig = token.split(".", 1)
        if not hmac.compare_digest(sig, _sign(body)):
            return None
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.b64decode(padded, altchars=b"-_", validate=True).decode())
    except (ValueError, TypeError, UnicodeError):
        return None
    if not isinstance(payload, dict):
        return None
    expiry, user_id = payload.get("exp"), payload.get("uid")
    if type(expiry) is not int or expiry <= int(time.time()):
        return None
    if not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 64:
        return None
    return user_id


def user_id_from_openid(openid: str) -> str:
    return "wx_" + hashlib.sha256(openid.encode()).hexdigest()[:16]


def parse_bearer(raw: str | None) -> str | None:
    if not raw:
        return None
    parts = raw.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return verify_token(parts[1])


async def exchange_code(code: str) -> str | None:
    """code2session：配置微信后，换码失败必须显式报错，不能退回共享身份。"""
    if not is_wechat_ready():
        return None
    if not code.strip():
        raise WechatLoginRejected("missing code")
    import httpx

    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(
                "https://api.weixin.qq.com/sns/jscode2session",
                params={
                    "appid": settings.wechat_appid,
                    "secret": settings.wechat_secret,
                    "js_code": code,
                    "grant_type": "authorization_code",
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise WechatServiceError("wechat exchange unavailable") from exc
    if not isinstance(data, dict):
        raise WechatServiceError("invalid wechat response")
    if data.get("errcode") in (40029, 40163, 40226):
        raise WechatLoginRejected("invalid or expired code")
    if data.get("errcode"):
        raise WechatServiceError("wechat exchange rejected")
    openid = data.get("openid")
    if not isinstance(openid, str) or not openid.strip():
        raise WechatServiceError("missing openid")
    return openid


def is_wechat_ready() -> bool:
    return bool(settings.wechat_appid and settings.wechat_secret)
