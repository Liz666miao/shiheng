"""推荐接口"""
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import generate
from app.agents.recipe_agent import run_recipe_agent
from app.api.deps import current_user
from app.db.database import get_db
from app.schemas.recipe import ChatRequest, ChatResponse, RecommendRequest, RecipeBrief
from app.services.profile import compute_targets, get_profile, profile_tags
from app.services.rate_limit import rate_limit
from app.services.recipe import recommend_recipes, recipe_nutrition, recipe_to_brief
from app.external.llm import doubao

router = APIRouter(prefix="/recommend", tags=["推荐"])


@router.post("", response_model=list[RecipeBrief])
async def recommend(
    req: RecommendRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """结构化条件推荐（规则召回 + 可选 LLM 推荐理由）"""
    profile = await get_profile(db, user_id)
    tags = profile_tags(profile)
    if not req.max_minutes and profile.max_minutes:
        req = req.model_copy(update={"max_minutes": profile.max_minutes})
    recipes = await recommend_recipes(
        req, db, tags=tags, targets=compute_targets(profile), user_id=user_id
    )
    nutrition = [recipe_nutrition(r) for r in recipes]

    reasons = {}
    if req.use_llm and doubao.available:
        reasons = await generate.generate_reasons([
            {"recipe_id": r.id, "name": r.name, "minutes": r.minutes, "nutrition": n}
            for r, n in list(zip(recipes, nutrition))[:3]
        ], req.model_dump())

    result = []
    for recipe, nutrients in zip(recipes, nutrition):
        reason = reasons.get(str(recipe.id))
        updates = {}
        if reason:
            updates = {"description": " ".join(reason["reasons"]),
                       "reason_source": reason["source"], "ai_generated": reason["source"] == "model"}
        result.append(recipe_to_brief(recipe, nutrients).model_copy(update=updates))
    return result


@router.post("/stream")
async def recommend_stream(
    req: RecommendRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
    _: None = Depends(rate_limit("recommend-stream", 30, 60)),
):
    """流式推荐（NDJSON）：先返回菜谱结果，再逐条补上推荐理由。

    小程序端使用 Taro.request(enableChunked)+onChunkReceived 接收，
    避免微信小程序不支持 EventSource 的问题。
    """
    profile = await get_profile(db, user_id)
    tags = profile_tags(profile)
    if not req.max_minutes and profile.max_minutes:
        req = req.model_copy(update={"max_minutes": profile.max_minutes})
    recipes = await recommend_recipes(
        req, db, tags=tags, targets=compute_targets(profile), user_id=user_id
    )
    nutrition = [recipe_nutrition(r) for r in recipes]
    briefs = [recipe_to_brief(r, n) for r, n in zip(recipes, nutrition)]
    items = [
        {"recipe_id": r.id, "name": r.name, "minutes": r.minutes, "nutrition": n}
        for r, n in list(zip(recipes, nutrition))[:3]
    ]

    async def event_stream():
        first = [b.model_dump() for b in briefs]
        yield json.dumps({"event": "recipes", "data": first}, ensure_ascii=False, default=str) + "\n"
        if req.use_llm:
            for item in items:
                # 逐条生成，前端收到一条就刷新一条理由；模型不可用时回退模板理由
                reasons = await generate.generate_reasons([item], req.model_dump())
                reason = reasons.get(str(item["recipe_id"]))
                if not reason:
                    continue
                yield json.dumps(
                    {
                        "event": "reason",
                        "recipe_id": item["recipe_id"],
                        "description": " ".join(reason["reasons"]),
                        "reason_source": reason["source"],
                        "ai_generated": reason["source"] == "model",
                    },
                    ensure_ascii=False,
                    default=str,
                ) + "\n"
        yield json.dumps({"event": "done"}) + "\n"

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat", response_model=ChatResponse)
async def recommend_chat(
    req: ChatRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """自然语言推荐（LangGraph 智能体：需求解析 → 规则召回 → 组织回复）"""
    result = await run_recipe_agent(
        message=req.message,
        history=[m.model_dump() for m in req.history],
        conditions=req.conditions,
        session=db,
        user_id=user_id,
    )
    return ChatResponse(**result)
