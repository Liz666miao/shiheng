"""登录接口（U-P1）

POST /auth/wx-login  wx.login 的 code 换自有令牌；未配置微信时为开发模式。
GET  /auth/me        校验令牌并返回当前用户。
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user
from app.services import auth, wechat_identity
from app.services.profile import DEFAULT_USER
from app.services.rate_limit import rate_limit

router = APIRouter(prefix="/auth", tags=["登录"])


class WxLoginRequest(BaseModel):
    code: str = Field("", max_length=512)


class LoginResponse(BaseModel):
    token: str
    user_id: str
    mode: str
    notice: str


@router.post(
    "/wx-login",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limit("wx-login", 60, 60))],
)
async def wx_login(payload: WxLoginRequest):
    if auth.is_wechat_ready():
        if not payload.code.strip():
            raise HTTPException(status_code=401, detail="缺少微信登录 code，请重新登录")
        try:
            openid = await auth.exchange_code(payload.code.strip())
        except auth.WechatLoginRejected as exc:
            raise HTTPException(status_code=401, detail="微信登录 code 无效或已过期，请重新登录") from exc
        except auth.WechatServiceError as exc:
            raise HTTPException(status_code=502, detail="微信登录服务暂不可用，请稍后重试") from exc
        if not openid:
            raise HTTPException(status_code=502, detail="微信登录服务未返回有效身份，请稍后重试")
        user_id = auth.user_id_from_openid(openid)
        # 内容安全接口需要真实 openid；令牌只下发派生 user_id
        await wechat_identity.remember_openid(user_id, openid)
        mode = "wx"
        notice = "已绑定微信身份，数据按账号隔离。"
    else:
        user_id = DEFAULT_USER
        mode = "dev"
        notice = "当前为开发模式（未配置微信 AppID/Secret），数据保存在本机。"
    return LoginResponse(
        token=auth.issue_token(user_id),
        user_id=user_id,
        mode=mode,
        notice=notice,
    )


@router.get("/me")
async def me(user_id: str = Depends(current_user)):
    return {"user_id": user_id, "wechat_ready": auth.is_wechat_ready()}
