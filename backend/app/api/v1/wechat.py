"""微信开放能力回调（媒体安全检测）

- GET  /api/v1/wechat/media-check-callback  消息推送 URL 校验
- POST /api/v1/wechat/media-check-callback  mediaCheckAsync 异步结果回调
文档：https://developers.weixin.qq.com/miniprogram/dev/api-backend/open-api/sec-check/security.mediaCheckAsync.html
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.api.deps import current_user
from app.common.logger import logger
from app.core.config import settings
from app.services import security_gateway
from app.services.rate_limit import rate_limit

router = APIRouter(prefix="/wechat", tags=["微信"])


class MediaCheckRequest(BaseModel):
    media_url: str = Field(..., max_length=1000)
    media_type: Literal["image", "audio"] = "image"
    scene: int = Field(1, ge=1, le=2)


@router.post("/media-check", dependencies=[Depends(rate_limit("media-check", 20, 60))])
async def submit_media_check(
    payload: MediaCheckRequest,
    user_id: str = Depends(current_user),
):
    """提交图片/音频异步安检；未配置微信或失败时明确返回降级状态。"""
    return await security_gateway.check_media_async(
        payload.media_url, payload.media_type, user_id=user_id, scene=payload.scene
    )



@router.get("/media-check-callback")
async def verify_callback(
    signature: str = Query(""),
    timestamp: str = Query(""),
    nonce: str = Query(""),
    echostr: str = Query(""),
):
    """微信配置消息推送地址时的校验请求。"""
    if not security_gateway.verify_signature(
        settings.wechat_msg_token, timestamp, nonce, signature
    ):
        return PlainTextResponse("invalid signature", status_code=403)
    return PlainTextResponse(echostr or "success")


@router.post("/media-check-callback")
async def media_check_callback(
    request: Request,
    signature: str = Query(""),
    timestamp: str = Query(""),
    nonce: str = Query(""),
):
    """接收异步检测结果；微信要求 5 秒内返回 success。"""
    if not security_gateway.verify_signature(
        settings.wechat_msg_token, timestamp, nonce, signature
    ):
        return PlainTextResponse("invalid signature", status_code=403)

    body = await request.body()
    try:
        root = ET.fromstring(body.decode("utf-8", errors="ignore"))
    except ET.ParseError:
        logger.warning("mediaCheck 回调 XML 解析失败")
        return PlainTextResponse("success")

    fields = {child.tag: (child.text or "") for child in root}
    if fields.get("Event") != "wxa_media_check":
        return PlainTextResponse("success")

    payload = {
        "trace_id": fields.get("trace_id", ""),
        "suggest": fields.get("suggest", ""),
        "label": fields.get("label", ""),
        "errcode": fields.get("errcode", ""),
        "errmsg": fields.get("errmsg", ""),
        "result": fields.get("result", ""),
    }
    await security_gateway.save_media_result(payload["trace_id"], payload)
    logger.info(
        f"mediaCheck 回调 trace_id={payload['trace_id']} suggest={payload['suggest']}"
    )
    return PlainTextResponse("success")


@router.get("/media-check-result/{trace_id}")
async def media_check_result(trace_id: str):
    """供后台或排查使用：返回缓存的异步检测结果。"""
    data = await security_gateway.get_media_result(trace_id)
    return {"trace_id": trace_id, "result": data}
