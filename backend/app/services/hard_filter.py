"""程序层硬约束过滤（任务书 U-06 / A-10）

过敏原、忌口、素食在 SQL 层过滤，并在输出前二次校验。
身份与约束全部来自服务端档案，模型传参里没有这些字段。
"""
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Ingredient, Recipe, RecipeIngredient
from app.services.cookware import loads as load_cookware

MEAT_NAMES = {
    "五花肉",
    "培根",
    "排骨",
    "牛肉",
    "牛腩",
    "猪瘦肉",
    "猪肝",
    "猪蹄",
    "羊肉",
    "鸡爪",
    "鸡翅",
    "鸡胸肉",
    "鸡腿肉",
    "鸭肉",
    "火腿肠",
}

SEAFOOD_NAMES = {
    "三文鱼",
    "大黄花鱼",
    "带鱼",
    "扇贝",
    "河蟹",
    "虾仁",
    "虾皮",
    "虾米",
    "蛤蜊",
    "鱿鱼",
    "鲈鱼",
    "鲤鱼",
    "鲫鱼",
    "鳕鱼",
    "草鱼",
    "海参",
}

ANIMAL_NAMES = MEAT_NAMES | SEAFOOD_NAMES

VEGETARIAN_FORBIDDEN = ANIMAL_NAMES

# 用户自然语言排除词 → 菜谱 tags 映射，覆盖类别词（"面"≠食材名，需要映射到标签）。
# 键是用户可能说的词，值是菜谱 tags 里会出现的标签。
_EXCLUDE_TAG_MAP: dict[str, list[str]] = {
    "面": ["面食", "汤面", "面片"],
    "面条": ["面食", "汤面", "面片"],
    "面食": ["面食", "汤面", "面片"],
    "汤": ["汤羹", "汤菜", "汤面"],
    "汤类": ["汤羹", "汤菜", "汤面"],
    "粥": ["粥"],
    "肉": ["肉类"],
    "鱼": ["鱼类", "海鲜", "水产"],
    "蛋": ["蛋类"],
    "虾": ["海鲜", "水产"],
    "辣": ["辛辣"],
}

VEGAN_FORBIDDEN = ANIMAL_NAMES | {"鸡蛋", "鸭蛋", "鹌鹑蛋", "牛奶", "酸奶", "奶油", "奶酪", "黄油", "蜂蜜"}

ALLERGEN_INGREDIENT_HINTS = {
    "gluten": ["面条", "馒头", "面包", "面粉", "饼干", "年糕", "油条", "淀粉"],
    "soy": ["豆腐", "豆腐干", "豆腐皮", "腐竹", "豆浆", "黄豆", "毛豆", "豆芽"],
    "egg": ["鸡蛋", "鸭蛋", "鹌鹑蛋"],
    "milk": ["牛奶", "酸奶", "奶油", "奶酪", "黄油"],
    "fish": ["三文鱼", "草鱼", "鲈鱼", "鲤鱼", "鲫鱼", "鳕鱼", "带鱼", "大黄花鱼"],
    "crustacean": ["虾仁", "虾皮", "虾米", "螃蟹", "河蟹"],
}


def _sub_recipe_ids(db_stmt_ingredients):
    return db_stmt_ingredients


def _missing_cookware(recipe: Recipe, cookware: list[str] | None) -> set[str]:
    available = {str(name).strip() for name in (cookware or []) if str(name).strip()}
    # 空档案表示不限；菜谱未声明厨具时不追加要求。
    if not available:
        return set()
    required = {name.strip() for name in load_cookware(recipe.cookware) if name.strip()}
    return required - available


async def fetch_candidates(
    db: AsyncSession,
    allergen_codes: list[str] | None = None,
    dislikes: list[str] | None = None,
    diet_type: str = "normal",
    max_minutes: int | None = None,
    category: str | None = None,
    cuisine: str | None = None,
    taste: str | None = None,
    exclude: list[str] | None = None,
    cookware: list[str] | None = None,
) -> list[Recipe]:
    """SQL 层硬约束过滤 + 软条件筛选，厨具在读取后校验"""
    allergen_codes = allergen_codes or []
    dislikes = dislikes or []
    exclude = [str(x).strip() for x in (exclude or []) if str(x).strip()]

    stmt = select(Recipe).options(
        selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
    )

    if category:
        stmt = stmt.where(Recipe.category == category)
    if cuisine:
        stmt = stmt.where(Recipe.cuisine == cuisine)
    if max_minutes:
        stmt = stmt.where(Recipe.minutes <= max_minutes)
    if taste:
        stmt = stmt.where(Recipe.tags.like(f"%{taste}%"))

    # 过敏原：菜品里含有任一命中过敏原代码的食材 → 排除
    if allergen_codes:
        conditions = [
            Ingredient.allergen_codes.like(f'%"{code}"%') for code in allergen_codes
        ]
        sub = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(or_(*conditions))
        )
        stmt = stmt.where(Recipe.id.notin_(sub))

    # 忌口食材
    if dislikes:
        sub = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(Ingredient.name.in_(dislikes))
        )
        stmt = stmt.where(Recipe.id.notin_(sub))

    # 本次请求的排除项（如「不吃牛肉」）：菜名或食材命中即剔除
    if exclude:
        pattern_hit = []
        for term in exclude:
            pattern_hit.append(Ingredient.name.like(f"%{term}%"))
            pattern_hit.append(Ingredient.aliases.like(f"%{term}%"))
        sub = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(or_(*pattern_hit))
        )
        stmt = stmt.where(Recipe.id.notin_(sub))
        stmt = stmt.where(~or_(*[Recipe.name.like(f"%{term}%") for term in exclude]))

    # 素食 / 纯素
    if diet_type == "vegetarian":
        sub = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(Ingredient.name.in_(VEGETARIAN_FORBIDDEN))
        )
        stmt = stmt.where(Recipe.id.notin_(sub))
    elif diet_type == "vegan":
        sub = (
            select(RecipeIngredient.recipe_id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(Ingredient.name.in_(VEGAN_FORBIDDEN))
        )
        stmt = stmt.where(Recipe.id.notin_(sub))

    stmt = stmt.order_by(Recipe.id)
    recipes = list((await db.execute(stmt)).scalars().all())
    # 读取 JSON 后检查完整子集，不依赖 SQLite JSON 扩展或任一命中的 LIKE。
    if cookware:
        recipes = [recipe for recipe in recipes if not _missing_cookware(recipe, cookware)]
    # Python 层补：排除词命中菜谱标签（SQLite JSON 扩展不可靠，别赌 LIKE）。
    if exclude:
        import json as _json

        target_tags: set[str] = set()
        for term in exclude:
            target_tags.add(term)
            target_tags.update(_EXCLUDE_TAG_MAP.get(term, []))
        if target_tags:
            recipes = [
                recipe for recipe in recipes
                if not (target_tags & set(_json.loads(recipe.tags or "[]")))
            ]
    return recipes


def second_check(recipe: Recipe, tags: dict) -> list[str]:
    """输出前二次校验，返回违规原因（为空表示通过）"""
    problems: list[str] = []
    allergen_codes = set(tags.get("allergen_codes") or [])
    dislikes = set(tags.get("dislikes") or [])
    diet_type = tags.get("diet_type") or "normal"
    missing = _missing_cookware(recipe, tags.get("cookware"))
    if missing:
        problems.append(f"缺少所需厨具「{'、'.join(sorted(missing))}」")

    for ri in recipe.ingredients:
        ing = ri.ingredient
        if dislikes and ing.name in dislikes:
            problems.append(f"含忌口食材「{ing.name}」")
        if allergen_codes:
            try:
                import json

                codes = set(json.loads(ing.allergen_codes or "[]"))
            except Exception:
                codes = set()
            hit = codes & allergen_codes
            if hit:
                problems.append(f"含过敏原「{ing.name}」({','.join(sorted(hit))})")
        if diet_type in ("vegetarian", "vegan") and ing.name in VEGETARIAN_FORBIDDEN:
            problems.append(f"素食不适用「{ing.name}」")
        if diet_type == "vegan" and ing.name in VEGAN_FORBIDDEN:
            problems.append(f"纯素不适用「{ing.name}」")
    return problems
