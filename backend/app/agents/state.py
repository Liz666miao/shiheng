"""智能体状态定义（任务书 4.3 State）

约束：状态里只放可序列化数据，不放 ORM 对象与数据库会话。
数据库会话由各节点自行开启，避免被 checkpointer 持久化。
"""
from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    # 会话
    messages: list[dict]
    session_id: str
    user_id: str
    trace_id: str
    turn_date: str

    # 档案与目标（服务端注入，不来自模型）
    profile_tags: dict
    targets: dict

    # 路由与需求
    intent: str
    requirement: dict
    requirement_source: str
    need_clarify: bool
    clarify_question: str
    clarify_options: list[str]

    # 候选与推荐（字典化，避免 ORM）
    candidates: list[dict]
    recommendations: list[dict]
    used_fields: list[str]

    # 食材与营养
    ingredients: list[dict]
    unresolved: list[dict]
    nutrition: dict
    meal_entries: list[dict]

    # 输出
    draft: dict
    verify_result: dict
    cards: list[dict]
    last_cards: list[dict]
    reply: str
    ai_generated: bool
    llm_ready: bool
    tool_results: list[dict]

    # 计数与中断
    step_count: int
    retry_count: int
    clarify_rounds: int
    interrupt_payload: dict | None
    resume_answer: Any
    tool_calls: list[str]
    guard_result: dict
    finished: bool


def summarize_requirement(requirement: dict) -> str:
    parts = []
    meal_labels = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}
    if requirement.get("meal_type") in meal_labels:
        parts.append(meal_labels[requirement["meal_type"]])
    if requirement.get("taste"):
        parts.append(str(requirement["taste"]))
    if requirement.get("category"):
        parts.append(str(requirement["category"]))
    if requirement.get("cuisine"):
        parts.append(str(requirement["cuisine"]))
    if requirement.get("max_minutes"):
        parts.append(f"{requirement['max_minutes']} 分钟内")
    if requirement.get("meat_only"):
        parts.append("要有肉")
    if requirement.get("protein_min"):
        parts.append(f"蛋白质≥{round(float(requirement['protein_min']))}g/份")
    if requirement.get("fiber_min"):
        parts.append(f"膳食纤维≥{round(float(requirement['fiber_min']))}g/份")
    if requirement.get("vitamin_c_min"):
        parts.append(f"维C≥{round(float(requirement['vitamin_c_min']))}mg/份")
    if requirement.get("vitamin_a_min"):
        parts.append(f"维A≥{round(float(requirement['vitamin_a_min']))}µg/份")
    if requirement.get("calcium_min"):
        parts.append(f"钙≥{round(float(requirement['calcium_min']))}mg/份")
    if requirement.get("iron_min"):
        parts.append(f"铁≥{round(float(requirement['iron_min']))}mg/份")
    if requirement.get("ingredients_have"):
        parts.append("有" + "、".join(requirement["ingredients_have"]))
    if requirement.get("exclude"):
        parts.append("不吃" + "、".join(requirement["exclude"]))
    return " · ".join(parts) or "无特殊要求"
