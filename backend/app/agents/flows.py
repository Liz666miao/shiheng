"""专家子图（任务书 A1 / A2 / A3 / W1~W4）

每个子图独立编译，由 A0 编排器分发。
人在回路使用 LangGraph interrupt()：节点恢复时会从头重新执行，
因此中断之前只做纯计算，写库放在中断之后并用幂等键。
"""
import math
import re

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents import generate, progress, tools
from app.agents.errors import ConfirmationError
from app.agents.state import AgentState, summarize_requirement
from app.db.database import AsyncSessionLocal
from app.services import compose as compose_service
from app.services import config_store, recipe as recipe_service, safety
from app.services.hard_filter import second_check
from app.services.normalize import build_food_index, to_calc_input
from app.services.nutrition import calc_nutrition
from app.services.profile import get_profile, profile_tags
from app.services.targets import nutrition_fit

def _date_today() -> str:
    from datetime import date

    return date.today().isoformat()


def _join_blocks(blocks: list[dict]) -> str:
    return "\n".join(b["text"] for b in blocks if b.get("text"))


def _nutrition_summary(nutrition: dict) -> str:
    fields = (("kcal", "热量", "kcal"), ("protein", "蛋白质", "g"),
              ("fat", "脂肪", "g"), ("carbs", "碳水", "g"), ("sodium", "钠", "mg"))
    return "，".join(
        f"{label} {round(nutrition[key], 1)} {unit}" if nutrition.get(key) is not None
        else f"{label}数据缺失" for key, label, unit in fields
    )


# ---------------------------------------------------------------- 低钠饮食偏好

async def low_sodium_agent(state: AgentState) -> dict:
    """血压相关的“想吃什么菜”：只按低钠规则挑菜，不做治疗承诺。

    与医疗问题分流：这里不生成任何降压/治疗表述，回复固定附带就医提示。
    """
    await progress.emit("tool", label="正在筛选低钠菜谱")
    tags = state.get("profile_tags") or {}
    requirement = dict(state.get("requirement") or {})
    requirement.setdefault("max_minutes", tags.get("max_minutes"))
    limit = config_store.get_float("low_sodium_mg_per_serving")
    threshold = config_store.get_float("coverage_threshold")

    async with AsyncSessionLocal() as db:
        ranked = await recipe_service.search_scored(
            db, requirement, tags, top_k=40, user_id=state.get("user_id") or "local"
        )

    picked = []
    for item in ranked:
        recipe = item["recipe"]
        nutrition = recipe_service.recipe_nutrition(recipe)
        sodium = nutrition.get("sodium")
        if sodium is None or float(sodium) > limit:
            continue
        if (nutrition.get("coverage") or 0) < threshold:
            continue
        if second_check(recipe, tags):
            continue
        picked.append((float(sodium), item, nutrition))
    # 先出菜（家常菜/凉菜/汤羹），粥面等主食排在后面，更贴合“想吃菜”的需求
    picked.sort(
        key=lambda row: (
            row[1]["recipe"].category == "主食",
            row[0],
            -row[1]["score"],
            row[1]["recipe"].id,
        )
    )

    cards = []
    for _sodium, item, nutrition in picked[:3]:
        card = recipe_service.recipe_to_brief(item["recipe"], nutrition).model_dump()
        card["recipe_id"] = item["recipe"].id
        card["reason"] = "口味清淡、少盐，每份钠含量较低"
        card["reason_source"] = "template"
        cards.append(card)

    if cards:
        reply = (
            f"可以优先选低钠、少盐的做法，下面几道每份钠都在 {limit:g} mg 以内。"
            "这些只是日常饮食搭配，不能替代医生的诊疗和用药建议；"
            "如果正在服药、或有肾病等基础疾病，请先咨询主治医生。"
            f"{safety.DISCLAIMER}"
        )
    else:
        reply = (
            f"菜谱库里暂时没有每份钠低于 {limit:g} mg 的菜。可以把口味调得更清淡，"
            "或请医生、临床营养师给出适合你的食谱。"
            f"{safety.DISCLAIMER}"
        )

    return {
        "cards": cards,
        "reply": reply,
        "nutrition": {"sodium": limit},
        "tool_calls": (state.get("tool_calls") or []) + ["filter_low_sodium"],
        "tool_results": (state.get("tool_results") or [])
        + [{"name": "filter_low_sodium", "output": {"nutrition": {"sodium": limit}}}],
        "ai_generated": False,
    }


# ---------------------------------------------------------------- 组合菜

async def compose_agent(state: AgentState) -> dict:
    """菜谱库没有时，用食材库组合一道家常菜，营养由程序计算"""
    messages = state.get("messages") or []
    message = messages[-1].get("content", "") if messages else ""
    dish = compose_service.extract_dish_name(message)
    if not dish:
        return {
            "reply": "想吃哪道菜？直接告诉我菜名，比如「土豆炒五花肉」。",
            "cards": [],
        }

    tags = state.get("profile_tags") or {}
    async with AsyncSessionLocal() as db:
        from sqlalchemy import select

        from app.db.models import Recipe

        await progress.emit("tool", label="正在查菜谱库")
        existing_id = await db.scalar(select(Recipe.id).where(Recipe.name == dish))
        if existing_id:
            recipe = await tools.load_recipe(db, existing_id)
            if recipe is not None and not second_check(recipe, tags):
                nutrition = recipe_service.recipe_nutrition(recipe)
                card = recipe_service.recipe_to_brief(recipe, nutrition).model_dump()
                card["recipe_id"] = recipe.id
                card["type"] = "recipe"
                card["reason"] = "菜谱库里已有这道菜，按标准做法给出营养"
                card["reason_source"] = "template"
                return {
                    "cards": [card],
                    "reply": f"菜谱库里已有「{recipe.name}」，我把每份营养算在卡片里了。",
                    "tool_calls": (state.get("tool_calls") or []) + ["find_recipe_by_name"],
                }

        await progress.emit("tool", label="正在组合食材与做法")
        index, foods = await build_food_index(db)
        names = [food.name for food in foods]
        spec = compose_service.rule_spec(dish, index)
        must_use = [item["name"] for item in spec.get("ingredients") or []]
        min_mains = int(spec.get("_min_mains") or 2)

        built = None
        llm_spec = await generate.compose_dish(message, dish, names, must_use)
        if llm_spec:
            built = compose_service.build_dish(
                llm_spec, index, tags,
                servings=int(llm_spec.get("servings") or 1),
                min_mains=min_mains,
            )
        if built is None:
            built = compose_service.build_dish(
                spec, index, tags,
                servings=int(spec.get("servings") or 1),
                min_mains=min_mains,
            )

    if built is None:
        return {
            "reply": "暂时没能在食材库里凑齐这道菜的主料。可以换个菜名，或者告诉我你手头有哪些食材。",
            "cards": [],
            "tool_calls": (state.get("tool_calls") or []) + ["compose_dish"],
        }

    card = built["card"]
    method = compose_service.base_method(spec.get("method"))
    names_text = "、".join(
        item["name"] for item in card.get("ingredients") or []
        if item["name"] not in compose_service.SEASONING_NAMES
    )
    return {
        "cards": [card],
        "reply": (
            f"菜谱库里没有「{dish}」，我按家常{method}做法把{names_text}组合成一道菜，"
            "营养按食材用量算在卡片里了。"
        ),
        "nutrition": built["nutrition"],
        "tool_calls": (state.get("tool_calls") or []) + ["compose_dish"],
        "tool_results": (state.get("tool_results") or [])
        + [{"name": "compose_dish", "output": {"nutrition": built["nutrition"]}}],
        "ai_generated": True,
    }


# ---------------------------------------------------------------- A1 推荐子图

async def a1_parse(state: AgentState) -> dict:
    tags = state.get("profile_tags") or {}
    result = await generate.parse_requirement(
        state.get("messages", [{}])[-1].get("content", "") if state.get("messages") else "",
        state.get("messages", [])[:-1],
        state.get("requirement") or {},
        tags,
    )
    return {
        "requirement": result["requirement"],
        "requirement_source": result["source"],
        "need_clarify": result["need_clarify"],
        "clarify_question": result["question"],
        "clarify_options": result["options"],
        "tool_calls": (state.get("tool_calls") or []) + ["parse_requirement"],
    }


async def a1_slot_check(state: AgentState) -> dict:
    """HC-1 需求澄清"""
    rounds = state.get("clarify_rounds") or 0
    if not state.get("need_clarify") or rounds >= config_store.get_int("max_clarify_rounds"):
        return {"need_clarify": False, "interrupt_payload": None}

    options = state.get("clarify_options") or ["清淡一点", "20 分钟内", "有鸡胸肉和西兰花"]
    payload = {
        "kind": "clarify",
        "question": state.get("clarify_question") or "想吃点什么？口味或时间有偏好吗？",
        "options": options,
        "round": rounds + 1,
    }
    answer = interrupt(payload)
    text = str(answer.get("text") or "") if isinstance(answer, dict) else str(answer or "")
    parsed = await generate.parse_requirement(text, [], state.get("requirement") or {}, state.get("profile_tags") or {}) if text else None
    merged = parsed["requirement"] if parsed else state.get("requirement") or {}
    return {
        "requirement": merged,
        "messages": [*(state.get("messages") or []), {"role": "user", "content": text}] if text else state.get("messages") or [],
        "need_clarify": False,
        "clarify_rounds": rounds + 1,
        "interrupt_payload": None,
        "tool_calls": (state.get("tool_calls") or []) + ["ask_user"],
    }


async def a1_search(state: AgentState) -> dict:
    await progress.emit("tool", label="正在检索菜谱")
    requirement = dict(state.get("requirement") or {})
    requirement.setdefault("max_minutes", (state.get("profile_tags") or {}).get("max_minutes"))
    if not requirement.get("query") and state.get("messages"):
        requirement["query"] = state["messages"][-1].get("content", "")
    result = await tools.t03_search_recipes(
        requirement, state.get("user_id") or "local",
        top_k=config_store.get_int("retrieve_top_k"),
    )
    return {
        "requirement": requirement,
        "candidates": result["items"],
        "tool_calls": (state.get("tool_calls") or []) + ["search_recipes"],
    }


async def a1_nutrition(state: AgentState) -> dict:
    candidates = state.get("candidates") or []
    targets = state.get("targets") or {}
    top_n = config_store.get_int("nutrition_top_n")
    threshold = config_store.get_float("coverage_threshold")

    enriched = []
    async with AsyncSessionLocal() as db:
        for item in candidates[:top_n]:
            recipe = await tools.load_recipe(db, item["recipe_id"])
            if recipe is None:
                continue
            nutrition = tools.t06_calc_recipe_nutrition(recipe)
            incomplete = (nutrition.get("coverage") or 0) < threshold
            fit = None if incomplete else nutrition_fit(nutrition, targets)
            compare = tools.t08_compare_with_targets(nutrition, targets)
            flags = safety.health_flags(nutrition, targets.get("kcal"), 1 / 3)
            enriched.append(
                {
                    **item,
                    "nutrition": nutrition,
                    "incomplete": incomplete,
                    "compare": compare,
                    "flags": flags,
                    "score_parts": {
                        **item.get("score_parts", {}),
                        "nutrition": fit if fit is not None else 0.0,
                    },
                    "score": item.get("score", 0) + (fit or 0) * config_store.get_float("w_nutrition") * 100,
                }
            )
    enriched.sort(key=lambda x: x.get("score", 0), reverse=True)
    return {
        "recommendations": enriched,
        "tool_calls": (state.get("tool_calls") or []) + ["calc_recipe_nutrition", "compare_with_targets"],
    }


async def a1_reasons(state: AgentState) -> dict:
    recommendations = state.get("recommendations") or []
    if not recommendations:
        return {"reply": "没有找到符合条件的菜谱。把时间或口味放宽一点再试试？", "cards": []}

    requirement = state.get("requirement") or {}
    messages = state.get("messages") or []
    last_message = messages[-1].get("content", "") if messages else ""
    emotional = safety.is_emotional_distress(last_message)

    if emotional:
        # 情绪场景不让模型自由发挥理由，避免“吃了就会开心”这类无依据表述；
        # 卡片只引用结构化字段，解释统一放在回复里。
        reasons = {
            str(item["recipe_id"]): {
                "reasons": [generate.template_reason(item, requirement)],
                "used_fields": ["minutes", "nutrition"],
                "source": "template",
            }
            for item in recommendations
        }
    else:
        reasons = await generate.generate_reasons(recommendations, requirement)
    cards = []
    used_fields: list[str] = []
    for item in recommendations:
        info = reasons.get(str(item["recipe_id"])) or {}
        text = " ".join(info.get("reasons") or [])
        used_fields.extend(info.get("used_fields") or [])
        cards.append(
            {
                **item,
                "reason": text,
                "used_fields": info.get("used_fields") or [],
                "reason_source": info.get("source", "template"),
            }
        )

    names = "、".join(c["name"] for c in cards[:4])
    reply = (
        f"按「{summarize_requirement(requirement)}」挑了 {len(cards)} 道：{names}。"
        "点开卡片可以看营养和做法。"
    )
    if emotional:
        reply = (
            "难受的时候胃口容易变差，所以先按容易入口、好消化的方向挑，"
            "让你吃得下、补上水分和能量；饮食只能照顾身体这一头，"
            "心里的难受建议找信任的人聊聊，或寻求专业心理支持。"
        ) + reply
    return {
        "cards": cards,
        "recommendations": cards,
        "reply": reply,
        "used_fields": sorted(set(used_fields)),
        "tool_calls": (state.get("tool_calls") or []) + ["generate_reasons"],
    }


def build_recommend_graph():
    g = StateGraph(AgentState)
    g.add_node("parse", a1_parse)
    g.add_node("slot_check", a1_slot_check)
    g.add_node("search", a1_search)
    g.add_node("nutrition", a1_nutrition)
    g.add_node("reasons", a1_reasons)

    g.add_edge(START, "parse")
    g.add_edge("parse", "slot_check")
    g.add_edge("slot_check", "search")
    g.add_edge("search", "nutrition")
    g.add_edge("nutrition", "reasons")
    g.add_edge("reasons", END)
    return g.compile()


# ---------------------------------------------------------------- A2 食材找菜子图

async def a2_parse(state: AgentState) -> dict:
    """从消息里抽食材（模型抽取 + 关键词兜底）"""
    message = state.get("messages", [{}])[-1].get("content", "") if state.get("messages") else ""
    raw = state.get("ingredients") or []
    if not raw:
        raw = await generate.extract_ingredients(message)
        if not raw:
            # 兜底只截取食材短语，不把“能做什么”等问句当作食材。
            match = re.search(r"(?:有|剩下|还有)([^，。；]{1,40})", message)
            if match:
                phrase = re.split(r"能做|可以做|做什么|怎么做", match.group(1))[0]
                names = re.split(r"[、和及与,，]", phrase)
                raw = [{"name": n.strip(), "amount": None, "unit": "适量"} for n in names if n.strip()]
    return {"ingredients": raw, "tool_calls": (state.get("tool_calls") or []) + ["extract_ingredients"]}


async def a2_normalize(state: AgentState) -> dict:
    result = await tools.t05_normalize_ingredients(state.get("ingredients") or [])
    return {
        "ingredients": result["items"],
        "unresolved": result["unresolved"],
        "tool_calls": (state.get("tool_calls") or []) + ["normalize_ingredients"],
    }


async def a2_hc2(state: AgentState) -> dict:
    """HC-2 未识别食材确认"""
    unresolved = state.get("unresolved") or []
    if not unresolved:
        return {"interrupt_payload": None}
    payload = {
        "kind": "confirm_ingredients",
        "question": "这些食材没有在库里匹配到，要忽略吗？",
        "items": [
            {"name": u["name"], "grams": u["grams"], "status": "unresolved"}
            for u in unresolved
        ],
        "options": ["忽略这些食材", "重新输入"],
    }
    answer = interrupt(payload)
    if isinstance(answer, dict) and answer.get("cancel"):
        return {"ingredients": [], "draft": {"cancelled": True}, "unresolved": []}
    ignored = answer.get("ignore") or [] if isinstance(answer, dict) else []
    items = [item for item in (state.get("ingredients") or []) if item["status"] != "unresolved"]
    raw = answer.get("items") if isinstance(answer, dict) else None
    if raw is not None:
        if not isinstance(raw, list) or len(raw) > 50 or any(not isinstance(i, dict) or not isinstance(i.get("name"), str) for i in raw):
            raise ConfirmationError("食材清单格式错误")
        if any(not i["name"].strip() or len(i["name"]) > 100
               or (i.get("grams") is not None and _safe_number(i["grams"], 0.1, 10000) is None)
               for i in raw):
            raise ConfirmationError("请填写有效的食材名称和克数")
        normalized = await tools.t05_normalize_ingredients([
            {"name": i["name"].strip(), "grams": i.get("grams")}
            for i in raw if i.get("status") != "ignored"
        ])
        items.extend(i for i in normalized["items"] if i.get("food_id"))
    else:
        items.extend(item for item in unresolved if item["name"] not in ignored)
    return {
        "ingredients": items,
        "unresolved": [],
        "tool_calls": (state.get("tool_calls") or []) + ["ask_user"],
    }


async def a2_match(state: AgentState) -> dict:
    await progress.emit("tool", label="正在匹配现有食材")
    if (state.get("draft") or {}).get("cancelled"):
        return {"reply": "已取消这次食材匹配。", "cards": []}
    user_id = state.get("user_id") or "local"
    async with AsyncSessionLocal() as db:
        profile = await get_profile(db, user_id)
        tags = profile_tags(profile)
        from app.services import matcher

        result = await matcher.match_by_ingredients(
            db, state.get("ingredients") or [], tags, top_k=8,
            max_minutes=(state.get("requirement") or {}).get("max_minutes"),
        )

    cards = [
        {
            "recipe_id": m["recipe"].id,
            "name": m["recipe"].name,
            "minutes": m["recipe"].minutes,
            "have": m["have"],
            "missing": m["missing"],
            "coverage": m["coverage"],
            "substitutes": m["substitutes"],
            "reason": (
                f"已覆盖 {int(m['coverage'] * 100)}% 的主料"
                + (f"，还缺 {'、'.join(m['core_missing'][:3])}" if m["core_missing"] else "，主料齐了")
            ),
            "used_fields": ["coverage"],
        }
        for m in result["matches"]
    ]
    if cards:
        full = [c for c in cards if c["coverage"] >= 1]
        partial = [c for c in cards if c["coverage"] < 1]
        if full and partial:
            reply = (
                f"主料齐全的有 {len(full)} 道；另有 {len(partial)} 道只差一两样，"
                "按缺口从少到多排在后面。"
            )
        elif full:
            reply = f"用你现有的食材，主料齐全能做 {len(full)} 道。"
        else:
            reply = (
                f"没有主料全齐的菜，最接近的 {len(partial)} 道还差些食材，"
                "可以照着缺口补买，或者再报一两样食材。"
            )
    else:
        reply = (
            "这些食材在菜谱库里没有匹配到能做的菜。"
            "再报一两样主料（肉、蛋或蔬菜）会更准，也可以先去首页按口味看看。"
        )

    return {
        "cards": cards,
        "reply": reply,
        "ingredients": state.get("ingredients") or [],
        "tool_calls": (state.get("tool_calls") or []) + ["match_by_ingredients"],
    }


def build_pantry_graph():
    g = StateGraph(AgentState)
    g.add_node("parse_items", a2_parse)
    g.add_node("normalize", a2_normalize)
    g.add_node("hc2", a2_hc2)
    g.add_node("match", a2_match)
    g.add_edge(START, "parse_items")
    g.add_edge("parse_items", "normalize")
    g.add_edge("normalize", "hc2")
    g.add_edge("hc2", "match")
    g.add_edge("match", END)
    return g.compile()


# ---------------------------------------------------------------- A3 营养分析子图

async def a3_source(state: AgentState) -> dict:
    app_state = state.get("nutrition") or {}
    source = app_state.get("source") or "recipe"
    if source == "diary":
        result = await tools.t09_get_diary(
            app_state.get("start") or _date_today(),
            app_state.get("end") or _date_today(),
            state.get("user_id") or "local",
        )
        totals = result["totals"]
        flags = safety.health_flags(totals, (state.get("targets") or {}).get("kcal"))
        blocks = await generate.interpret_nutrition(totals, result["compare"], flags)
        if result["entries"]:
            head = "今天合计：" + _nutrition_summary(totals) + "。"
        else:
            head = "今天还没有饮食记录，先去餐盘记一笔吧。"
        blocks = [
            {
                "text": head,
                "used_fields": ["kcal", "protein", "fat", "carbs", "sodium"],
                "source": "rule",
            }
        ] + blocks
        return {
            "nutrition": {"source": "diary", **totals},
            "draft": {"compare": result["compare"], "flags": flags, "blocks": blocks},
            "reply": _join_blocks(blocks),
            "tool_calls": (state.get("tool_calls") or []) + ["get_diary"],
        }

    if source == "text":
        extracted = await generate.extract_recipe_text(app_state.get("text") or "")
        return {
            "ingredients": extracted["items"],
            "draft": {
                "source": "text",
                "name": extracted["name"],
                "servings": extracted["servings"],
                "extract_source": extracted["source"],
            },
            "tool_calls": (state.get("tool_calls") or []) + ["extract_recipe_text"],
        }

    recipe_id = int(app_state.get("recipe_id") or 0)
    async with AsyncSessionLocal() as db:
        recipe = await tools.load_recipe(db, recipe_id)
        if recipe is None:
            return {"draft": {"error": "菜谱不存在"}}
        nutrition = tools.t06_calc_recipe_nutrition(recipe)
        compare = tools.t08_compare_with_targets(nutrition, state.get("targets") or {})
        flags = safety.health_flags(nutrition, (state.get("targets") or {}).get("kcal"), 1 / 3)
        blocks = await generate.interpret_nutrition(nutrition, compare, flags)
        head = f"「{recipe.name}」每份：" + _nutrition_summary(nutrition) + "。"
        blocks = [
            {
                "text": head,
                "used_fields": ["kcal", "protein", "fat", "carbs", "sodium", "coverage"],
                "source": "rule",
            }
        ] + blocks
        return {
            "nutrition": {"source": "recipe", "recipe_id": recipe.id, "name": recipe.name, **nutrition},
            "draft": {"compare": compare, "flags": flags, "blocks": blocks},
            "reply": _join_blocks(blocks),
            "tool_calls": (state.get("tool_calls") or []) + ["calc_recipe_nutrition"],
        }


async def a3_normalize(state: AgentState) -> dict:
    if not state.get("ingredients"):
        return {}
    result = await tools.t05_normalize_ingredients(state["ingredients"])
    return {
        "ingredients": result["items"],
        "unresolved": result["unresolved"],
        "tool_calls": (state.get("tool_calls") or []) + ["normalize_ingredients"],
    }


async def a3_hc2(state: AgentState) -> dict:
    """HC-2：文本食谱 / 拍照结果必须确认后才计算"""
    draft = state.get("draft") or {}
    if draft.get("source") not in ("text", "image"):
        return {"interrupt_payload": None}
    items = state.get("ingredients") or []
    if not items:
        return {"interrupt_payload": None}

    payload = {
        "kind": "confirm_ingredients",
        "question": "确认一下食材和克数，确认后才会计算营养。",
        "items": [
            {
                "name": i["name"],
                "grams": i.get("grams"),
                "status": i.get("status"),
                "raw": i.get("raw"),
            }
            for i in items
        ],
        "options": ["确认并计算", "修改"],
        "servings": draft.get("servings", 2),
    }
    answer = interrupt(payload)
    if isinstance(answer, dict) and answer.get("cancel"):
        return {"ingredients": [], "nutrition": {}, "draft": {"cancelled": True}, "interrupt_payload": None}
    raw = answer.get("items", items) if isinstance(answer, dict) else items
    if not isinstance(raw, list) or not raw or len(raw) > 50:
        raise ConfirmationError("请提供有效的食材清单")
    servings = answer.get("servings", draft.get("servings", 2)) if isinstance(answer, dict) else draft.get("servings", 2)
    if isinstance(servings, bool) or not isinstance(servings, (int, float)) or not math.isfinite(servings) or not 1 <= servings <= 20 or int(servings) != servings:
        raise ConfirmationError("份数应为1到20的整数")
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip() or len(item["name"]) > 100:
            raise ConfirmationError("请填写有效的食材名称")
        if item.get("grams") is not None and _safe_number(item["grams"], 0.1, 10000) is None:
            raise ConfirmationError("食材克数应大于零且不超过10000克")
    # 未改动的估算用量仍标为估算，客户端不能把它伪装成实测值。
    assumed = {(i["name"], i.get("grams")) for i in items if i.get("assumed") or i.get("status") == "assumed"}
    normalized = await tools.t05_normalize_ingredients([
        {"name": item["name"].strip(), "grams": item.get("grams"),
         "assumed": (item["name"].strip(), item.get("grams")) in assumed,
         "status": "ignored" if item.get("status") == "ignored" else None}
        for item in raw
    ])
    return {"ingredients": normalized["items"], "unresolved": normalized["unresolved"],
            "draft": {**draft, "servings": int(servings)}, "interrupt_payload": None}


async def a3_calculate(state: AgentState) -> dict:
    await progress.emit("tool", label="正在计算营养")
    draft = state.get("draft") or {}
    if draft.get("source") not in ("text", "image"):
        return {}
    items = state.get("ingredients") or []
    async with AsyncSessionLocal() as db:
        from app.db.models import Ingredient
        from sqlalchemy import select

        names = [i["name"] for i in items]
        foods = (
            await db.execute(select(Ingredient).where(Ingredient.name.in_(names)))
        ).scalars().all()
        db_map = {
            f.name: {
                "kcal": f.kcal, "protein": f.protein, "fat": f.fat, "carbs": f.carbs,
                "fiber": f.fiber, "sodium": f.sodium, "edible_rate": f.edible_rate,
            }
            for f in foods
        }
    nutrition = calc_nutrition(to_calc_input(items), draft.get("servings") or 2, db_map)
    compare = tools.t08_compare_with_targets(nutrition, state.get("targets") or {})
    flags = safety.health_flags(nutrition, (state.get("targets") or {}).get("kcal"))
    blocks = await generate.interpret_nutrition(nutrition, compare, flags)
    return {
        "nutrition": {"source": "text", "name": draft.get("name") or "粘贴的食谱", **nutrition},
        "draft": {**draft, "compare": compare, "flags": flags, "blocks": blocks},
        "tool_calls": (state.get("tool_calls") or []) + ["calc_meal_nutrition", "compare_with_targets"],
    }


def a3_compose(state: AgentState) -> dict:
    draft = state.get("draft") or {}
    if draft.get("cancelled"):
        return {"reply": "已取消这次分析，没有保存记录。", "cards": []}
    if draft.get("source") == "text" and not state.get("ingredients"):
        return {"reply": "没有识别出食材和用量。可以试试“鸡蛋100克、番茄200克，算一下营养”，或到文本分析页手动填写。", "cards": []}
    if draft.get("error"):
        return {"reply": "没有找到要分析的菜谱，请确认后再试。", "cards": []}

    nutrition = state.get("nutrition") or {}
    blocks = draft.get("blocks") or []
    text_parts = [b["text"] for b in blocks]
    reply = "\n".join(text_parts) if text_parts else "营养计算结果已生成。"

    cards = []
    if nutrition.get("source") in ("recipe", "text", "diary"):
        cards.append(
            {
                "recipe_id": nutrition.get("recipe_id"),
                "name": nutrition.get("name") or "今日饮食汇总",
                "basis": "今日合计" if nutrition.get("source") == "diary" else "每份",
                "nutrition": {
                    k: nutrition.get(k)
                    for k in ("kcal", "protein", "fat", "carbs", "fiber", "sodium", "coverage")
                },
                "type": "nutrition",
                "flags": draft.get("flags") or [],
                "warnings": nutrition.get("warnings") or [],
            }
        )
    return {
        "reply": reply,
        "cards": cards,
        "draft": draft,
        "used_fields": sorted({f for b in blocks for f in (b.get("used_fields") or [])}),
        "tool_calls": (state.get("tool_calls") or []) + ["interpret"],
    }


def build_nutrition_graph():
    g = StateGraph(AgentState)
    g.add_node("source", a3_source)
    g.add_node("normalize", a3_normalize)
    g.add_node("hc2", a3_hc2)
    g.add_node("calculate", a3_calculate)
    g.add_node("compose", a3_compose)
    g.add_edge(START, "source")
    g.add_edge("source", "normalize")
    g.add_edge("normalize", "hc2")
    g.add_edge("hc2", "calculate")
    g.add_edge("calculate", "compose")
    g.add_edge("compose", END)
    return g.compile()


# ---------------------------------------------------------------- W4 记录饮食

MEAL_HINTS = (
    ("breakfast", ("早餐", "早上", "早晨", "早饭")),
    ("lunch", ("午餐", "中午", "午饭")),
    ("dinner", ("晚餐", "晚上", "晚饭", "今晚")),
    ("snack", ("加餐", "夜宵", "宵夜", "零食")),
)

# 空格可能属于「200 克鸡胸肉」，不能作为食物分隔符。
FOOD_SPLIT = re.compile(r"[、，,和+及与以及还有]+")
# 动词短语：长短语放前面，避免「帮我记」吃掉「帮我记录」的「记」把「录」当食材。
# 用 finditer 取最后一个匹配，处理「帮我记录啊，我中午吃了X」以「吃了」为准。
EATEN_VERB_RE = re.compile(
    r"吃的是|喝的是|帮我记一下|帮我记录一下|帮我记下|帮我记录|帮我记|"
    r"记录一下|记录|记一下|记下|吃了|喝了"
)
AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(克|g|G|毫升|ml|ML)")
DEFAULT_GRAMS = 100.0

# 数词 + 量词边界：「一个苹果两根香蕉」→ 在「一根」「两根」前切开。
_NUM = r"\d+(?:\.\d+)?|[一二两三四五六七八九十半]+"
_PREFIX_CLF = (
    r"个|根|只|碗|盘|杯|块|片|条|颗|粒|包|袋|瓶|盅|碟|把|小把|勺|斤|两"
)
QTY_BOUNDARY_RE = re.compile(rf"(?=(?:{_NUM})\s*(?:{_PREFIX_CLF}))")
QTY_PREFIX_RE = re.compile(rf"^({_NUM})\s*(?:{_PREFIX_CLF})\s*")
# 剥掉动词后残留的餐次词 / 语气词 / 标点，例如「啊，我中午」「的」。
_LEADING_STRIP_RE = re.compile(
    r"^(?:今天|中午|晚上|早上|早晨|早餐|午餐|晚餐|晚饭|早饭|加餐|夜宵|宵夜|"
    r"的|啊|呀|哦|吧|呢|啦|嘛|喽|了|，|,|、|\s)+"
)
# 斤 / 两重量：1 斤 = 500g，1 两 = 50g。
WEIGHT_RE = re.compile(rf"({_NUM})\s*(斤|两)")
# 没说克数时按常见单个重量估算（克）。
UNIT_WEIGHTS = {
    "苹果": 150.0,
    "香蕉": 120.0,
    "鸡蛋": 50.0,
    "鸡蛋（白皮）": 50.0,
    "鸡蛋（红皮）": 50.0,
    "鸭蛋": 70.0,
    "鹅蛋": 150.0,
    "鹌鹑蛋": 10.0,
    "牛奶": 250.0,
    "酸奶": 200.0,
    "馒头": 100.0,
    "花卷": 100.0,
    "包子": 100.0,
    "饺子": 20.0,
    "馄饨": 10.0,
    "面条": 100.0,
    "面包": 80.0,
    "包子（叉烧包）": 80.0,
    "橘子": 100.0,
    "橙子": 150.0,
    "梨": 150.0,
    "桃子": 150.0,
    "葡萄": 100.0,
    "西瓜": 200.0,
    "猕猴桃": 80.0,
    "西红柿": 100.0,
    "黄瓜": 100.0,
    "茄子": 100.0,
    "辣椒": 50.0,
}
_CN_NUM = {
    "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "半": 0.5,
}


def _meal_type_from_text(message: str) -> str | None:
    for meal, words in MEAL_HINTS:
        if any(w in message for w in words):
            return meal
    return None


def _eaten_foods(message: str) -> list[str]:
    """从「我吃了A和B」「我中午吃了一个苹果两根香蕉」里取出食物名，取不到返回空。"""
    # 取最后一个动词短语之后的内容：「帮我记录啊，我中午吃了X」以「吃了」为准，
    # 避免「帮我记」吃掉「记录」的「记」、把「录」当成食材。
    last = None
    for matched in EATEN_VERB_RE.finditer(message):
        last = matched
    if last is None:
        return []
    part = _LEADING_STRIP_RE.sub("", message[last.end():], count=1).strip(" 。.!！,，")
    return _split_food_tokens(part)


def _split_food_tokens(part: str) -> list[str]:
    """把食物短语切成单个食材/菜：先按 、，,和 等切，再按「数词+量词」边界切。"""
    tokens: list[str] = []
    for seg in FOOD_SPLIT.split(part):
        for piece in QTY_BOUNDARY_RE.split(seg):
            piece = piece.strip(" 。.!！,，")
            if piece:
                tokens.append(piece)
    return tokens


async def _find_recipe_by_name(db, name: str):
    from sqlalchemy import select

    from app.db.models import Recipe

    return await db.scalar(select(Recipe).where(Recipe.name == name))


def _cn_to_num(text: str) -> float | None:
    """中文/阿拉伯数字 → 数值，只处理食材用量范围内的简单表达。"""
    if text in _CN_NUM:
        return float(_CN_NUM[text])
    try:
        return float(text)
    except ValueError:
        pass
    if "十" in text:
        tens_str, ones_str = text.split("十", 1)
        tens = _CN_NUM.get(tens_str, 1) if tens_str else 1
        ones = _CN_NUM.get(ones_str, 0) if ones_str else 0
        return float(tens * 10 + ones)
    return None


def _split_food_amount(text: str) -> tuple[str, float | None]:
    """「200克鸡胸肉」→ ("鸡胸肉", 200.0)；「2斤苹果」→ ("苹果", 1000.0)；「三两牛肉」→ ("牛肉", 150.0)。"""
    matched = AMOUNT_RE.search(text)
    if matched:
        grams = float(matched.group(1))
        food = (text[: matched.start()] + text[matched.end():]).strip(" 的")
        return food, grams
    matched = WEIGHT_RE.search(text)
    if matched:
        count = _cn_to_num(matched.group(1))
        if count is not None:
            grams = count * (500.0 if matched.group(2) == "斤" else 50.0)
            food = (text[: matched.start()] + text[matched.end():]).strip(" 的")
            return food, grams
    return text.strip(), None


def _split_count_prefix(text: str) -> tuple[str, float | None]:
    """「一个苹果」→ ("苹果", 1.0)；「两根香蕉」→ ("香蕉", 2.0)。没有数量前缀原样返回。"""
    matched = QTY_PREFIX_RE.match(text)
    if not matched:
        return text.strip(), None
    return text[matched.end():].strip(), _cn_to_num(matched.group(1))


async def _find_ingredient_by_name(db, name: str):
    import json
    from sqlalchemy import select

    from app.db.models import Ingredient

    rows = (await db.execute(select(Ingredient))).scalars().all()
    for row in rows:
        if row.name == name:
            return row
    for row in rows:
        try:
            aliases = json.loads(row.aliases or "[]")
        except json.JSONDecodeError:
            continue
        if isinstance(aliases, list) and name in aliases:
            return row
    return None


async def log_meal_flow(state: AgentState) -> dict:
    """对话里“帮我记一下”：HC-3 确认 → 幂等写入"""
    await progress.emit("tool", label="正在准备写入饮食记录")
    message = state.get("messages", [{}])[-1].get("content", "") if state.get("messages") else ""
    entries = state.get("meal_entries") or []
    unrecorded = []

    if not entries:
        names = _eaten_foods(message)
        if names:
            async with AsyncSessionLocal() as db:
                for name in names:
                    food, grams = _split_food_amount(name)
                    count = None
                    if grams is None:
                        # 「一个苹果」「两根香蕉」剥掉数量前缀，后面按单个常见重量估算克数。
                        food, count = _split_count_prefix(food)
                    servings = None
                    portion = re.search(r"(\d+(?:\.\d+)?|一|二|两)\s*份", food)
                    if portion:
                        number = portion.group(1)
                        servings = {"一": 1, "二": 2, "两": 2}.get(number)
                        if servings is None:
                            servings = float(number)
                        food = (food[:portion.start()] + food[portion.end():]).strip(" 的")
                    if (grams is not None and _safe_number(grams, 1, 3000) is None
                            or servings is not None and _safe_number(servings, 0.1, 20) is None):
                        unrecorded.append(f"「{food}」的用量超出可记录范围，请修改后再记。")
                        continue
                    ingredient = await _find_ingredient_by_name(db, food)
                    if ingredient is not None and servings is None:
                        if grams is None:
                            unit = UNIT_WEIGHTS.get(ingredient.name)
                            grams = round(unit * count, 1) if (unit and count) else DEFAULT_GRAMS
                            estimated = True
                        else:
                            estimated = False
                        entries.append({
                            "food_name": ingredient.name,
                            "grams": grams,
                            "name": ingredient.name,
                            **({"estimated": True} if estimated else {}),
                        })
                        continue
                    recipe = await _find_recipe_by_name(db, food)
                    if recipe is not None:
                        # 菜谱每份的营养不能用成品克数直接换算。
                        if grams is not None:
                            unrecorded.append(
                                f"「{recipe.name}」不能自动按克数记录，请明确份数或到「餐盘」处理。"
                            )
                        else:
                            entries.append({"recipe_id": recipe.id, "servings": servings if servings is not None else 1,
                                            "name": recipe.name})
                    elif ingredient is not None:
                        unrecorded.append(f"「{food}」不能自动按份数换算克数，请补充克数或到「餐盘」处理。")
                    else:
                        unrecorded.append(f"「{food}」不在菜谱库或食材营养库里，请补充做法或到「餐盘」处理。")
        elif re.fullmatch(r"\s*(?:请)?(?:帮我记一下|帮我记下|帮我记|记一下|记下|记录一下|记录)[。！!\s]*", message):
            # 只有未提具体食物的记录请求才允许复用上一轮卡片。
            last_cards = state.get("cards") or state.get("last_cards") or []
            if last_cards and last_cards[0].get("recipe_id"):
                card = last_cards[0]
                entries = [{"recipe_id": card["recipe_id"], "servings": 1, "name": card.get("name")}]
        if not entries:
            return {
                "reply": "本次未记录：" + "".join(unrecorded) if unrecorded else
                         "要记哪一道菜？请告诉我菜名和用量，或在推荐后说“帮我记一下”。",
                "cards": [],
            }

    meal_type = _meal_type_from_text(message) or (state.get("requirement") or {}).get("meal_type") or "lunch"
    # trace_id 在中断恢复时保持不变，每个新回合重新生成，不能由客户端指定。
    idem_key = f"{state['session_id']}:{state['trace_id']}"
    log_date = state.get("turn_date") or _date_today()
    payload = {
        "kind": "confirm_write",
        "question": (
            "确认把下面的内容记到今天吗？"
            + ("（没说克数的按常见单个重量估算，记完可在餐盘改）" if any(e.get("estimated") for e in entries) else "")
            + ("\n本次未记录：" + "".join(unrecorded) if unrecorded else "")
        ),
        "date": log_date,
        "meal_type": meal_type,
        "entries": entries,
        "idem_key": idem_key,
        "options": ["确认记录", "取消"],
    }
    answer = interrupt(payload)
    if isinstance(answer, dict) and answer.get("cancel"):
        return {"reply": "好的，没有记录。", "cards": []}

    edited_meal, edited_entries = _apply_write_edits(entries, meal_type, answer)
    result = await tools.t10_log_meal(
        entries=[{k: v for k, v in e.items() if k not in ("name", "estimated")} for e in edited_entries],
        log_date=log_date,
        meal_type=edited_meal,
        idem_key=idem_key,
        user_id=state.get("user_id") or "local",
    )
    if result.get("count"):
        return {
            "reply": f"已经记到今天的{_meal_label(edited_meal)}了，共 {result['count']} 项。",
            "cards": [
                {"type": "diary_saved", "entries": edited_entries, "meal_type": edited_meal}
            ],
            "tool_calls": (state.get("tool_calls") or []) + ["log_meal"],
        }
    return {"reply": "写入没有成功，请稍后再试一次。"}


def _apply_write_edits(
    entries: list[dict], meal_type: str, answer: dict | None
) -> tuple[str, list[dict]]:
    """合并确认卡上的修改：餐次、克数/份数，保持原条目顺序。"""
    if not isinstance(answer, dict):
        return meal_type, entries

    edited_meal = answer.get("meal_type")
    if edited_meal not in ("breakfast", "lunch", "dinner", "snack"):
        edited_meal = meal_type

    edited = answer.get("entries")
    if edited is None:
        return edited_meal, entries
    if not isinstance(edited, list) or len(edited) != len(entries):
        raise ConfirmationError("请在确认卡片上修改份量，或取消后重新记录")

    merged: list[dict] = []
    for base_entry, item in zip(entries, edited):
        if not isinstance(item, dict):
            raise ConfirmationError("记录条目格式错误")
        base = dict(base_entry)
        if item.get("recipe_id") != base.get("recipe_id") or item.get("food_name") != base.get("food_name"):
            raise ConfirmationError("确认后不能替换菜谱或食物，请重新发起记录")
        key, low, high = ("servings", 0.1, 20) if base.get("recipe_id") else ("grams", 1, 3000)
        amount = _safe_number(item.get(key, base.get(key)), low, high)
        if amount is None:
            raise ConfirmationError("请填写有效的份量")
        base[key] = amount
        merged.append(base)
    return edited_meal, merged


def _safe_number(value, low: float, high: float) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if isinstance(value, bool) or not math.isfinite(number) or number < low or number > high:
        return None
    return round(number, 1)


def _meal_label(meal_type: str) -> str:
    return {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}.get(
        meal_type, "这一餐"
    )
