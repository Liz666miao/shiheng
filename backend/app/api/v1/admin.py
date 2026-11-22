"""管理后台接口（U-A1 ~ U-A8 / W6 / HC-5）

写操作先进草稿队列（ReviewItem），审核通过才生效；
删除与配置修改直接生效但记录审计日志。
"""
import json
import math
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.db.database import get_db
from app.db.models import (
    AuditLog,
    CallLog,
    Ingredient,
    MealLog,
    Recipe,
    RecipeFeedback,
    RecipeEmbedding,
    RecipeIngredient,
    ReviewItem,
    UserProfile,
)
from app.schemas.admin import ConfigUpdate, ImportRequest, IngredientUpsert, RecipeUpsert, ReindexRequest, ReviewDecision
from app.services import config_store, embedding, evaluation
from app.services.cookware import infer_cookware
from app.services.nutrition import calc_nutrition

router = APIRouter(prefix="/admin", tags=["管理后台"])


async def require_admin(x_admin_token: str = Header(default="")):
    if x_admin_token != settings.admin_token:
        raise HTTPException(status_code=401, detail="管理令牌无效")
    return True


def _audit(db: AsyncSession, action: str, target: str, detail: str = "") -> None:
    db.add(AuditLog(actor="admin", action=action, target=target, detail=detail))


async def _ingredient_map(db: AsyncSession) -> dict[str, Ingredient]:
    rows = (await db.execute(select(Ingredient))).scalars().all()
    return {r.name: r for r in rows}


def _validate_recipe(payload: RecipeUpsert, ing_map: dict[str, Ingredient]) -> list[str]:
    warnings = []
    if not payload.name.strip():
        warnings.append("菜名不能为空")
    if payload.minutes <= 0:
        warnings.append("烹饪时间必须大于 0")
    if payload.servings <= 0:
        warnings.append("份数必须大于 0")
    if not payload.ingredients:
        warnings.append("缺少食材清单")
    for item in payload.ingredients:
        name = str(item.get("name") or "").strip()
        if name not in ing_map:
            warnings.append(f"食材「{name}」不在食材库中")
        amount = item.get("amount")
        try:
            numeric_amount = float(amount) if amount is not None else 0
            if not math.isfinite(numeric_amount):
                raise ValueError
            if numeric_amount <= 0:
                warnings.append(f"食材「{name}」用量缺失或不大于 0")
        except (TypeError, ValueError):
            warnings.append(f"食材「{name}」用量必须为有效数字")
        if str(item.get("unit") or "g") not in ("g", "克", "个", "只", "片", "勺", "汤匙", "茶匙", "适量", "少许"):
            warnings.append(f"食材「{name}」单位「{item.get('unit')}」不在允许范围")
    return warnings


def _validate_ingredient(payload: IngredientUpsert) -> list[str]:
    warnings = []
    if not payload.name.strip():
        warnings.append("食材名不能为空")
    for field in ("kcal", "protein", "fat", "carbs", "fiber", "sodium"):
        value = getattr(payload, field)
        if value is not None and value < 0:
            warnings.append(f"{field} 不能为负数")
    if not (0 < payload.edible_rate <= 1):
        warnings.append("可食部比例必须在 (0, 1] 之间")
    missing = [field for field in ("kcal", "protein", "fat", "carbs", "fiber", "sodium")
               if getattr(payload, field) is None]
    if missing:
        warnings.append("营养数据缺失（保留 null，不按 0 计算）：" + "、".join(missing))
    if not payload.source.strip():
        warnings.append("数据来源为空，请核实来源")
    if all(getattr(payload, field) is not None for field in ("kcal", "protein", "carbs", "fat")):
        estimated = 4 * payload.protein + 4 * payload.carbs + 9 * payload.fat
        # 以 4P+4C+9F 估算值为基准；恰好 15% 不告警，估算为 0 时仍可比较。
        difference = abs(payload.kcal - estimated)
        threshold = abs(estimated) * 0.15
        if difference > threshold and not math.isclose(difference, threshold, abs_tol=1e-9):
            warnings.append(f"热量与 4P+4C+9F 估算值 {estimated:g} kcal 相差超过 15%，请人工复核")
    return warnings


def _blocking_warnings(warnings: list[str]) -> list[str]:
    """数据引用和非法值不能靠确认告警豁免；未知营养值仍可带 null 上架。"""
    return [w for w in warnings if any(text in w for text in ("不能为空", "不在食材库", "必须", "不能为负数"))]


def _recipe_data(recipe: Recipe) -> dict:
    """列表、编辑草稿、审核对比共用完整可编辑字段，避免回写时丢失正文。"""
    return {
        "name": recipe.name,
        "category": recipe.category,
        "cuisine": recipe.cuisine,
        "tags": json.loads(recipe.tags or "[]"),
        "steps": json.loads(recipe.steps or "[]"),
        "minutes": recipe.minutes,
        "difficulty": recipe.difficulty,
        "servings": recipe.servings,
        "cookware": json.loads(recipe.cookware or "[]") or infer_cookware(recipe.name, recipe.category),
        "image_url": recipe.image_url,
        "description": recipe.description,
        "ingredients": [
            {"name": ri.ingredient.name, "amount": ri.amount, "unit": ri.unit}
            for ri in recipe.ingredients
        ],
    }


def _ingredient_data(ingredient: Ingredient) -> dict:
    return {
        "name": ingredient.name,
        "aliases": json.loads(ingredient.aliases or "[]"),
        **{field: getattr(ingredient, field) for field in ("kcal", "protein", "fat", "carbs", "fiber", "sodium")},
        "edible_rate": ingredient.edible_rate,
        "allergen_codes": json.loads(ingredient.allergen_codes or "[]"),
        "source": ingredient.source,
    }


def _review_warnings(item: ReviewItem, ing_map: dict[str, Ingredient]) -> list[str]:
    """每次展示和批准都按当前数据重新校验，不把入队时的检查当作最终结论。"""
    data = json.loads(item.payload or "{}")
    if item.kind == "recipe":
        return _validate_recipe(RecipeUpsert(**data), ing_map)
    warnings = _validate_ingredient(IngredientUpsert(**data))
    if item.action == "update":
        warnings.append("同名食材已存在，审核通过后将覆盖营养数据")
    return warnings


# ---------------------------------------------------------------- 概览

@router.get("/stats", dependencies=[Depends(require_admin)])
async def stats(db: AsyncSession = Depends(get_db)):
    async def count(model, *where):
        stmt = select(func.count()).select_from(model)
        for w in where:
            stmt = stmt.where(w)
        return (await db.execute(stmt)).scalar() or 0

    today = datetime.now().date().isoformat()
    return {
        "recipes": await count(Recipe),
        "ingredients": await count(Ingredient),
        "meal_logs": await count(MealLog),
        "pending_review": await count(ReviewItem, ReviewItem.status == "pending"),
        "calls_today": await count(CallLog, func.date(CallLog.created_at) == today),
        "feedback": await count(RecipeFeedback),
    }


# ---------------------------------------------------------------- 菜谱

@router.get("/recipes", dependencies=[Depends(require_admin)])
async def list_recipes(
    keyword: str = Query(""),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Recipe).options(
        selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
    )
    if keyword:
        stmt = stmt.where(Recipe.name.like(f"%{keyword}%"))
    rows = (await db.execute(stmt.order_by(Recipe.id.desc()))).scalars().all()
    return [
        {
            "id": r.id,
            **_recipe_data(r),
            "ingredients": [
                {
                    "name": ri.ingredient.name,
                    "amount": ri.amount,
                    "unit": ri.unit,
                    "kcal": ri.ingredient.kcal,
                }
                for ri in r.ingredients
            ],
            "nutrition": calc_nutrition(
                [{"name": ri.ingredient.name, "amount": ri.amount, "unit": ri.unit} for ri in r.ingredients],
                r.servings,
                {
                    ri.ingredient.name: {
                        "kcal": ri.ingredient.kcal,
                        "protein": ri.ingredient.protein,
                        "fat": ri.ingredient.fat,
                        "carbs": ri.ingredient.carbs,
                        "fiber": ri.ingredient.fiber,
                        "sodium": ri.ingredient.sodium,
                        "edible_rate": ri.ingredient.edible_rate,
                    }
                    for ri in r.ingredients
                },
            ),
        }
        for r in rows
    ]


@router.post("/recipes", dependencies=[Depends(require_admin)])
async def create_recipe(payload: RecipeUpsert, db: AsyncSession = Depends(get_db)):
    ing_map = await _ingredient_map(db)
    warnings = _validate_recipe(payload, ing_map)
    item = ReviewItem(
        kind="recipe",
        action="create",
        payload=payload.model_dump_json(),
        warnings=json.dumps(warnings, ensure_ascii=False),
    )
    db.add(item)
    await db.flush()
    _audit(db, "recipe.create", str(item.id), payload.name)
    await db.commit()
    return {"review_id": item.id, "status": "pending", "warnings": warnings}


@router.put("/recipes/{recipe_id}", dependencies=[Depends(require_admin)])
async def update_recipe(recipe_id: int, payload: RecipeUpsert, db: AsyncSession = Depends(get_db)):
    exists = (await db.execute(
        select(Recipe).where(Recipe.id == recipe_id).options(
            selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
        )
    )).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=404, detail="菜谱不存在")
    # 老客户端省略正文/图片/厨具时保留现值；显式传空仍表示清空。
    payload = RecipeUpsert(**(_recipe_data(exists) | payload.model_dump(exclude_unset=True)))
    ing_map = await _ingredient_map(db)
    warnings = _validate_recipe(payload, ing_map)
    item = ReviewItem(
        kind="recipe",
        action="update",
        target_id=recipe_id,
        payload=payload.model_dump_json(),
        warnings=json.dumps(warnings, ensure_ascii=False),
    )
    db.add(item)
    await db.flush()
    _audit(db, "recipe.update", str(recipe_id), payload.name)
    await db.commit()
    return {"review_id": item.id, "status": "pending", "warnings": warnings}


@router.delete("/recipes/{recipe_id}", dependencies=[Depends(require_admin)])
async def delete_recipe(recipe_id: int, db: AsyncSession = Depends(get_db)):
    recipe = (await db.execute(
        select(Recipe).where(Recipe.id == recipe_id).with_for_update()
    )).scalar_one_or_none()
    if recipe is None:
        raise HTTPException(status_code=404, detail="菜谱不存在")
    await db.execute(delete(RecipeEmbedding).where(RecipeEmbedding.recipe_id == recipe_id))
    await db.delete(recipe)
    _audit(db, "recipe.delete", str(recipe_id), recipe.name)
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- 食材

@router.get("/ingredients", dependencies=[Depends(require_admin)])
async def list_ingredients(keyword: str = Query(""), db: AsyncSession = Depends(get_db)):
    stmt = select(Ingredient)
    if keyword:
        stmt = stmt.where(Ingredient.name.like(f"%{keyword}%"))
    rows = (await db.execute(stmt.order_by(Ingredient.id))).scalars().all()
    return [{"id": r.id, **_ingredient_data(r)} for r in rows]


@router.post("/ingredients", dependencies=[Depends(require_admin)])
async def create_ingredient(payload: IngredientUpsert, db: AsyncSession = Depends(get_db)):
    duplicate = (
        await db.execute(select(Ingredient).where(Ingredient.name == payload.name))
    ).scalar_one_or_none()
    warnings = _validate_ingredient(payload)
    if duplicate:
        warnings.append("同名食材已存在，审核通过后将覆盖营养数据")
    item = ReviewItem(
        kind="ingredient",
        action="update" if duplicate else "create",
        target_id=duplicate.id if duplicate else None,
        payload=payload.model_dump_json(),
        warnings=json.dumps(warnings, ensure_ascii=False),
    )
    db.add(item)
    await db.flush()
    _audit(db, "ingredient.create", str(item.id), payload.name)
    await db.commit()
    return {"review_id": item.id, "status": "pending", "warnings": warnings}


@router.delete("/ingredients/{ingredient_id}", dependencies=[Depends(require_admin)])
async def delete_ingredient(ingredient_id: int, db: AsyncSession = Depends(get_db)):
    used = (
        await db.execute(
            select(func.count()).select_from(RecipeIngredient).where(
                RecipeIngredient.ingredient_id == ingredient_id
            )
        )
    ).scalar() or 0
    if used:
        raise HTTPException(status_code=409, detail=f"该食材被 {used} 道菜谱引用，不能删除")
    row = (await db.execute(select(Ingredient).where(Ingredient.id == ingredient_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="食材不存在")
    await db.delete(row)
    _audit(db, "ingredient.delete", str(ingredient_id), row.name)
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- 审核队列

@router.get("/review", dependencies=[Depends(require_admin)])
async def list_review(status: str = Query("pending"), db: AsyncSession = Depends(get_db)):
    stmt = select(ReviewItem)
    if status:
        stmt = stmt.where(ReviewItem.status == status)
    rows = (await db.execute(stmt.order_by(ReviewItem.id.desc()).limit(100))).scalars().all()
    ing_map = await _ingredient_map(db)
    ingredients_by_id = {ingredient.id: ingredient for ingredient in ing_map.values()}
    recipe_ids = [r.target_id for r in rows if r.kind == "recipe" and r.action == "update"]
    recipes = (await db.execute(
        select(Recipe).where(Recipe.id.in_(recipe_ids)).options(
            selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
        )
    )).scalars().all() if recipe_ids else []
    recipes_by_id = {recipe.id: recipe for recipe in recipes}
    result = []
    for r in rows:
        current = None
        if r.action == "update":
            target = (recipes_by_id if r.kind == "recipe" else ingredients_by_id).get(r.target_id)
            if target is not None:
                current = _recipe_data(target) if r.kind == "recipe" else _ingredient_data(target)
        warnings = _review_warnings(r, ing_map) if r.status == "pending" else json.loads(r.warnings or "[]")
        result.append({
            "id": r.id,
            "kind": r.kind,
            "action": r.action,
            "target_id": r.target_id,
            "status": r.status,
            "warnings": warnings,
            "blocking": _blocking_warnings(warnings),
            "payload": json.loads(r.payload or "{}"),
            "current": current,
            "target_missing": r.action == "update" and current is None,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        })
    return result


@router.post("/review/{review_id}/decide", dependencies=[Depends(require_admin)])
async def decide_review(
    review_id: int, payload: ReviewDecision, db: AsyncSession = Depends(get_db)
):
    item = (await db.execute(
        select(ReviewItem).where(ReviewItem.id == review_id).with_for_update()
    )).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="审核项不存在")
    if item.status != "pending":
        raise HTTPException(status_code=409, detail="该审核项已处理")

    audit_detail = payload.note
    affected_ids = []
    if payload.status == "approved":
        if item.action == "update":
            model = Recipe if item.kind == "recipe" else Ingredient
            if not item.target_id or await db.get(model, item.target_id) is None:
                raise HTTPException(status_code=409, detail="更新目标已不存在，请驳回草稿后重新提交")
        warnings = _review_warnings(item, await _ingredient_map(db))
        blocking = _blocking_warnings(warnings)
        if blocking:
            raise HTTPException(status_code=422, detail="存在阻断性问题：" + "；".join(blocking))
        if warnings and not payload.ack_warnings:
            raise HTTPException(status_code=422, detail="请明确确认告警（ack_warnings=true）：" + "；".join(warnings))
        affected_ids = await _apply(db, item)
        item.warnings = json.dumps(warnings, ensure_ascii=False)
        audit_detail = json.dumps({"note": payload.note, "ack_warnings": payload.ack_warnings,
                                   "warnings": warnings}, ensure_ascii=False)

    item.status = payload.status
    item.reviewed_at = datetime.now()
    _audit(db, f"review.{payload.status}", str(review_id), audit_detail)
    await db.commit()
    index_result = {"indexed": 0, "remaining": len(affected_ids), "reason": "not_requested"}
    if affected_ids:
        index_result["reason"] = "postgresql_required" if db.get_bind().dialect.name != "postgresql" else "embedding_not_configured"
        if db.get_bind().dialect.name == "postgresql" and embedding.available():
            try:
                index_result = await embedding.index_recipes(db, affected_ids)
                await db.commit()
            except SQLAlchemyError:
                await db.rollback()
                index_result = {"indexed": 0, "remaining": len(affected_ids), "reason": "index_failed_retry_required"}
    return {"ok": True, "status": payload.status, "knowledge_index": index_result}


async def _apply(db: AsyncSession, item: ReviewItem) -> list[int]:
    """落库边界：先确认目标和引用，再整体替换关联；失败由请求事务回滚。"""
    data = json.loads(item.payload or "{}")
    if item.kind == "recipe":
        references = data.get("ingredients") or []
        names = [str(entry.get("name") or "").strip() for entry in references]
        # 审核统一先锁食材再锁菜谱，避免关联外键与食材更新形成反向等待。
        foods = (await db.scalars(select(Ingredient).where(Ingredient.name.in_(names)).order_by(
            Ingredient.id,
        ).with_for_update(read=True, key_share=True).execution_options(populate_existing=True))).all()
        ing_map = {food.name: food for food in foods}
        missing = [name for name in names if name not in ing_map]
        if missing:
            raise HTTPException(status_code=422, detail="食材不在食材库中：" + "、".join(missing))
        recipe = None
        if item.action == "update":
            recipe = (await db.execute(
                select(Recipe).where(Recipe.id == item.target_id).options(selectinload(Recipe.ingredients)).with_for_update()
            )).scalar_one_or_none()
            if recipe is None:
                raise HTTPException(status_code=409, detail="更新目标菜谱已不存在")

        ing_map = await _ingredient_map(db)
        references = data.get("ingredients") or []
        missing = [str(i.get("name") or "").strip() for i in references
                   if str(i.get("name") or "").strip() not in ing_map]
        if missing:
            raise HTTPException(status_code=422, detail="食材不在食材库中：" + "、".join(missing))
        if recipe is None:
            # 新对象也必须初始化集合，flush 后再访问未加载关系会触发 MissingGreenlet。
            recipe = Recipe(name=data["name"], ingredients=[])
            db.add(recipe)
        for field in ("name", "category", "cuisine", "minutes", "difficulty", "servings", "image_url", "description"):
            if field in data:
                setattr(recipe, field, data[field])
        for field in ("tags", "steps"):
            if field in data:
                setattr(recipe, field, json.dumps(data[field] or [], ensure_ascii=False))
        cookware = data.get("cookware", json.loads(recipe.cookware or "[]"))
        recipe.cookware = json.dumps(cookware or infer_cookware(recipe.name, recipe.category), ensure_ascii=False)
        if "ingredients" in data:
            # selectinload + delete-orphan 保证异步安全，并清理被移除的旧关联。
            recipe.ingredients = [
                RecipeIngredient(
                    ingredient_id=ing_map[str(i.get("name") or "").strip()].id,
                    amount=float(i.get("amount") or 0),
                    unit=str(i.get("unit") or "g"),
                ) for i in references
            ]
    else:
        target = None
        if item.action == "update":
            target = (await db.execute(
                select(Ingredient).where(Ingredient.id == item.target_id).with_for_update()
            )).scalar_one_or_none()
            if target is None:
                raise HTTPException(status_code=409, detail="更新目标食材已不存在")
        duplicate = (await db.execute(select(Ingredient).where(Ingredient.name == data.get("name")))).scalar_one_or_none()
        if duplicate is not None and (target is None or duplicate.id != target.id):
            raise HTTPException(status_code=409, detail="同名食材已存在，请重新提交覆盖草稿并确认告警")
        if target is None:
            target = Ingredient(name=data["name"])
            db.add(target)
        target.name = data.get("name", target.name)
        target.aliases = json.dumps(data.get("aliases") or [], ensure_ascii=False)
        for field in ("kcal", "protein", "fat", "carbs", "fiber", "sodium"):
            setattr(target, field, data.get(field))
        target.edible_rate = float(data.get("edible_rate", 1.0))
        target.allergen_codes = json.dumps(data.get("allergen_codes") or [], ensure_ascii=False)
        target.source = data.get("source", "")
    await db.flush()
    if item.kind == "recipe":
        affected_ids = [recipe.id]
    else:
        affected_ids = list((await db.scalars(
            select(RecipeIngredient.recipe_id).where(RecipeIngredient.ingredient_id == target.id).distinct()
        )).all())
    await embedding.invalidate_recipes(db, affected_ids)
    return affected_ids


@router.get("/knowledge", dependencies=[Depends(require_admin)])
async def knowledge_status(db: AsyncSession = Depends(get_db)):
    return await embedding.index_status(db)


@router.post("/knowledge/reindex", dependencies=[Depends(require_admin)])
async def reindex_knowledge(payload: ReindexRequest, db: AsyncSession = Depends(get_db)):
    if db.get_bind().dialect.name != "postgresql":
        raise HTTPException(status_code=409, detail="向量知识库需要 PostgreSQL + pgvector；当前是 SQLite 规则预览")
    if not embedding.available():
        raise HTTPException(status_code=503, detail="尚未配置 bge-m3 嵌入服务，请先配置后端密钥")
    result = await embedding.index_recipes(db, payload.recipe_ids, payload.limit)
    _audit(db, "knowledge.reindex", "recipes", json.dumps(result))
    await db.commit()
    return result


@router.post("/import", dependencies=[Depends(require_admin)])
async def import_records(payload: ImportRequest, db: AsyncSession = Depends(get_db)):
    """批量导入 → 生成草稿与校验告警"""
    ing_map = await _ingredient_map(db)
    created = []
    for record in payload.records:
        if payload.kind == "recipe":
            data = RecipeUpsert(**record)
            warnings = _validate_recipe(data, ing_map)
        else:
            data = IngredientUpsert(**record)
            warnings = _validate_ingredient(data)
        item = ReviewItem(
            kind=payload.kind,
            action="create",
            payload=data.model_dump_json(),
            warnings=json.dumps(warnings, ensure_ascii=False),
        )
        db.add(item)
        await db.flush()
        created.append({"review_id": item.id, "warnings": warnings})
    _audit(db, "import", payload.kind, f"{len(created)} 条，来源 {payload.source}")
    await db.commit()
    return {"created": created, "count": len(created)}


# ---------------------------------------------------------------- 日志与配置

@router.get("/calls", dependencies=[Depends(require_admin)])
async def list_calls(limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(select(CallLog).order_by(CallLog.id.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "trace_id": r.trace_id,
            "session_id": r.session_id,
            "intent": r.intent,
            "tools": json.loads(r.tools or "[]"),
            "latency_ms": r.latency_ms,
            "tokens_in": r.tokens_in,
            "tokens_out": r.tokens_out,
            "cost": _cost(r.tokens_in, r.tokens_out),
            "input_text": r.input_text,
            "output_text": r.output_text,
            "detail": _json(r.detail),
            "ok": r.ok,
            "error": r.error,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


def _json(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def _cost(tokens_in: int, tokens_out: int) -> float:
    """按配置单价估算调用成本（元）"""
    return round(
        (tokens_in or 0) / 1000 * config_store.get_float("price_in_per_1k")
        + (tokens_out or 0) / 1000 * config_store.get_float("price_out_per_1k"),
        6,
    )


@router.get("/calls/stats", dependencies=[Depends(require_admin)])
async def call_stats(days: int = Query(7, ge=1, le=60), db: AsyncSession = Depends(get_db)):
    """按日统计调用量、耗时、token 与成本（U-A5）"""
    since = datetime.now() - timedelta(days=days - 1)
    rows = (
        await db.execute(select(CallLog).where(CallLog.created_at >= since))
    ).scalars().all()
    buckets: dict[str, dict] = {}
    for row in rows:
        day = (row.created_at or datetime.now()).strftime("%Y-%m-%d")
        bucket = buckets.setdefault(
            day,
            {"date": day, "calls": 0, "failed": 0, "latency_sum": 0,
             "tokens_in": 0, "tokens_out": 0, "cost": 0.0},
        )
        bucket["calls"] += 1
        bucket["failed"] += 0 if row.ok else 1
        bucket["latency_sum"] += row.latency_ms or 0
        bucket["tokens_in"] += row.tokens_in or 0
        bucket["tokens_out"] += row.tokens_out or 0
    items = []
    for bucket in sorted(buckets.values(), key=lambda b: b["date"]):
        items.append(
            {
                **{k: v for k, v in bucket.items() if k != "latency_sum"},
                "avg_latency_ms": round(bucket["latency_sum"] / bucket["calls"], 1)
                if bucket["calls"]
                else 0,
                "cost": _cost(bucket["tokens_in"], bucket["tokens_out"]),
            }
        )
    return {
        "days": days,
        "items": items,
        "total": {
            "calls": sum(i["calls"] for i in items),
            "tokens_in": sum(i["tokens_in"] for i in items),
            "tokens_out": sum(i["tokens_out"] for i in items),
            "cost": round(sum(i["cost"] for i in items), 6),
        },
    }


@router.get("/calls/{trace_id}", dependencies=[Depends(require_admin)])
async def call_detail(trace_id: str, db: AsyncSession = Depends(get_db)):
    row = (
        await db.execute(
            select(CallLog).where(CallLog.trace_id == trace_id).order_by(CallLog.id.desc())
        )
    ).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="trace 不存在")
    return {
        "trace_id": row.trace_id,
        "session_id": row.session_id,
        "user_id": row.user_id,
        "intent": row.intent,
        "tools": json.loads(row.tools or "[]"),
        "latency_ms": row.latency_ms,
        "tokens_in": row.tokens_in,
        "tokens_out": row.tokens_out,
        "cost": _cost(row.tokens_in, row.tokens_out),
        "input_text": row.input_text,
        "output_text": row.output_text,
        "detail": _json(row.detail),
        "ok": row.ok,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


@router.get("/config", dependencies=[Depends(require_admin)])
async def read_config(db: AsyncSession = Depends(get_db)):
    await config_store.load_configs(db)
    return config_store.all_values()


@router.put("/config", dependencies=[Depends(require_admin)])
async def update_config(payload: ConfigUpdate, db: AsyncSession = Depends(get_db)):
    if payload.key not in config_store.CONFIG_SPECS:
        raise HTTPException(status_code=400, detail="未知配置项")
    await config_store.set_value(db, payload.key, payload.value)
    _audit(db, "config.update", payload.key, payload.value)
    await db.commit()
    return {"ok": True, "values": config_store.all_values()}


@router.get("/audit", dependencies=[Depends(require_admin)])
async def list_audit(limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": r.id,
            "actor": r.actor,
            "action": r.action,
            "target": r.target,
            "detail": r.detail,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


@router.get("/users", dependencies=[Depends(require_admin)])
async def list_users(db: AsyncSession = Depends(get_db)):
    profiles = (await db.execute(select(UserProfile))).scalars().all()
    result = []
    for profile in profiles:
        log_count = (
            await db.execute(
                select(func.count()).select_from(MealLog).where(MealLog.user_id == profile.user_id)
            )
        ).scalar() or 0
        result.append(
            {
                "user_id": profile.user_id,
                "goal": profile.goal,
                "diet_type": profile.diet_type,
                "allergen_codes": json.loads(profile.allergy_codes or "[]"),
                "logs": log_count,
                "updated_at": profile.updated_at.isoformat() if profile.updated_at else "",
            }
        )
    return result


@router.get("/allergens", dependencies=[Depends(require_admin)])
async def allergen_view(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Ingredient))).scalars().all()
    mapping: dict[str, list[str]] = {}
    for row in rows:
        for code in json.loads(row.allergen_codes or "[]"):
            mapping.setdefault(code, []).append(row.name)
    return {"mapping": mapping, "total": sum(len(v) for v in mapping.values())}


# ---------------------------------------------------------------- 评测与回归

class EvalCasesPayload(BaseModel):
    cases: list[dict] = []


class EvalRunPayload(BaseModel):
    ids: list[str] = []


@router.get("/eval", dependencies=[Depends(require_admin)])
async def eval_overview(db: AsyncSession = Depends(get_db)):
    return {
        "builtin": evaluation.BUILTIN_CASES,
        "custom": await evaluation.custom_cases(db),
        "last": await evaluation.last_run(db),
        "history": await evaluation.history(db),
    }


@router.put("/eval/cases", dependencies=[Depends(require_admin)])
async def save_eval_cases(payload: EvalCasesPayload, db: AsyncSession = Depends(get_db)):
    cases = await evaluation.save_custom_cases(db, payload.cases)
    _audit(db, "eval_cases_save", "eval", f"{len(cases)} 条自定义用例")
    await db.commit()
    return {"custom": cases}


@router.post("/eval/run", dependencies=[Depends(require_admin)])
async def run_eval(payload: EvalRunPayload, db: AsyncSession = Depends(get_db)):
    result = await evaluation.run_all(db, payload.ids or None)
    _audit(
        db,
        "eval_run",
        "eval",
        f"{result['passed']}/{result['total']} 通过，耗时 {result['duration_ms']} ms",
    )
    await db.commit()
    return result
