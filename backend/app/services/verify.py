"""数值一致性校验（任务书 T-11 / A5）

规则：模型输出文字里出现的数值，必须能在工具结果中找到（允许四舍五入）。
纯程序实现，不调用模型。
"""
import re

# 抓取数字，兼容“12.5g”“1500mg”“约 30 分钟”“3 道”
NUMBER_RE = re.compile(r"[+-]?\d+(?:\.\d+)?")

# 仅明确带非营养量词的整数是叙述计数；小数值的 g/mg/kcal/% 均须核验。
NARRATIVE_COUNT_RE = re.compile(r"\s*(?:道|种|条|餐|次|款|个|份|项)")


def extract_numbers(text: str) -> list[float]:
    return [float(m.group()) for m in NUMBER_RE.finditer(text or "")]


def _match(value: float, allowed: list[float], rel_tol: float, abs_tol: float) -> bool:
    for candidate in allowed:
        if candidate is None:
            continue
        base = float(candidate)
        if abs(value - base) <= abs_tol:
            return True
        if base != 0 and abs(value - base) / abs(base) <= rel_tol:
            return True
        # 允许文字里写四舍五入后的整数
        if abs(value - round(base)) <= abs_tol and abs(base) >= 1:
            return True
    return False


def verify_numbers(
    text: str,
    tool_values: list[float],
    rel_tol: float = 0.02,
    abs_tol: float = 0.6,
) -> dict:
    """
    返回 {pass, checked, issues}
    issues 里给出文字中出现但工具结果里找不到的数值
    """
    text = text or ""
    numbers = list(NUMBER_RE.finditer(text))
    allowed = [float(v) for v in tool_values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    issues: list[float] = []

    for number in numbers:
        value = float(number.group())
        if value >= 0 and value.is_integer() and NARRATIVE_COUNT_RE.match(text, number.end()):
            continue
        if _match(value, allowed, rel_tol, abs_tol):
            continue
        issues.append(value)

    return {
        "pass": not issues,
        "checked": len(numbers),
        "issues": issues,
    }


def allowed_values_from_nutrition(nutrition: dict) -> list[float]:
    """把确定性营养结果摊平成可允许的数值集合

    注意：不把 coverage 折算进来，否则模型写“每 100g”时 100 会被误判为合法。
    """
    values: list[float] = []
    for key in ("kcal", "protein", "fat", "carbs", "fiber", "sodium"):
        value = nutrition.get(key)
        if isinstance(value, (int, float)):
            values.append(float(value))
    return values


# 我们没有“每 100g”这个口径，出现即为单位混乱
UNIT_CONFUSION_RE = re.compile(r"每\s*100\s*(g|克|ml|毫升)|100\s*(g|克)\s*(含|约|仅|有)")


def has_unit_confusion(text: str) -> bool:
    return bool(UNIT_CONFUSION_RE.search(text or ""))
