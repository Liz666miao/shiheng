"""模型侧生成模块（只做理解与表达，不做计算）

- T-02 需求结构化解析
- U-08 推荐理由（只引用结构化字段，返回 used_fields）
- U-11 营养解读
- U-13 文本食谱抽取
每个函数都有确定性兜底，模型失败不影响主链路。
"""
import json
import re

from app.common.logger import logger
from app.external.llm import doubao
from pydantic import ValidationError

from app.schemas.agent import (
    AgentRequirement,
    ComposedDish,
    ExtractedRecipe,
    ParsedRequirement,
)
from app.services import safety
from app.services.verify import allowed_values_from_nutrition, has_unit_confusion, verify_numbers

CONDITION_TOOL = {
    "type": "function",
    "function": {
        "name": "set_recipe_requirement",
        "description": "记录从用户话语中解析出的用餐需求",
        "parameters": {
            "type": "object",
            "properties": {
                "meal_type": {"type": "string", "enum": ["breakfast", "lunch", "dinner", "snack"]},
                "taste": {"type": "string", "description": "清淡/辣/酸甜/下饭/甜鲜/微辣"},
                "cuisine": {"type": "string"},
                "category": {"type": "string", "description": "家常菜/主食/凉菜/汤羹"},
                "max_minutes": {"type": "integer"},
                "ingredients_have": {"type": "array", "items": {"type": "string"}},
                "exclude": {"type": "array", "items": {"type": "string"}},
                "protein_min": {"type": "number", "description": "每份蛋白质最低克数：高蛋白=20，带肉/肉菜=15，只说蛋白质=15"},
                "meat_only": {"type": "boolean", "description": "用户明确说带肉/想吃肉/荤菜时为 true"},
                "fiber_min": {"type": "number", "description": "每份膳食纤维最低克数：要通便/高纤维=3"},
                "vitamin_c_min": {"type": "number", "description": "每份维生素C最低毫克数：补维C/免疫力=30"},
                "vitamin_a_min": {"type": "number", "description": "每份维生素A最低微克数：护眼/补维A=300"},
                "calcium_min": {"type": "number", "description": "每份钙最低毫克数：补钙=200"},
                "iron_min": {"type": "number", "description": "每份铁最低毫克数：补铁=4"},
                "servings": {"type": "integer"},
                "need_clarify": {"type": "boolean"},
                "question": {"type": "string"},
                "options": {"type": "array", "items": {"type": "string"}},
            },
            "required": [],
        },
    },
}

VALID_TASTES = {"清淡", "辣", "酸甜", "下饭", "甜鲜", "微辣"}
VALID_CATEGORIES = {"家常菜", "主食", "凉菜", "汤羹"}

PARSE_SYSTEM = """你是中文菜谱需求解析器。把用户这句话解析成结构化条件，调用 set_recipe_requirement。
规则：
1. 只提取用户明确表达的条件，没提到的不填。
2. 用户信息不足（如“随便推荐点”）时 need_clarify=true，并用一句话追问，同时给 2~3 个 options。
3. taste 只能从：清淡、辣、酸甜、下饭、甜鲜、微辣 中选；category 只能从：家常菜、主食、凉菜、汤羹 中选。
4. 用户明确说“不吃/不要”的食材可以加入 exclude，只增加本次排除条件，不能删除或修改服务端过敏原档案。
5. 已确认条件会附在末尾，不要重复追问。
6. 用户要“高蛋白/增肌”时 protein_min=20；要“带肉/肉菜/荤菜”或只说“蛋白质”时 protein_min=15。
7. 膳食纤维/通便填 fiber_min=3；补维C/免疫力填 vitamin_c_min=30；护眼/补维A填 vitamin_a_min=300；补钙填 calcium_min=200；补铁填 iron_min=4。用户只说“维生素”没指定种类时，只填 vitamin_c_min=30。"""


def keyword_requirement(message: str) -> dict:
    """模型不可用时的兜底解析"""
    cond: dict = {}
    if any(w in message for w in ("清淡", "少油", "不辣", "养胃", "清爽")):
        cond["taste"] = "清淡"
    elif "辣" in message:
        cond["taste"] = "辣"
    elif any(w in message for w in ("酸", "甜")):
        cond["taste"] = "酸甜"

    minute = re.search(r"(\d{1,3})\s*(分钟|min)", message)
    if minute:
        cond["max_minutes"] = int(minute.group(1))
    elif any(w in message for w in ("快手", "省时", "简单点", "来不及", "快")):
        cond["max_minutes"] = 20

    # 肉/蛋白诉求：直接映射成每份蛋白质下限，避免再按“清淡”筛出一堆素菜。
    if any(w in message for w in ("带肉", "有肉", "肉菜", "想吃肉", "来点肉", "荤菜", "肉食")):
        cond["protein_min"] = 15
        cond["meat_only"] = True
    elif any(w in message for w in ("高蛋白", "增肌", "健身", "补蛋白")):
        cond["protein_min"] = 20
    elif any(w in message for w in ("蛋白质", "蛋白")):
        cond["protein_min"] = 15

    # 维生素/矿物质：按每份下限做确定性过滤，模型漏抽时由这里补齐。
    if any(w in message for w in ("膳食纤维", "纤维素", "粗纤维", "通便", "便秘", "肠道")):
        cond["fiber_min"] = 3
    if any(w in message for w in ("维生素C", "维C")):
        cond["vitamin_c_min"] = 30
    if any(w in message for w in ("维生素A", "维A", "护眼", "明目")):
        cond["vitamin_a_min"] = 300
    if any(w in message for w in ("补钙", "钙")):
        cond["calcium_min"] = 200
    if any(w in message for w in ("补铁", "缺铁", "铁元素", "贫血")):
        cond["iron_min"] = 4
    # 只说“维生素”没说种类：按最常见的维C处理，避免多重严苛条件把结果筛空。
    if "维生素" in message and "vitamin_c_min" not in cond and "vitamin_a_min" not in cond:
        cond["vitamin_c_min"] = 30

    if "汤" in message:
        cond["category"] = "汤羹"
    elif "凉菜" in message or "凉拌" in message:
        cond["category"] = "凉菜"
    elif any(w in message for w in ("主食", "盖饭", "炒饭", "面")):
        cond["category"] = "主食"

    for c in ("川菜", "粤菜", "江浙", "家常"):
        if c in message:
            cond["cuisine"] = c
    if any(w in message for w in ("早餐", "早饭")):
        cond["meal_type"] = "breakfast"
    elif any(w in message for w in ("午餐", "午饭", "中午")):
        cond["meal_type"] = "lunch"
    elif any(w in message for w in ("晚餐", "晚饭", "晚上")):
        cond["meal_type"] = "dinner"
    # “有没有”不是“手头有”，否则会把问句当成已有食材。
    have = re.search(r"(?<!没)(?:家里有|手头有|现有|剩下|有(?!没有))([^，。；]{1,80})", message)
    if have:
        phrase = re.split(r"能做|可以做|做什么|怎么做", have.group(1))[0]
        cond["ingredients_have"] = [s.strip() for s in re.split(r"[、和及与,]", phrase) if s.strip()]
    excluded = re.search(
        r"(?:不吃|不要|不能吃|不想吃|吃腻了|厌烦了|不想要)([^，。；！!?！?]{1,80})", message
    )
    if excluded:
        cond["exclude"] = [s.strip() for s in re.split(r"[、和及与,]", excluded.group(1)) if s.strip()]
    return cond


def _merge(base: dict, parsed: dict) -> dict:
    merged = {}
    for source in (base, parsed):
        try:
            valid = AgentRequirement.model_validate(source or {}).model_dump(exclude_none=True)
        except ValidationError:
            continue
        merged.update({key: value for key, value in valid.items() if value not in ("", [])})
    return merged


async def parse_requirement(
    message: str,
    history: list[dict],
    base: dict,
    tags: dict,
) -> dict:
    """T-02：返回 {requirement, source, need_clarify, question, options, llm_failed}"""
    parsed: dict = {}
    llm_failed = False

    if doubao.available:
        messages = [{"role": "system", "content": PARSE_SYSTEM}]
        for item in (history or [])[-6:]:
            role = item.get("role")
            content = item.get("content")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        prompt = message
        if base:
            prompt += f"\n（已确认条件：{json.dumps(base, ensure_ascii=False)}）"
        messages.append({"role": "user", "content": prompt})

        result = await doubao.chat(
            messages, temperature=0.1, max_tokens=300,
            tools=[CONDITION_TOOL], tool_choice="auto",
        )
        if result.get("error"):
            llm_failed = True
        else:
            calls = result.get("tool_calls") or []
            if calls:
                try:
                    parsed = ParsedRequirement.model_validate_json(calls[0]["function"]["arguments"]).model_dump(exclude_none=True)
                except (KeyError, IndexError, TypeError, ValidationError) as exc:
                    logger.warning(f"需求解析失败: {exc}")
                    llm_failed = True

    source = "model" if parsed else "keyword"
    if not parsed:
        parsed = keyword_requirement(message)
    else:
        # 模型可能漏掉“带肉/高蛋白/补维生素”这类明确诉求，用关键词兜底补齐。
        kw = keyword_requirement(message)
        for key in (
            "protein_min", "meat_only", "fiber_min",
            "vitamin_c_min", "vitamin_a_min", "calcium_min", "iron_min",
        ):
            if key not in parsed and kw.get(key):
                parsed[key] = kw[key]

    # “鸡肉类”这类回答可能被模型误读成忌口，只有明确否定词才允许写 exclude。
    if parsed.get("exclude") and not any(
        w in message for w in ("不吃", "不要", "不能吃", "不想吃", "吃腻了", "厌烦了", "不想要", "忌口", "过敏", "避免")
    ):
        parsed.pop("exclude", None)

    merged = _merge(base, parsed)
    has_condition = any(
        merged.get(k) for k in ("taste", "category", "cuisine", "max_minutes",
                                "ingredients_have", "meal_type", "exclude", "protein_min",
                                "fiber_min", "vitamin_c_min", "vitamin_a_min",
                                "calcium_min", "iron_min")
    )
    need_clarify = (bool(parsed.get("need_clarify")) or not has_condition) and not llm_failed

    return {
        "requirement": merged,
        "source": source,
        "need_clarify": need_clarify,
        "question": (parsed.get("question") or "").strip(),
        "options": parsed.get("options") or [],
        "llm_failed": llm_failed,
    }


# ---------------------------------------------------------------- 推荐理由

REASON_SYSTEM = """你是菜谱推荐理由生成器。根据给定的结构化字段，为每道菜写 1~2 句中文推荐理由。
硬性规则：
1. 只能引用输入里给出的字段和数值，不得引入表外信息，不得编造数值。
2. 提到营养数值时必须与输入完全一致，并且一律按“每份”表述。
3. 禁止出现“每100g”“每100克”这类换算口径——输入里没有这个数据。
4. 不出现治疗、疗效、药物、剂量等医疗用语。
5. 输出 JSON：{"items":[{"recipe_id":1,"reasons":["..."],"used_fields":["kcal"]}]}"""


def template_reason(item: dict, requirement: dict) -> str:
    parts = []
    if requirement.get("taste"):
        parts.append(f"口味{requirement['taste']}")
    if requirement.get("max_minutes"):
        parts.append(f"{item.get('minutes', '')} 分钟能做好")
    nutrition = item.get("nutrition") or {}
    if nutrition.get("kcal") is not None:
        parts.append(f"每份约 {round(nutrition['kcal'], 1)} kcal")
    if nutrition.get("protein") is not None:
        parts.append(f"蛋白质 {round(nutrition['protein'], 1)} g")
    if item.get("missing"):
        parts.append("还缺：" + "、".join(item["missing"][:3]))
    return "，".join([p for p in parts if p]) or "符合当前条件，可以试试。"


async def generate_reasons(items: list[dict], requirement: dict) -> dict:
    """
    返回 {recipe_id: {"reasons": [...], "used_fields": [...]}}，失败时用模板
    只传结构化字段，不传用户原话中的敏感信息
    """
    fallback = {
        str(item["recipe_id"]): {
            "reasons": [template_reason(item, requirement)],
            "used_fields": ["minutes", "nutrition"],
            "source": "template",
        }
        for item in items
    }
    if not doubao.available or not items:
        return fallback

    payload = []
    for item in items:
        payload.append(
            {
                "recipe_id": item["recipe_id"],
                "name": item.get("name"),
                "minutes": item.get("minutes"),
                "tags": item.get("tags"),
                "category": item.get("category"),
                "nutrition": {
                    k: v
                    for k, v in (item.get("nutrition") or {}).items()
                    if k in (
                        "kcal", "protein", "fat", "carbs", "fiber", "sodium",
                        "vitamin_a", "vitamin_b1", "vitamin_b2", "vitamin_c", "vitamin_e",
                        "calcium", "iron", "zinc", "selenium", "potassium", "coverage",
                    )
                },
                "missing": item.get("missing") or [],
            }
        )
    user_content = json.dumps(
        {"requirement": requirement, "recipes": payload}, ensure_ascii=False
    )
    result = await doubao.chat(
        [
            {"role": "system", "content": REASON_SYSTEM},
            {"role": "user", "content": user_content},
        ],
        temperature=0.4,
        max_tokens=900,
        response_format={"type": "json_object"},
    )
    if result.get("error") or not result.get("content"):
        return fallback

    try:
        data = json.loads(result["content"])
    except json.JSONDecodeError:
        return fallback

    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return fallback
    allowed_map = {
        str(item["recipe_id"]): allowed_values_from_nutrition(item.get("nutrition") or {})
        + ([float(item["minutes"])] if isinstance(item.get("minutes"), (int, float)) else [])
        for item in items
    }
    out = dict(fallback)
    for entry in data.get("items") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("reasons"), list):
            continue
        rid = str(entry.get("recipe_id"))
        reasons = [str(r).strip() for r in (entry.get("reasons") or []) if str(r).strip()]
        if rid not in allowed_map or not reasons:
            continue
        # 数值校验：理由里的数字必须能在工具结果里找到
        text = " ".join(reasons)
        if has_unit_confusion(text):
            continue
        if not verify_numbers(text, allowed_map[rid])["pass"] or safety.check_banned_words(text) or safety.is_medical_question(text):
            continue
        out[rid] = {
            "reasons": reasons,
            "used_fields": [f for f in (entry.get("used_fields") or []) if isinstance(f, str) and f in {"nutrition", "kcal", "protein", "fat", "carbs", "fiber", "sodium", "coverage", "minutes", "tags", "missing", "category"}],
            "source": "model",
        }
    return out


# ---------------------------------------------------------------- 营养解读

INTERPRET_SYSTEM = """你是营养解读助手。根据给定的确定性计算结果写 2~3 段通俗解读与调整建议。
硬性规则：
1. 只能引用给定数值，不得编造或换算成新数值。
2. 不出现治疗、疗效、药物、剂量等医疗用语，不下疾病结论。
3. 每段给 used_fields，列出该段引用了哪些字段。
4. 输出 JSON：{"blocks":[{"text":"...","used_fields":["kcal"]}]}"""


def template_interpret(nutrition: dict, compare: dict, flags: list[dict]) -> list[dict]:
    blocks = []
    if nutrition.get("kcal") is not None:
        text = f"当前计算结果约 {round(nutrition['kcal'], 1)} kcal"
        if nutrition.get("protein") is not None:
            text += f"，蛋白质 {round(nutrition['protein'], 1)} g"
        text += "。"
        blocks.append({"text": text, "used_fields": ["kcal", "protein"]})
    if flags:
        blocks.append(
            {"text": "；".join(f["detail"] for f in flags), "used_fields": ["sodium", "fat"]}
        )
    ratios = (compare or {}).get("ratios") or {}
    if ratios.get("kcal") is not None:
        blocks.append(
            {
                "text": f"相当于每日能量目标的 {round(ratios['kcal'] * 100, 1)}%，可结合全天饮食安排调整。", 
                "used_fields": ["kcal"],
            }
        )
    return blocks


async def interpret_nutrition(nutrition: dict, compare: dict, flags: list[dict]) -> list[dict]:
    fallback = template_interpret(nutrition, compare, flags)
    if not doubao.available:
        return [dict(b, source="template") for b in fallback]

    payload = {
        "nutrition": {k: v for k, v in nutrition.items() if k != "warnings"},
        "compare": compare,
        "flags": [f.get("label") for f in flags],
    }
    result = await doubao.chat(
        [
            {"role": "system", "content": INTERPRET_SYSTEM},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        temperature=0.4,
        max_tokens=600,
        response_format={"type": "json_object"},
    )
    if result.get("error") or not result.get("content"):
        return [dict(b, source="template") for b in fallback]
    try:
        data = json.loads(result["content"])
    except json.JSONDecodeError:
        return [dict(b, source="template") for b in fallback]

    if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
        return [dict(b, source="template") for b in fallback]
    allowed = allowed_values_from_nutrition(nutrition)
    allowed.extend(v * 100 for v in ((compare or {}).get("ratios") or {}).values() if isinstance(v, (int, float)))
    blocks = []
    for block in data.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        text = str(block.get("text") or "").strip()
        if not text:
            continue
        if not verify_numbers(text, allowed)["pass"] or has_unit_confusion(text) or safety.check_banned_words(text) or safety.is_medical_question(text):
            continue
        blocks.append(
            {"text": text, "used_fields": block.get("used_fields") or [], "source": "model"}
        )
    return blocks or [dict(b, source="template") for b in fallback]


# ---------------------------------------------------------------- 现有食材抽取

EXTRACT_INGREDIENTS_SYSTEM = """从用户这句话里找出他手头有的食材名称。
规则：
1. 只抽取原话中明确出现的食材，原样输出，不补充、不建议、不添加调料。
2. 不要输出菜名或口味词。
输出 JSON：{"items":["鸡胸肉","西兰花"]}"""


async def extract_ingredients(message: str) -> list[dict]:
    """A2 用：严格抽取，回填前再做原话子串校验，防止模型补充不存在的东西"""
    if not doubao.available:
        return []
    result = await doubao.chat(
        [
            {"role": "system", "content": EXTRACT_INGREDIENTS_SYSTEM},
            {"role": "user", "content": message[:300]},
        ],
        temperature=0.0,
        max_tokens=200,
        response_format={"type": "json_object"},
    )
    if result.get("error") or not result.get("content"):
        return []
    try:
        data = json.loads(result["content"])
    except json.JSONDecodeError:
        return []

    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return []
    items = []
    seen = set()
    for name in data.get("items") or []:
        name = str(name).strip()
        if not name or name in seen:
            continue
        if name not in message:  # 原话里没有的，一律丢掉
            logger.info(f"丢弃模型补充的食材: {name}")
            continue
        seen.add(name)
        items.append({"name": name, "amount": None, "unit": "适量"})
    return items


# ---------------------------------------------------------------- 文本食谱抽取

EXTRACT_SYSTEM = """你是食谱文本抽取器。从用户粘贴的食谱里抽取菜名、份数和食材。
规则：
1. raw 只能是食材名称本身，绝对不要把数字和单位写进 raw。
2. 用量拆成 qty（数字）和 unit（克/g/毫升/个/只/片/勺）。没有写用量时 qty 留空、unit 填“适量”。
3. 不要猜测文本里没有的内容。
正确示例：{"name":"西兰花炒鸡胸肉","servings":2,"items":[{"raw":"鸡胸肉","qty":200,"unit":"克"},{"raw":"西兰花","qty":300,"unit":"克"}]}
输出 JSON：{"name":"","servings":2,"items":[]}"""

AMOUNT_IN_NAME_RE = re.compile(
    r"^(.+?)\s*(\d+(?:\.\d+)?)\s*(克|千克|公斤|g|kg|毫升|ml|个|只|片|勺|汤匙|茶匙|斤|两)$",
    re.IGNORECASE,
)


def _extract_recipe_by_rule(text: str) -> dict:
    items = []
    pattern = r"([\u4e00-\u9fff]{1,20})\s*(\d+(?:\.\d+)?)\s*(千克|公斤|毫升|汤匙|茶匙|kg|ml|克|g|个|只|片|勺|斤|两)"
    # 不是食材、但容易被正则当成名字的量词/副词（否则"约300克"会抽出食材"约"）
    stopwords = {"约", "大概", "左右", "大约", "差不多", "少许", "适量", "共", "分成", "做成", "蒸", "煮", "烤", "焖"}
    for match in re.finditer(pattern, text, re.IGNORECASE):
        name = re.sub(r"^(?:我用|用了|我有|食材|加入|有|和|及|与)+", "", match.group(1))
        if not name or name in stopwords:
            continue
        items.append({"name": name, "amount": float(match.group(2)), "unit": match.group(3)})
    servings = re.search(r"(?:分成|共|做成)?\s*(\d{1,2})\s*份", text)
    count = int(servings.group(1)) if servings else 2
    return {"name": "文本食谱", "servings": count if 1 <= count <= 20 else 2,
            "items": items[:50], "source": "rule" if items else "failed"}


async def extract_recipe_text(text: str) -> dict:
    empty = _extract_recipe_by_rule(text)
    if not doubao.available:
        return empty
    result = await doubao.chat(
        [
            {"role": "system", "content": EXTRACT_SYSTEM},
            {"role": "user", "content": text[:1500]},
        ],
        temperature=0.1,
        max_tokens=800,
        response_format={"type": "json_object"},
    )
    if result.get("error") or not result.get("content"):
        return empty
    try:
        data = json.loads(result["content"])
    except json.JSONDecodeError:
        return empty
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return empty
    prepared = []
    for item in data["items"]:
        if not isinstance(item, dict):
            return empty
        prepared.append({"raw": item.get("raw") or item.get("name") or "", "qty": item.get("qty", item.get("amount")) or None, "unit": item.get("unit") or "适量"})
    try:
        data = ExtractedRecipe.model_validate({**data, "items": prepared}).model_dump()
    except ValidationError:
        return empty
    items = []
    for item in data.get("items") or []:
        raw = str(item.get("raw") or item.get("name") or "").strip()
        if not raw:
            continue
        qty = item.get("qty", item.get("amount"))
        unit = str(item.get("unit") or "").strip()

        # 模型有时把“鸡胸肉200克”整串塞进 raw，这里拆开
        matched = AMOUNT_IN_NAME_RE.match(raw)
        if matched:
            raw = matched.group(1).strip()
            if qty in (None, ""):
                qty = matched.group(2)
            if not unit:
                unit = matched.group(3)

        items.append(
            {
                "name": raw,
                "amount": qty if qty not in ("", None) else None,
                "unit": unit or "适量",
            }
        )
    return {
        "name": str(data.get("name") or "").strip(),
        "servings": int(data.get("servings") or 2),
        "items": items,
        "source": "model" if items else "failed",
    }


# ---------------------------------------------------------------- 组合菜做法

COMPOSE_SYSTEM = """你是家常菜谱助手。菜谱库里没有用户想吃的菜时，用给定食材库里的名称组合出做法。
硬性规则：
1. 主料只能从 allowed_ingredients 里选，不能输出名单外的食材；调料可以用常见调料。
2. 尽量覆盖 must_use 里的食材；至少两种主料（单品名菜可以只有一种）。
3. 克数按 1 人份给合理值：肉类 100~200 克，蔬菜 150~250 克，鸡蛋约 100 克。
4. 步骤 3~6 步，简短可操作；不写治疗、功效、药物、剂量相关内容。
5. 只输出 JSON：
{"name":"菜名","method":"炒","servings":1,"minutes":20,
 "ingredients":[{"name":"土豆","grams":200},{"name":"五花肉","grams":150}],
 "steps":["..."],"description":"一句话说明"}"""


async def compose_dish(
    message: str,
    dish: str,
    names: list[str],
    must_use: list[str] | None = None,
) -> dict | None:
    """让模型组合一道家常菜；失败返回 None，由规则模板兜底"""
    if not doubao.available or not names:
        return None
    payload = {
        "dish": dish,
        "message": (message or "")[:300],
        "allowed_ingredients": names,
        "must_use": [name for name in (must_use or []) if name in names],
    }
    result = await doubao.chat(
        [
            {"role": "system", "content": COMPOSE_SYSTEM},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        temperature=0.5,
        max_tokens=900,
        response_format={"type": "json_object"},
    )
    if result.get("error") or not result.get("content"):
        return None
    try:
        raw = json.loads(result["content"])
    except (json.JSONDecodeError, TypeError):
        return None

    try:
        data = ComposedDish.model_validate(raw).model_dump()
    except ValidationError:
        logger.info("组合菜模型输出未通过结构校验")
        return None

    allowed = set(names)
    items = [item for item in data["ingredients"] if item["name"] in allowed]
    required = [name for name in (must_use or []) if name in allowed]
    if not items or any(name not in {i["name"] for i in items} for name in required):
        return None

    return {**data, "ingredients": items}
