"""饮食记录的自然语言解析（纯函数 + 食材匹配）。

从对话流（flows.py）抽出来，让餐盘的手动添加也能复用同一套解析逻辑：
输「一个苹果两根香蕉」自动拆成苹果 + 香蕉，估算克数并算出营养。
本模块不依赖 agents/tools，避免循环 import。
"""
from __future__ import annotations

import json
import re

from sqlalchemy import select

from app.db.models import Ingredient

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
    "鱼": 250.0,  # 一条鱼可食部约 250g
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


def cn_to_num(text: str) -> float | None:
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


def split_food_amount(text: str) -> tuple[str, float | None]:
    """「200克鸡胸肉」→ ("鸡胸肉", 200.0)；「2斤苹果」→ ("苹果", 1000.0)；「三两牛肉」→ ("牛肉", 150.0)。"""
    matched = AMOUNT_RE.search(text)
    if matched:
        grams = float(matched.group(1))
        food = (text[: matched.start()] + text[matched.end():]).strip(" 的")
        return food, grams
    matched = WEIGHT_RE.search(text)
    if matched:
        count = cn_to_num(matched.group(1))
        if count is not None:
            grams = count * (500.0 if matched.group(2) == "斤" else 50.0)
            food = (text[: matched.start()] + text[matched.end():]).strip(" 的")
            return food, grams
    return text.strip(), None


def split_count_prefix(text: str) -> tuple[str, float | None]:
    """「一个苹果」→ ("苹果", 1.0)；「两根香蕉」→ ("香蕉", 2.0)。没有数量前缀原样返回。"""
    matched = QTY_PREFIX_RE.match(text)
    if not matched:
        return text.strip(), None
    return text[matched.end():].strip(), cn_to_num(matched.group(1))


def split_food_tokens(part: str) -> list[str]:
    """把食物短语切成单个食材/菜：先按 、，,和 等切，再按「数词+量词」边界切。"""
    tokens: list[str] = []
    for seg in FOOD_SPLIT.split(part):
        for piece in QTY_BOUNDARY_RE.split(seg):
            piece = piece.strip(" 。.!！,，")
            if piece:
                tokens.append(piece)
    return tokens


def parse_eaten_foods(message: str) -> list[str]:
    """从「我吃了A和B」「我中午吃了一个苹果两根香蕉」里取出食物名，取不到返回空。"""
    last = None
    for matched in EATEN_VERB_RE.finditer(message):
        last = matched
    if last is None:
        return []
    part = _LEADING_STRIP_RE.sub("", message[last.end():], count=1).strip(" 。.!！,，")
    return split_food_tokens(part)


async def find_ingredient_by_name(db, name: str):
    """按食材名精确匹配，其次匹配别名（aliases JSON 数组）。"""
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
