"""菜谱推荐智能体（LangGraph）

流程：
    parse_intent → retrieve_recipes → compose_reply

设计原则：
- LLM 只负责把自然语言解析成结构化条件，不编造营养数值
- 召回与营养计算走确定性程序
- 对话无状态，条件由前端回传，支持多轮逐步收窄
"""
import json
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.logger import logger
from app.external.llm import doubao
from app.schemas.recipe import RecommendRequest, RecipeBrief
from app.services.profile import get_profile, profile_tags
from app.services.recipe import recommend_recipes, recipe_nutrition, recipe_to_brief

# 模型未接通时的固定回复：只打招呼，不做任何“假装理解”的推荐
LLM_MISSING_REPLY = (
    "你好，我是食衡的选菜助手。\n"
    "当前还没有接入大模型，我只能先跟你问好。"
    "请确认后端 .env 里的模型配置后再试。"
)

CONDITION_FIELDS = (
    "taste", "category", "cuisine", "max_minutes", "ingredients_have", "exclude",
    "protein_min", "meat_only", "fiber_min", "vitamin_c_min", "vitamin_a_min",
    "calcium_min", "iron_min",
)
VALID_TASTES = {"清淡", "辣", "酸甜", "下饭", "甜鲜", "微辣"}
VALID_CATEGORIES = {"家常菜", "主食", "凉菜", "汤羹"}
VALID_CUISINES = {"家常", "川菜", "粤菜", "江浙"}

CONDITION_TOOL = {
    "type": "function",
    "function": {
        "name": "set_recipe_conditions",
        "description": "记录从用户话语中解析出的菜谱需求条件",
        "parameters": {
            "type": "object",
            "properties": {
                "taste": {"type": "string", "enum": ["清淡", "辣", "酸甜", "下饭", "甜鲜"]},
                "category": {"type": "string", "enum": ["家常菜", "主食", "凉菜", "汤羹"]},
                "cuisine": {"type": "string"},
                "max_minutes": {"type": "integer", "description": "最长烹饪时间，分钟"},
                "ingredients_have": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "用户手头已有的食材",
                },
                "exclude": {"type": "array", "items": {"type": "string"}, "description": "忌口或不吃的食材"},
                "protein_min": {"type": "number", "description": "每份蛋白质最低克数：高蛋白=20，带肉=15"},
                "fiber_min": {"type": "number", "description": "每份膳食纤维最低克数：高纤维=3"},
                "vitamin_c_min": {"type": "number", "description": "每份维生素C最低毫克数：补维C=30"},
                "vitamin_a_min": {"type": "number", "description": "每份维生素A最低微克数：补维A=300"},
                "calcium_min": {"type": "number", "description": "每份钙最低毫克数：补钙=200"},
                "iron_min": {"type": "number", "description": "每份铁最低毫克数：补铁=4"},
                "need_clarify": {"type": "boolean", "description": "信息不足需要追问时为 true"},
                "question": {"type": "string", "description": "需要追问时的一句话"},
            },
            "required": [],
        },
    },
}

SYSTEM_PROMPT = """你是中文菜谱推荐助手的需求解析器。把用户这句话里的用餐需求解析成结构化条件，并调用 set_recipe_conditions 工具。
规则：
1. 只提取用户明确表达的条件，没提到的字段不要填。
2. 用户信息不足（例如“随便推荐点”）时 need_clarify=true，并用一句话追问口味或耗时。
3. taste 只能从：清淡、辣、酸甜、下饭、甜鲜 中选；category 只能从：家常菜、主食、凉菜、汤羹 中选。
4. 用户说“不吃/忌口/过敏”的食材放进 exclude；说“有/家里有/剩下”的食材放进 ingredients_have。
5. 已经在对话中确认过的条件会附在用户消息末尾，不要重复追问。"""


class AgentState(TypedDict, total=False):
    message: str
    history: list[dict]
    conditions: dict
    need_clarify: bool
    question: str
    top_k: int
    recipes: list[RecipeBrief]
    reply: str
    llm_failed: bool


def _keyword_parse(message: str) -> dict:
    """LLM 不可用时的兜底：从关键词里提取有限条件"""
    cond: dict = {}
    if any(w in message for w in ("清淡", "少油", "不辣", "养胃")):
        cond["taste"] = "清淡"
    elif "辣" in message:
        cond["taste"] = "辣"

    minute = re.search(r"(\d{1,3})\s*(分钟|min)", message)
    if minute:
        cond["max_minutes"] = int(minute.group(1))
    elif any(w in message for w in ("快手", "省时", "简单点", "来不及")):
        cond["max_minutes"] = 20

    if any(w in message for w in ("带肉", "有肉", "肉菜", "想吃肉", "来点肉", "荤菜", "肉食")):
        cond["protein_min"] = 15
        cond["meat_only"] = True
    elif any(w in message for w in ("高蛋白", "增肌", "健身", "补蛋白")):
        cond["protein_min"] = 20
    elif any(w in message for w in ("蛋白质", "蛋白")):
        cond["protein_min"] = 15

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
    if "维生素" in message and "vitamin_c_min" not in cond and "vitamin_a_min" not in cond:
        cond["vitamin_c_min"] = 30

    if "汤" in message:
        cond["category"] = "汤羹"
    elif "凉菜" in message or "凉拌" in message:
        cond["category"] = "凉菜"
    elif "主食" in message or "盖饭" in message or "炒饭" in message:
        cond["category"] = "主食"

    if "川菜" in message:
        cond["cuisine"] = "川菜"
    elif "粤菜" in message:
        cond["cuisine"] = "粤菜"

    return cond


async def _parse_intent(state: AgentState) -> dict:
    message = (state.get("message") or "").strip()
    base = dict(state.get("conditions") or {})
    parsed: dict = {}
    llm_failed = False

    if doubao.available:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in (state.get("history") or [])[-6:]:
            role = item.get("role")
            content = item.get("content")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        prompt = message
        if base:
            prompt += f"\n（已确认条件：{json.dumps(base, ensure_ascii=False)}）"
        messages.append({"role": "user", "content": prompt})

        result = await doubao.chat(
            messages,
            temperature=0.1,
            max_tokens=300,
            tools=[CONDITION_TOOL],
            tool_choice="auto",
        )
        calls = result.get("tool_calls") or []
        if result.get("error"):
            # 模型调用失败（Key 无效 / 网络不通）：不静默降级，直接按“未接入”处理
            llm_failed = True
        elif calls:
            try:
                parsed = json.loads(calls[0]["function"]["arguments"])
            except (KeyError, IndexError, json.JSONDecodeError) as exc:
                logger.warning(f"需求解析工具调用失败: {exc}")

    if not parsed and not llm_failed:
        parsed = _keyword_parse(message)

    merged = dict(base)
    for key in CONDITION_FIELDS:
        value = parsed.get(key)
        if key == "taste" and value is not None and value not in VALID_TASTES:
            continue
        if key == "category" and value is not None and value not in VALID_CATEGORIES:
            continue
        if key == "cuisine" and value is not None and value not in VALID_CUISINES:
            continue
        if value in (None, "", []):
            continue
        merged[key] = value

    has_condition = any(
        merged.get(k) for k in ("taste", "category", "cuisine", "max_minutes", "ingredients_have")
    )
    need_clarify = bool(parsed.get("need_clarify")) or not has_condition

    return {
        "conditions": merged,
        "need_clarify": need_clarify,
        "question": (parsed.get("question") or "").strip(),
        "llm_failed": llm_failed,
    }


def _describe_conditions(conditions: dict) -> str:
    parts = []
    if conditions.get("taste"):
        parts.append(str(conditions["taste"]))
    if conditions.get("category"):
        parts.append(str(conditions["category"]))
    if conditions.get("cuisine"):
        parts.append(str(conditions["cuisine"]))
    if conditions.get("max_minutes"):
        parts.append(f"{conditions['max_minutes']} 分钟内")
    if conditions.get("ingredients_have"):
        parts.append("有" + "、".join(conditions["ingredients_have"]))
    if conditions.get("exclude"):
        parts.append("不吃" + "、".join(conditions["exclude"]))
    return " · ".join(parts)


def _compose_reply(state: AgentState) -> dict:
    if state.get("llm_failed"):
        return {"reply": LLM_MISSING_REPLY}

    conditions = state.get("conditions") or {}
    recipes = state.get("recipes") or []
    need_clarify = state.get("need_clarify", False)
    question = (state.get("question") or "").strip()
    names = "、".join(r.name for r in recipes[:4])

    if need_clarify:
        ask = question or "想要什么口味？大概多久能做好？"
        if recipes:
            reply = f"我可以按口味、耗时或手头的食材帮你挑菜。{ask}\n先给你几道常做的参考：{names}。"
        else:
            reply = f"我可以按口味、耗时或手头的食材帮你挑菜。{ask}"
    elif not recipes:
        desc = _describe_conditions(conditions)
        reply = f"没有找到完全符合「{desc}」的菜。把时间放宽一些，或者换一个口味试试？"
    else:
        desc = _describe_conditions(conditions)
        reply = f"按「{desc}」帮你挑了 {len(recipes)} 道：{names}。点开卡片可以看营养和做法。"

    return {"reply": reply}


def _build_graph(session: AsyncSession, user_id: str = "local"):
    async def retrieve_recipes(state: AgentState) -> dict:
        if state.get("llm_failed"):
            return {"recipes": []}
        conditions = state.get("conditions") or {}
        top_k = state.get("top_k") or (3 if state.get("need_clarify") else 4)
        req = RecommendRequest(**conditions, top_k=top_k, use_llm=False)
        profile = await get_profile(session, user_id)
        recipes = await recommend_recipes(
            req, session, tags=profile_tags(profile), user_id=user_id
        )
        return {
            "recipes": [recipe_to_brief(r, recipe_nutrition(r)) for r in recipes],
        }

    graph = StateGraph(AgentState)
    graph.add_node("parse_intent", _parse_intent)
    graph.add_node("retrieve_recipes", retrieve_recipes)
    graph.add_node("compose_reply", _compose_reply)

    graph.add_edge(START, "parse_intent")
    graph.add_edge("parse_intent", "retrieve_recipes")
    graph.add_edge("retrieve_recipes", "compose_reply")
    graph.add_edge("compose_reply", END)
    return graph.compile()


async def run_recipe_agent(
    message: str,
    history: list[dict],
    conditions: dict | None,
    session: AsyncSession,
    user_id: str = "local",
) -> dict:
    """执行一轮对话，返回回复、累计条件和召回菜谱"""
    if not doubao.available:
        # 模型未接通：不做关键词兜底，只回固定的问好话术
        return {
            "reply": LLM_MISSING_REPLY,
            "conditions": {},
            "recipes": [],
            "need_clarify": True,
            "llm_ready": False,
        }

    graph = _build_graph(session, user_id)
    state = await graph.ainvoke(
        {
            "message": message,
            "history": history or [],
            "conditions": conditions or {},
            "top_k": 4,
        }
    )
    return {
        "reply": state.get("reply", ""),
        "conditions": state.get("conditions") or {},
        "recipes": state.get("recipes") or [],
        "need_clarify": state.get("need_clarify", False),
        "llm_ready": not state.get("llm_failed", False),
    }
