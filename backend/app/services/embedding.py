"""菜谱文档向量持久化与召回；读取失败仅降级到规则路线。

provider=api   ：SiliconFlow 远程嵌入 API（bge-m3 1024 维）
provider=local ：fastembed 本地模型，无需 API Key，可离线演示
召回：PostgreSQL 走 pgvector；SQLite 用 Python 余弦（向量已归一化，点积即余弦）。
"""
import asyncio
import hashlib
import json
import math

import httpx
from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.logger import logger
from app.core.config import settings
from app.db.models import Recipe, RecipeEmbedding, RecipeIngredient

DOCUMENT_VERSION = "recipe-v1"
BATCH_SIZE = 16
_LOCAL_MODEL = None


def _dimensions() -> int:
    return int(settings.embedding_dimensions)


def available() -> bool:
    if settings.embedding_provider == "local":
        try:
            import fastembed  # noqa: F401
        except ImportError:
            return False
        return True
    return bool(settings.siliconflow_api_key)


def model_key() -> str:
    value = f"{settings.embedding_base_url.rstrip('/')}|{settings.embedding_model}|{DOCUMENT_VERSION}|{_dimensions()}"
    return hashlib.sha256(value.encode()).hexdigest()


def document_for(recipe: Recipe) -> str:
    data = {
        "name": recipe.name, "category": recipe.category, "cuisine": recipe.cuisine,
        "tags": json.loads(recipe.tags or "[]"), "description": recipe.description,
        "minutes": recipe.minutes, "servings": recipe.servings,
        "cookware": json.loads(recipe.cookware or "[]"),
        "ingredients": sorted([
            {"name": item.ingredient.name, "aliases": json.loads(item.ingredient.aliases or "[]"),
             "amount": item.amount, "unit": item.unit}
            for item in recipe.ingredients
        ], key=lambda item: (item["name"], item["unit"], item["amount"])),
        "steps": json.loads(recipe.steps or "[]"),
    }
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(document: str) -> str:
    return hashlib.sha256(document.encode()).hexdigest()


def _validate_vectors(data: dict, count: int) -> list[list[float]]:
    rows = data["data"]
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError("embedding count mismatch")
    ordered = [None] * count
    for row in rows:
        index = row["index"]
        if type(index) is not int or not 0 <= index < count or ordered[index] is not None:
            raise ValueError("invalid embedding index")
        values = row["embedding"]
        if not isinstance(values, list) or len(values) != _dimensions():
            raise ValueError("embedding dimension mismatch")
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
            raise ValueError("non-finite embedding")
        norm = math.sqrt(sum(float(value) ** 2 for value in values))
        if not math.isfinite(norm) or norm == 0:
            raise ValueError("invalid embedding norm")
        ordered[index] = [float(value) / norm for value in values]
    return ordered


def _local_model():
    """fastembed 模型懒加载，首次加载需读模型文件，之后常驻内存。"""
    global _LOCAL_MODEL
    if _LOCAL_MODEL is None:
        from fastembed import TextEmbedding
        _LOCAL_MODEL = TextEmbedding(model_name=settings.embedding_model)
    return _LOCAL_MODEL


async def _embed(texts: list[str]) -> list[list[float]] | None:
    if not available() or not texts:
        return None
    if settings.embedding_provider == "local":
        try:
            raw = await asyncio.to_thread(
                lambda: [v.tolist() for v in _local_model().embed(texts)]
            )
            data = {"data": [{"index": i, "embedding": v} for i, v in enumerate(raw)]}
            return _validate_vectors(data, len(texts))
        except Exception as exc:  # 本地模型加载/推理失败同样只降级，不中断推荐
            logger.warning("本地嵌入失败，保留规则召回：{}", type(exc).__name__)
            return None
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{settings.embedding_base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {settings.siliconflow_api_key}"},
                json={"model": settings.embedding_model, "input": texts, "encoding_format": "float"},
            )
            response.raise_for_status()
            return _validate_vectors(response.json(), len(texts))
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError) as exc:
        logger.warning("嵌入调用失败，保留待索引状态并使用规则召回：{}", type(exc).__name__)
        return None


def _recipe_query():
    return select(Recipe).options(
        selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
    ).order_by(Recipe.id).execution_options(populate_existing=True)


async def invalidate_recipes(db: AsyncSession, recipe_ids: list[int]) -> None:
    if not recipe_ids:
        return
    ids = sorted(set(recipe_ids))
    await db.execute(select(Recipe.id).where(Recipe.id.in_(ids)).order_by(Recipe.id).with_for_update())
    await db.execute(update(Recipe).where(Recipe.id.in_(ids)).values(
        knowledge_version=Recipe.knowledge_version + 1,
    ))
    await db.execute(delete(RecipeEmbedding).where(RecipeEmbedding.recipe_id.in_(ids)))


async def index_status(db: AsyncSession) -> dict:
    recipes = (await db.scalars(_recipe_query())).all()
    key = model_key()
    records = {row.recipe_id: row for row in (await db.scalars(
        select(RecipeEmbedding).where(RecipeEmbedding.model_key == key)
    )).all()}
    ready = sum(
        1 for recipe in recipes if (record := records.get(recipe.id)) is not None
        and record.model_key == key and record.recipe_version == recipe.knowledge_version
        and record.content_hash == content_hash(document_for(recipe))
    )
    return {
        "backend": db.get_bind().dialect.name, "model": settings.embedding_model,
        "dimensions": _dimensions(), "configured": available(),
        "total": len(recipes), "ready": ready, "pending": len(recipes) - ready,
    }


async def index_recipes(db: AsyncSession, recipe_ids: list[int] | None = None, limit: int = 16) -> dict:
    query = _recipe_query()
    if recipe_ids is not None:
        query = query.where(Recipe.id.in_(recipe_ids))
    recipes = (await db.scalars(query)).all()
    key = model_key()
    records = {row.recipe_id: row for row in (await db.scalars(
        select(RecipeEmbedding).where(
            RecipeEmbedding.recipe_id.in_([recipe.id for recipe in recipes]), RecipeEmbedding.model_key == key,
        )
    )).all()}
    pending = []
    for recipe in recipes:
        document = document_for(recipe)
        digest = content_hash(document)
        record = records.get(recipe.id)
        if record and record.model_key == key and record.recipe_version == recipe.knowledge_version and record.content_hash == digest:
            continue
        pending.append((recipe.id, recipe.knowledge_version, document, digest))
    result = {"indexed": 0, "failed": 0, "stale": 0, "remaining": len(pending)}
    if not available():
        result["reason"] = "embedding_not_configured"
        return result
    selected = pending[:limit]
    for start in range(0, len(selected), BATCH_SIZE):
        batch = selected[start:start + BATCH_SIZE]
        vectors = await _embed([item[2] for item in batch])
        if vectors is None:
            result["failed"] += len(batch)
            continue
        # 外部调用期间可能已重新审核或删除；加行锁复核版本后才允许写回。
        versions = dict((await db.execute(select(Recipe.id, Recipe.knowledge_version).where(
            Recipe.id.in_([item[0] for item in batch]),
        ).order_by(Recipe.id).with_for_update())).all())
        for (recipe_id, version, document, digest), vector in zip(batch, vectors, strict=True):
            if versions.get(recipe_id) != version:
                result["stale"] += 1
                continue
            record = await db.get(RecipeEmbedding, (recipe_id, key), populate_existing=True)
            if record is None:
                record = RecipeEmbedding(recipe_id=recipe_id, model_key=key)
                db.add(record)
            record.recipe_version = version
            record.model_key = key
            record.content_hash = digest
            record.document = document
            record.embedding = vector
            record.updated_at = func.now()
            result["indexed"] += 1
        await db.flush()
    result["remaining"] -= result["indexed"]
    return result


def _valid_index_query(docs: dict[int, str]):
    return select(RecipeEmbedding.recipe_id).join(Recipe, Recipe.id == RecipeEmbedding.recipe_id).where(
        RecipeEmbedding.model_key == model_key(),
        RecipeEmbedding.recipe_version == Recipe.knowledge_version,
        tuple_(RecipeEmbedding.recipe_id, RecipeEmbedding.content_hash).in_(
            [(recipe_id, content_hash(document)) for recipe_id, document in docs.items()],
        ),
    )


def _cosine_rank(query_vector: list[float], rows) -> list[int]:
    """本地余弦排序：向量写入前已 L2 归一化，点积即余弦相似度。"""
    scored = []
    for recipe_id, vector in rows:
        if isinstance(vector, str):
            vector = json.loads(vector)
        score = sum(a * float(b) for a, b in zip(query_vector, vector))
        scored.append((recipe_id, score))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return [rid for rid, _ in scored]


async def rank_by_similarity(db: AsyncSession, query: str, docs: dict[int, str]) -> list[int] | None:
    if not available() or not docs:
        return None
    if db.get_bind().dialect.name != "postgresql":
        # SQLite 本地向量召回：索引校验逻辑与 PG 一致，距离计算放到 Python。
        try:
            statement = _valid_index_query(docs)
            ids = list((await db.scalars(statement)).all())
            if not ids:
                return None
            vectors = await _embed([query])
            if vectors is None:
                return None
            rows = (await db.execute(
                select(RecipeEmbedding.recipe_id, RecipeEmbedding.embedding).where(
                    RecipeEmbedding.model_key == model_key(),
                    RecipeEmbedding.recipe_id.in_(ids),
                )
            )).all()
            return _cosine_rank(vectors[0], rows)
        except SQLAlchemyError as exc:
            logger.warning("本地向量召回失败，使用规则召回：{}", type(exc).__name__)
            return None
    try:
        # PG 语句失败会中止事务；保存点避免语义降级连带破坏后续规则查询。
        async with db.begin_nested():
            statement = _valid_index_query(docs)
            if not (await db.execute(statement.limit(1))).first():
                return None
            vectors = await _embed([query])
            if vectors is None:
                return None
            statement = statement.order_by(
                RecipeEmbedding.embedding.cosine_distance(vectors[0]), RecipeEmbedding.recipe_id,
            )
            return list((await db.scalars(statement)).all())
    except SQLAlchemyError as exc:
        logger.warning("pgvector 召回失败，使用规则召回：{}", type(exc).__name__)
        return None
