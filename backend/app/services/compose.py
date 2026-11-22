"""组合菜：菜谱库未命中时，用食材库组一道家常菜（任务书扩展）

设计原则：
- 菜名识别、主料拆分、调料注入、营养计算全部由程序完成；
- LLM 只负责生成做法表达（见 generate.compose_dish），失败时用固定模板兜底；
- 过敏原、忌口、素食在组装阶段逐项校验，不依赖模型自觉。
"""
import json
import re

from app.services import safety
from app.services.hard_filter import (
    ANIMAL_NAMES,
    VEGAN_FORBIDDEN,
    VEGETARIAN_FORBIDDEN,
)
from app.services.nutrition import calc_nutrition

METHOD_WORDS = (
    "红烧", "清蒸", "凉拌", "爆炒", "小炒", "干煸", "水煮", "清炖", "香煎",
    "炒", "炖", "烧", "煮", "蒸", "拌", "煎", "烤", "焖", "煸", "溜",
)
METHOD_CHARS = set("炒炖烧煮蒸拌煎烤焖煸溜")

BASE_METHOD = {
    "红烧": "红烧",
    "清蒸": "蒸",
    "凉拌": "凉拌",
    "爆炒": "炒",
    "小炒": "炒",
    "干煸": "煸",
    "水煮": "煮",
    "清炖": "炖",
    "香煎": "煎",
}

LEAD_RE = re.compile(
    r"^(?:请问|你好|我想吃|我要吃|想吃|想做个|做一个|做一道|做个|来一份|来个|来点|"
    r"一份|一道|帮我做|教我|我要学)\s*"
)
TAIL_RE = re.compile(
    r"(?:怎么做|咋做|如何做|怎么做才好吃|的做法|做法|怎么炒|怎么炖|怎么烧|"
    r"可以吃吗|好吃吗|是什么|吗)?[\s?？!！。.,，]*$"
)
GENERIC_WORDS = (
    "推荐", "什么", "几道", "炒菜", "来点", "菜谱", "随便", "吃点什么", "吃什么", "有哪些",
)
RECORD_WORDS = (
    "吃了", "喝了", "吃的是", "喝的是", "帮我记", "记一下", "记下", "记到", "记录一下", "记录饮食",
)
SHAPE_SUFFIXES = ("丝", "片", "块", "丁", "条", "末", "段", "粒", "沫")

SEASONING_NAMES = frozenset({
    "盐", "食用油", "油", "酱油", "生抽", "老抽", "醋", "糖", "白糖", "冰糖",
    "料酒", "淀粉", "姜", "蒜", "葱", "花椒", "八角", "胡椒", "鸡精", "味精",
})
EGG_NAMES = frozenset({"鸡蛋", "鸭蛋", "鹌鹑蛋"})

# 菜名里单品/习惯叫法的映射
DISH_ALIASES = {
    "红烧肉": ["五花肉"],
    "土豆丝": ["土豆"],
    "凉拌木耳": ["木耳"],
    "番茄炒蛋": ["番茄", "鸡蛋"],
    "西红柿炒蛋": ["番茄", "鸡蛋"],
    "青椒土豆丝": ["青椒", "土豆"],
    "酸辣土豆丝": ["土豆"],
}
COMPONENT_ALIASES = {
    "蛋": "鸡蛋",
    "肉": "五花肉",
    "肉丝": "猪肉(瘦)",
    "肉片": "猪瘦肉",
    "土豆": "土豆",
    "马铃薯": "土豆",
}

# 做法 → 默认调料（克）
METHOD_SEASONINGS = {
    "炒": [("食用油", 10), ("盐", 2)],
    "炖": [("食用油", 5), ("盐", 2.5)],
    "烧": [("食用油", 10), ("酱油", 10), ("白糖", 5)],
    "红烧": [("食用油", 10), ("酱油", 10), ("白糖", 5)],
    "蒸": [("盐", 2)],
    "煮": [("盐", 2)],
    "拌": [("食用油", 5), ("盐", 1.5), ("醋", 5)],
    "凉拌": [("食用油", 5), ("盐", 1.5), ("醋", 5)],
    "煎": [("食用油", 8), ("盐", 2)],
    "烤": [("食用油", 5), ("盐", 2)],
    "焖": [("食用油", 8), ("盐", 2)],
    "煸": [("食用油", 8), ("盐", 2)],
    "溜": [("食用油", 8), ("盐", 2)],
}

METHOD_MINUTES = {
    "炒": 15, "炖": 45, "烧": 30, "红烧": 35, "煮": 20, "蒸": 20,
    "拌": 10, "凉拌": 10, "煎": 15, "烤": 30, "焖": 35, "煸": 15, "溜": 15,
}

CATEGORY_BY_METHOD = {
    "凉拌": "凉菜",
    "拌": "凉菜",
    "蒸": "家常菜",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def detect_method(text: str) -> str | None:
    for word in METHOD_WORDS:
        if word in (text or ""):
            return word
    return None


def base_method(method: str | None) -> str:
    method = method or "炒"
    if method in BASE_METHOD:
        return BASE_METHOD[method]
    return method if method in METHOD_CHARS else "炒"


def extract_dish_name(message: str) -> str | None:
    """从一句话里取出“什么炒什么 / 什么炖什么”的菜名，取不到返回 None"""
    text = message or ""
    if not text.strip() or any(word in text for word in RECORD_WORDS):
        return None
    text = _norm(text)
    text = LEAD_RE.sub("", text)
    text = TAIL_RE.sub("", text).strip("，,。.！!？?、")
    if not 2 <= len(text) <= 20:
        return None
    if detect_method(text) is None:
        return None
    if any(word in text for word in GENERIC_WORDS):
        return None
    # 只说了“炒”或“炖”这种动词，不算菜名
    if text in METHOD_WORDS:
        return None
    return text


def resolve_ingredient(name: str, index: dict):
    """名称 → 食材库条目：精确名/别名 → 去形态后缀 → 常见叫法 → 最长包含匹配"""
    name = _norm(name)
    if not name:
        return None
    if name in index:
        return index[name]

    for suffix in SHAPE_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            base = name[: -len(suffix)]
            if base in index:
                return index[base]
            mapped = COMPONENT_ALIASES.get(base)
            if mapped and mapped in index:
                return index[mapped]

    mapped = COMPONENT_ALIASES.get(name)
    if mapped and mapped in index:
        return index[mapped]

    best = None
    for key, food in index.items():
        if len(key) >= 2 and key in name and (best is None or len(key) > len(best[0])):
            best = (key, food)
    return best[1] if best else None


def _scan_names(text: str, index: dict) -> list[str]:
    """在一整串里从左到右扫描食材名，取最长匹配，保持出现顺序"""
    text = _norm(text)
    names: list[str] = []
    position = 0
    while position < len(text):
        best = None
        for key in index:
            if len(key) >= 2 and text.startswith(key, position):
                if best is None or len(key) > len(best):
                    best = key
        if best:
            food = index[best]
            if food.name not in names:
                names.append(food.name)
            position += len(best)
        else:
            position += 1
    return names


def split_components(dish: str, index: dict) -> list[str]:
    """把菜名拆成主料名，返回食材库里的规范名"""
    dish = _norm(dish)
    if not dish:
        return []

    if dish in DISH_ALIASES:
        resolved = [resolve_ingredient(name, index) for name in DISH_ALIASES[dish]]
        names = [food.name for food in resolved if food]
        if names:
            return names

    for word in METHOD_WORDS:
        if word not in dish:
            continue
        parts = [part for part in dish.split(word) if part]
        resolved = [resolve_ingredient(part, index) for part in parts]
        names = [food.name for food in resolved if food]
        if len(names) >= 2:
            return names
        if len(names) == 1 and len(parts) == 1:
            return names
        break

    return _scan_names(dish, index)


def default_grams(name: str, index: dict | None = None) -> float:
    if name in ANIMAL_NAMES:
        return 150.0
    if name in EGG_NAMES:
        return 100.0
    if "豆腐" in name:
        return 200.0
    food = index.get(name) if index else None
    if food is not None and (food.kcal or 0) < 150 and (food.protein or 0) < 10:
        return 200.0
    return 100.0


def template_steps(method: str, components: list[str]) -> list[str]:
    mains = "、".join(components[:3]) or "主料"
    if method == "凉拌":
        return [
            f"把{mains}洗净切好，需要焯水的先焯一下，沥干放凉。",
            "加盐、醋和少量油拌匀。",
            "静置片刻入味即可。",
        ]
    if method == "炖":
        return [
            f"把{mains}切块，肉类先焯水去浮沫。",
            "锅中放少量油，下主料翻炒出香味。",
            "加清水没过食材，小火炖至软烂。",
            "加盐调味后出锅。",
        ]
    if method == "蒸":
        return [
            f"把{mains}处理干净，切好装盘。",
            "水开后上锅蒸熟。",
            "出锅前撒少量盐调味。",
        ]
    if method == "煮":
        return [
            f"把{mains}洗净切好。",
            "锅中加水烧开，先下耐煮的主料。",
            "煮熟后加盐调味即可。",
        ]
    if method == "煎":
        return [
            f"把{mains}切片，擦干表面水分。",
            "平底锅放少量油，中小火两面煎熟。",
            "出锅前撒少量盐调味。",
        ]
    if method == "烤":
        return [
            f"把{mains}切好，拌少量油和盐。",
            "铺在烤盘上，烤箱烤至熟透。",
            "取出稍放凉即可。",
        ]
    if method in ("红烧", "烧"):
        return [
            f"把{mains}切块，肉类先焯水。",
            "锅中放油，下主料煎至表面微黄。",
            "加酱油和少量糖，添水没过食材，中小火烧至入味。",
            "收汁后出锅。",
        ]
    if method == "焖":
        return [
            f"把{mains}切块备用。",
            "锅中放油，下主料翻炒。",
            "加少量水，盖盖焖至熟软。",
            "加盐调味后出锅。",
        ]
    return [
        f"把{mains}洗净切好，肉类切片。",
        "热锅放油，先把肉类炒至变色。",
        "加入蔬菜大火快炒。",
        "加盐调味，翻炒均匀后出锅。",
    ]


def rule_spec(dish: str, index: dict) -> dict:
    """不依赖模型的组合方案"""
    method_word = detect_method(dish) or "炒"
    method = base_method(method_word)
    components = split_components(dish, index)
    ingredients = [
        {"name": name, "grams": default_grams(name, index)} for name in components
    ]
    return {
        "name": dish,
        "method": method_word,
        "servings": 1,
        "minutes": METHOD_MINUTES.get(method, 20),
        "ingredients": ingredients,
        "steps": template_steps(method, components),
        "description": f"{dish}的家常做法。",
        "_min_mains": 1 if len(components) < 2 else 2,
    }


def _violations(food, tags: dict) -> list[str]:
    problems: list[str] = []
    dislikes = set(tags.get("dislikes") or [])
    allergen_codes = set(tags.get("allergen_codes") or [])
    diet_type = tags.get("diet_type") or "normal"

    if dislikes and food.name in dislikes:
        problems.append(f"含忌口食材「{food.name}」")
    if allergen_codes:
        try:
            codes = set(json.loads(food.allergen_codes or "[]"))
        except (json.JSONDecodeError, TypeError):
            codes = set()
        hit = codes & allergen_codes
        if hit:
            problems.append(f"含过敏原「{food.name}」")
    if diet_type in ("vegetarian", "vegan") and food.name in VEGETARIAN_FORBIDDEN:
        problems.append(f"素食不适用「{food.name}」")
    if diet_type == "vegan" and food.name in VEGAN_FORBIDDEN:
        problems.append(f"纯素不适用「{food.name}」")
    return problems


def build_dish(
    spec: dict,
    index: dict,
    tags: dict | None = None,
    servings: int = 1,
    min_mains: int = 2,
) -> dict | None:
    """按组合方案生成卡片与营养；主料不足或全部被安全规则拦下时返回 None"""
    tags = tags or {}
    method = base_method(spec.get("method"))
    issues: list[str] = []

    resolved: list[tuple[object, float]] = []
    seen: set[str] = set()
    for item in spec.get("ingredients") or []:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("name") or "").strip()
        if not raw:
            continue
        food = resolve_ingredient(raw, index)
        if food is None:
            issues.append(f"食材「{raw}」不在食材库")
            continue
        if food.name in seen:
            continue
        try:
            grams = float(item.get("grams"))
        except (TypeError, ValueError):
            grams = default_grams(food.name, index)
        if not 0 < grams <= 1000:
            grams = default_grams(food.name, index)
        seen.add(food.name)
        resolved.append((food, grams))

    kept: list[tuple[object, float]] = []
    for food, grams in resolved:
        problems = _violations(food, tags)
        if problems:
            issues.extend(problems)
            continue
        kept.append((food, grams))

    mains = [row for row in kept if row[0].name not in SEASONING_NAMES]
    if len(mains) < min_mains:
        return None

    for name, grams in METHOD_SEASONINGS.get(method, []):
        food = index.get(name)
        if food is not None and food.name not in seen and not _violations(food, tags):
            seen.add(food.name)
            kept.append((food, float(grams)))

    nutrition_db = {
        food.name: {
            "kcal": food.kcal,
            "protein": food.protein,
            "fat": food.fat,
            "carbs": food.carbs,
            "fiber": food.fiber,
            "sodium": food.sodium,
            "edible_rate": food.edible_rate,
        }
        for food, _grams in kept
    }
    calc_items = [{"name": food.name, "grams": grams} for food, grams in kept]
    nutrition = calc_nutrition(calc_items, servings, nutrition_db)

    raw_steps = spec.get("steps") or template_steps(
        method, [food.name for food, _ in mains]
    )
    steps: list[str] = []
    for step in raw_steps:
        text = _norm(step)
        if not text or safety.check_banned_words(text) or safety.is_medical_question(text):
            continue
        steps.append(text)
        if len(steps) >= 8:
            break
    if not steps:
        steps = template_steps(method, [food.name for food, _ in mains])

    description = _norm(spec.get("description") or "")
    if (
        not description
        or safety.check_banned_words(description)
        or safety.is_medical_question(description)
    ):
        description = f"{spec.get('name') or ''}的家常做法。".lstrip("的")

    mains_label = "、".join(food.name for food, _ in mains[:3])
    card = {
        "type": "composed",
        "name": str(spec.get("name") or "").strip() or "家常组合菜",
        "category": CATEGORY_BY_METHOD.get(method, "家常菜"),
        "minutes": int(spec.get("minutes") or METHOD_MINUTES.get(method, 20)),
        "servings": int(servings),
        "nutrition": nutrition,
        "ingredients": [
            {"name": food.name, "grams": round(grams, 1)} for food, grams in kept
        ],
        "steps": steps,
        "description": description,
        "reason": f"按家常{method}做法把{mains_label}配在一起，营养按食材用量计算",
        "reason_source": "composed",
        "ai_generated": True,
    }
    return {"card": card, "nutrition": nutrition, "issues": issues}
