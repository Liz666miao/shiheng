"""厨具归类（任务书 U-06 / U-03）

菜谱不单独维护厨具字段时，按菜名与做法关键词归到一个"主要厨具"，
用于「只用我有的厨具能做的菜」硬过滤。规则固定、可复现，不依赖模型。
"""
import json

DEFAULT_COOKWARE = "炒锅"

COOKWARE_OPTIONS = ["炒锅", "蒸锅", "炖锅", "电饭煲", "烤箱"]


def infer_cookware(name: str, category: str = "") -> list[str]:
    """按菜名与分类推断所需厨具；返回单元素列表，便于 SQL LIKE 精确匹配"""
    if "粥" in name:
        return ["电饭煲"]
    if "烤" in name:
        return ["烤箱"]
    if any(word in name for word in ("炖", "煲", "汤")) or category == "汤羹":
        return ["炖锅"]
    if any(word in name for word in ("蒸", "羹")):
        return ["蒸锅"]
    return [DEFAULT_COOKWARE]


def loads(raw: str) -> list[str]:
    try:
        value = json.loads(raw or "[]")
        return [str(v) for v in value] if isinstance(value, list) else []
    except json.JSONDecodeError:
        return []
