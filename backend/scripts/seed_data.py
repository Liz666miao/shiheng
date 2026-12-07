"""增量导入种子；--force 会清空全部表，仅可用于可废弃的测试库。"""
import argparse
import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from app.db.database import AsyncSessionLocal, engine, init_db, Base
from app.db.models import Ingredient, Recipe, RecipeIngredient
from app.services.cookware import infer_cookware
from app.services.nutrition import MICRO_NUTRIENT_KEYS

DATA_DIR = Path(__file__).parent.parent / "app" / "data"


async def seed(force: bool = False) -> None:
    ingredients_data = json.loads((DATA_DIR / "ingredients.json").read_text(encoding="utf-8"))
    recipes_data = json.loads((DATA_DIR / "recipes.json").read_text(encoding="utf-8"))
    if force and engine.dialect.name != "sqlite":
        raise ValueError("--force 仅允许可废弃的 SQLite 测试库；PostgreSQL 请使用显式迁移")
    if force:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        print("已清空旧数据表")
    await init_db()

    async with AsyncSessionLocal() as session:
        existing = set((await session.scalars(select(Ingredient.name))).all())
        new_ingredients = [item for item in ingredients_data if item["name"] not in existing]
        for item in new_ingredients:
            values = dict(item)
            for key in ("aliases", "allergen_codes"):
                values[key] = json.dumps(item.get(key, []), ensure_ascii=False)
            session.add(Ingredient(**values))
        await session.flush()

        # 老库补微量元素：只填空的字段，不覆盖后台已改过的值。
        old_foods = (await session.scalars(select(Ingredient))).all()
        old_by_name = {food.name: food for food in old_foods}
        for item in ingredients_data:
            food = old_by_name.get(item["name"])
            if food is None:
                continue
            for key in MICRO_NUTRIENT_KEYS:
                value = item.get(key)
                if value is not None and getattr(food, key) is None:
                    setattr(food, key, value)

        foods = (await session.scalars(select(Ingredient))).all()
        all_ings = {food.name: food.id for food in foods}
        for food in foods:
            for alias in json.loads(food.aliases or "[]"):
                all_ings.setdefault(alias, food.id)

        existing_recipes = set((await session.scalars(select(Recipe.name))).all())
        new_recipes = [item for item in recipes_data if item["name"] not in existing_recipes]
        for item in new_recipes:
            missing = [entry["name"] for entry in item.get("ingredients", []) if entry["name"] not in all_ings]
            if missing:
                raise ValueError(f"菜谱「{item['name']}」引用了不存在的食材：{'、'.join(missing)}")
            recipe = Recipe(
                name=item["name"],
                category=item.get("category", ""),
                cuisine=item.get("cuisine", ""),
                tags=json.dumps(item.get("tags", []), ensure_ascii=False),
                steps=json.dumps(item.get("steps", []), ensure_ascii=False),
                minutes=item.get("minutes", 30),
                difficulty=item.get("difficulty", "简单"),
                servings=item.get("servings", 2),
                cookware=json.dumps(
                    item.get("cookware") or infer_cookware(item["name"], item.get("category", "")),
                    ensure_ascii=False,
                ),
                image_url=item.get("image_url", ""),
                description=item.get("description", ""),
            )
            session.add(recipe)
            await session.flush()
            for entry in item.get("ingredients", []):
                session.add(RecipeIngredient(
                    recipe_id=recipe.id,
                    ingredient_id=all_ings[entry["name"]],
                    amount=entry["amount"],
                    unit=entry.get("unit", "g"),
                ))

        # 同一事务提交，缺失引用时不能留下半套数据，也不覆盖后台已编辑的菜谱。
        await session.commit()
        print(f"新增食材 {len(new_ingredients)} 条（原有 {len(existing)} 条）")
        print(f"新增菜谱 {len(new_recipes)} 道（原有 {len(existing_recipes)} 道）")
    print("种子数据增量导入完成；同名条目及用户数据保持不变。")
    if engine.dialect.name == "postgresql":
        print("新增菜谱待向量化；请使用后台向量知识库，或 python -m scripts.index_recipes 显式回填。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="按名称增量导入食材和菜谱，不覆盖已有条目")
    parser.add_argument("--force", action="store_true", help="清空并重建全部表（含用户数据，仅限测试库）")
    args = parser.parse_args()
    asyncio.run(seed(args.force))
