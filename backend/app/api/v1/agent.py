"""智能体对话接口（U-P2 / U-P7 / W5）

POST /chat        一轮对话（可能返回中断卡片）
POST /chat/stream 一轮对话的 NDJSON 流式版本（进度、工具提示、回复分段）
POST /chat/resume 卡片选择后继续
GET  /sessions    会话列表
"""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.orchestrator import (
    list_sessions,
    precheck_session,
    resume_agent,
    run_agent,
    run_agent_stream,
)
from app.agents.errors import ConfirmationError, PendingConfirmationError
from app.api.deps import current_user
from app.schemas.agent import AgentChatRequest, AgentChatResponse, ResumeRequest
from app.services.rate_limit import rate_limit

router = APIRouter(tags=["智能体"])


@router.post(
    "/chat/stream",
    dependencies=[Depends(rate_limit("agent-chat", 30, 60))],
)
async def chat_stream(payload: AgentChatRequest, user_id: str = Depends(current_user)):
    """NDJSON 事件：status / tool / delta / result / error。"""
    session_id = payload.session_id or uuid.uuid4().hex
    try:
        # 先校验归属与待确认状态，保证鉴权失败返回真实 HTTP 状态码。
        await precheck_session(session_id, user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="无权访问此会话") from exc
    except PendingConfirmationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    async def events():
        async for event, data in run_agent_stream(
            message=payload.message,
            session_id=session_id,
            history=payload.history,
            conditions=payload.conditions,
            user_id=user_id,
        ):
            yield json.dumps(
                {"event": event, "data": data}, ensure_ascii=False, default=str
            ) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/chat",
    response_model=AgentChatResponse,
    dependencies=[Depends(rate_limit("agent-chat", 30, 60))],
)
async def chat(payload: AgentChatRequest, user_id: str = Depends(current_user)):
    session_id = payload.session_id or uuid.uuid4().hex
    try:
        result = await run_agent(
            message=payload.message,
            session_id=session_id,
            history=payload.history,
            conditions=payload.conditions,
            user_id=user_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="无权访问此会话") from exc
    except PendingConfirmationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return AgentChatResponse(**result)


@router.post("/chat/resume", response_model=AgentChatResponse)
async def chat_resume(payload: ResumeRequest, user_id: str = Depends(current_user)):
    try:
        result = await resume_agent(payload.session_id, payload.answer, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="无权访问此会话") from exc
    except ConfirmationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        # 仅把明确的无待恢复状态转成冲突，程序错误不能伪装成会话过期。
        if str(exc) != "no pending interrupt":
            raise
        raise HTTPException(
            status_code=409,
            detail="会话状态已失效，请重新描述需求",
        ) from exc
    return AgentChatResponse(**result)


@router.get("/sessions")
async def sessions(user_id: str = Depends(current_user)):
    return {"sessions": await list_sessions(user_id)}
