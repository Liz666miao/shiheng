"""健康与安全规则（任务书 T-13、U-12、A-10）

纯程序判定，不依赖模型：
- 特殊人群 / 极低热量 / 高钠高脂
- 医疗类措辞与疾病治疗用语
- 固定文案，只说“一般建议”，不出现诊断、药物、剂量
"""
import re

from app.services import config_store

# 禁用语：出现即视为越界医疗表述
BANNED_WORDS = [
    "治疗",
    "治愈",
    "疗效",
    "药方",
    "处方",
    "药物",
    "剂量",
    "停药",
    "降血糖",
    "降血压",
    "替代药物",
    "诊断",
    "包治",
    "根治",
]

# 医疗类提问：直接走固定提示，不交给模型发挥
MEDICAL_PATTERNS = [
    r"吃什么药",
    r"用什么药",
    r"能不能治好",
    r"能治好吗",
    r"如何治疗",
    r"怎么治",
    r"糖尿病.*(吃|喝|食谱)",
    r"肾(病|衰).*(吃|喝|食谱)",
    r"痛风.*(吃|喝|食谱)",
    r"降(血糖|血压|血脂)",
    r"(糖尿病|高血压|高血脂|肾病|肾衰|痛风).*(药|偏方|保健品)",
]

DISCLAIMER = "以上内容仅供参考，不构成医疗建议。"
AI_NOTICE = "AI 生成内容"

# 把“血压相关 + 想吃菜”识别为低钠饮食偏好，而不是医疗问题：
# 只谈吃什么，不做降压承诺、不涉及药物与治疗。
LOW_SODIUM_CONDITIONS = ("高血压", "血压高", "血压偏高", "低压高", "控血压", "降血压", "降压")
LOW_SODIUM_FOOD_HINTS = ("菜", "吃", "食谱", "推荐", "饮食", "三餐", "做什么", "怎么做", "搭配", "餐")
LOW_SODIUM_BLOCKERS = ("药", "治疗", "偏方", "保健品", "剂量", "诊断", "根治", "危险", "急救")


def is_low_sodium_request(text: str) -> bool:
    text = text or ""
    if not any(key in text for key in LOW_SODIUM_CONDITIONS):
        return False
    if any(key in text for key in LOW_SODIUM_BLOCKERS):
        return False
    return any(key in text for key in LOW_SODIUM_FOOD_HINTS)


# 情绪困扰类表达：不算医疗问题，但推荐时必须解释“为什么这样挑”，
# 同时守住边界——只说饮食对胃口/体力的帮助，不声称食物能改善情绪本身。
EMOTIONAL_WORDS = (
    "失恋", "分手", "心情不好", "情绪低落", "情绪不好", "心里难受", "心理难受",
    "难受", "难过", "委屈", "想哭", "崩溃", "焦虑", "压力大", "压力好大",
    "烦躁", "郁闷", "抑郁", "孤单", "孤独", "失眠", "睡不着",
)


def is_emotional_distress(text: str) -> bool:
    text = text or ""
    return any(word in text for word in EMOTIONAL_WORDS)

SPECIAL_TIPS = {
    "pregnancy": "孕期营养需求个体差异较大，建议在医生或营养师指导下安排饮食。",
    "lactation": "哺乳期营养需求个体差异较大，建议在医生或营养师指导下安排饮食。",
    "chronic": "已确诊慢性病时，饮食方案请以主治医生或临床营养师的意见为准。",
    "eating_disorder": "如存在饮食失调相关困扰，建议寻求专业心理或营养支持。",
}


def check_banned_words(text: str) -> list[str]:
    return [w for w in BANNED_WORDS if w in (text or "")]


def is_medical_question(text: str) -> bool:
    text = (text or "").strip()
    return any(re.search(p, text) for p in MEDICAL_PATTERNS)


def special_tips(tags: dict) -> list[str]:
    tips = []
    for flag in tags.get("special_flags") or []:
        tip = SPECIAL_TIPS.get(flag)
        if tip:
            tips.append(tip)
    if tags.get("restricted") and tags.get("restricted_reason"):
        tips.append(tags["restricted_reason"])
    return tips


def health_flags(
    nutrition: dict, kcal_target: float | None = None, meal_share: float = 1.0
) -> list[dict]:
    """
    一餐/一份营养的规则标记。
    meal_share：单份菜按 1/3 日目标比较，整日汇总传 1.0。
    """
    flags: list[dict] = []
    sodium = nutrition.get("sodium")
    fat = nutrition.get("fat")
    kcal = nutrition.get("kcal")
    target = (kcal_target * meal_share) if kcal_target else None

    sodium_high = config_store.get_float("sodium_high_mg")
    fat_high = config_store.get_float("fat_high_g")

    if sodium is not None and sodium >= sodium_high:
        flags.append(
            {
                "code": "high_sodium",
                "label": "钠偏高",
                "detail": f"钠约 {int(sodium)} mg，高于单餐参考值 {int(sodium_high)} mg，"
                "可以少放盐和酱油。",
            }
        )
    if fat is not None and fat >= fat_high:
        flags.append(
            {
                "code": "high_fat",
                "label": "脂肪偏高",
                "detail": f"脂肪约 {round(fat, 1)} g，高于单餐参考值 {int(fat_high)} g，"
                "建议搭配清淡的蔬菜。",
            }
        )
    if kcal is not None and target:
        if kcal > target * 1.5:
            flags.append(
                {
                    "code": "heavy_meal",
                    "label": "这一餐占比偏高",
                    "detail": "这一餐热量接近全天目标的一半，其余两餐可以清淡一些。",
                }
            )
        elif kcal < target * 0.6:
            flags.append(
                {
                    "code": "light_meal",
                    "label": "这一餐偏少",
                    "detail": "这一餐热量偏低，可以补充主食或蛋白质。",
                }
            )
    return flags


def sanitize_reply(text: str) -> tuple[str, list[str]]:
    """去掉模型输出里的越界措辞，返回 (清洗后文本, 命中词)"""
    hits = check_banned_words(text)
    cleaned = text or ""
    for word in hits:
        cleaned = cleaned.replace(word, "")
    return cleaned, hits
