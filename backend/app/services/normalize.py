"""食材标准化（任务书 T-05）

别名表精确匹配 → 未解决项标 unresolved，交给 HC-2 由用户确认。
不做“猜”，避免把不认识的东西静默算进营养。
"""
import json
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ingredient
from app.services.nutrition import to_grams, validate_grams

# 防御性清理：把“鸡胸肉200克”这类写法拆开
AMOUNT_IN_NAME_RE = re.compile(
    r"^(.+?)\s*([+-]?\d+(?:\.\d+)?)\s*(克|千克|公斤|g|kg|毫升|ml|个|只|片|勺|汤匙|茶匙|斤|两)$",
    re.IGNORECASE,
)

# 常备调料：按现有食材找菜时默认视为“已有”
STAPLE_SEASONINGS = {
    "盐",
    "油",
    "食用油",
    "酱油",
    "生抽",
    "老抽",
    "醋",
    "糖",
    "白糖",
    "料酒",
    "淀粉",
    "姜",
    "蒜",
    "葱",
    "花椒",
    "八角",
    "胡椒",
    "鸡精",
    "味精",
}


async def build_food_index(db: AsyncSession) -> tuple[dict[str, Ingredient], list[Ingredient]]:
    """返回 (名称/别名 -> 食材, 全部食材)"""
    foods = list((await db.execute(select(Ingredient))).scalars().all())
    index: dict[str, Ingredient] = {}
    for food in foods:
        index[food.name] = food
        try:
            aliases = json.loads(food.aliases or "[]")
        except json.JSONDecodeError:
            aliases = []
        for alias in aliases:
            alias = str(alias).strip()
            if alias:
                index.setdefault(alias, food)
    return index, foods


def normalize_one(raw: dict, index: dict[str, Ingredient]) -> dict:
    """单项标准化，返回带状态的食材项"""
    name = str(raw.get("name") or raw.get("raw") or "").strip()
    amount = raw.get("amount", raw.get("qty"))
    unit = str(raw.get("unit") or "g").strip()

    matched = AMOUNT_IN_NAME_RE.match(name)
    if matched:
        name = matched.group(1).strip()
        if amount in (None, ""):
            amount = matched.group(2)
        if unit in ("", "g"):
            unit = matched.group(3)

    food = index.get(name)
    if food is None:
        # 去掉“适量/少许”等修饰后再试一次
        cleaned = name.replace("适量", "").replace("少许", "").strip()
        food = index.get(cleaned) if cleaned else None

    # HC-2 只回传 name/grams/status；克数优先，名称与 food_id 仍由服务端确认。
    if raw.get("grams") not in (None, ""):
        grams = validate_grams(raw["grams"])
        amount_value, unit, assumed = grams, "g", False
    elif amount in (None, ""):
        grams, assumed = to_grams(1, "适量", name)
        amount_value, unit = 1.0, "适量"
    else:
        grams, assumed = to_grams(amount, unit, name)
        amount_value = float(amount)
    # 已估算的项目再次标准化时不能因带有 grams 而丢失估算提示。
    assumed = assumed or raw.get("assumed") is True or raw.get("status") == "assumed"
    ignored = raw.get("status") == "ignored"
    status = "ignored" if ignored else (
        "unresolved" if food is None else ("assumed" if assumed else "resolved")
    )
    return {
        "raw": name,
        "name": food.name if food is not None else name,
        "amount": amount_value,
        "unit": unit,
        "grams": grams,
        "food_id": food.id if food is not None and not ignored else None,
        "status": status,
        "assumed": assumed,
    }


def normalize_items(raw_items: list[dict], index: dict[str, Ingredient]) -> list[dict]:
    return [normalize_one(item, index) for item in raw_items]


def unresolved_items(items: list[dict]) -> list[dict]:
    return [item for item in items if item["status"] == "unresolved"]


def assumed_items(items: list[dict]) -> list[dict]:
    return [item for item in items if item.get("assumed") is True or item.get("status") == "assumed"]


def to_calc_input(items: list[dict]) -> list[dict]:
    """保留未匹配与忽略项的质量，以及独立的用量估算标记。"""
    result = []
    for item in items:
        name = str(item.get("name") or item.get("raw") or "").strip()
        if item.get("grams") not in (None, ""):
            grams, assumed = validate_grams(item["grams"]), False
        else:
            amount = item.get("amount", item.get("qty"))
            unit = str(item.get("unit") or "g")
            if amount in (None, ""):
                amount, unit = 1, "适量"
            grams, assumed = to_grams(amount, unit, name)
        result.append({
            "name": name,
            "amount": grams,
            "unit": "g",
            "status": item.get("status", "unresolved"),
            "assumed": assumed or item.get("assumed") is True or item.get("status") == "assumed",
        })
    return result
