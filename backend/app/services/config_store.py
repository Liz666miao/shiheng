"""运行时可配置阈值（对应任务书 U-A6）

system_configs 表覆盖 settings 默认值，管理员修改后立即生效。
进程内缓存一份，避免每次节点执行都查库。
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import SystemConfig

# 可配置项：key -> (settings 默认值, 类型, 说明)
CONFIG_SPECS: dict[str, tuple[object, type, str]] = {
    "coverage_threshold": (settings.coverage_threshold, float, "营养数据覆盖度阈值，低于则标「不完整」"),
    "kcal_min_female": (settings.kcal_min_female, int, "女性每日热量下限 kcal"),
    "kcal_min_male": (settings.kcal_min_male, int, "男性每日热量下限 kcal"),
    "retrieve_top_k": (settings.retrieve_top_k, int, "召回条数"),
    "nutrition_top_n": (settings.nutrition_top_n, int, "参与营养计算与理由生成的条数"),
    "max_tool_steps": (settings.max_tool_steps, int, "单轮工具调用步数上限"),
    "max_clarify_rounds": (settings.max_clarify_rounds, int, "追问轮数上限"),
    "sodium_high_mg": (settings.sodium_high_mg, float, "单餐高钠阈值 mg"),
    "low_sodium_mg_per_serving": (600.0, float, "低钠菜谱每份钠上限 mg"),
    "fat_high_g": (settings.fat_high_g, float, "单餐高脂阈值 g"),
    # 排序权重（U-07：排序公式与权重写入论文，改变反馈后排序变化可复现）
    "w_taste": (0.30, float, "口味匹配权重"),
    "w_nutrition": (0.30, float, "营养目标贴合度权重"),
    "w_time": (0.20, float, "时长权重"),
    "w_feedback": (0.20, float, "历史反馈权重"),
    "rrf_k": (60, int, "RRF 融合常数 k"),
    # 成本估算单价（元/千 token），按豆包 lite 量级给出，管理员可改
    "price_in_per_1k": (0.0008, float, "输入 token 单价（元/千 token）"),
    "price_out_per_1k": (0.002, float, "输出 token 单价（元/千 token）"),
}

_cache: dict[str, str] = {}


async def load_configs(db: AsyncSession) -> None:
    """启动时或后台修改后刷新缓存"""
    rows = (await db.execute(select(SystemConfig))).scalars().all()
    _cache.clear()
    for row in rows:
        _cache[row.key] = row.value


def _raw(key: str) -> str:
    if key in _cache:
        return _cache[key]
    default = CONFIG_SPECS.get(key, (None, str, ""))[0]
    return "" if default is None else str(default)


def _cast(key: str):
    value = _raw(key)
    default, typ, _ = CONFIG_SPECS.get(key, (None, str, ""))
    try:
        return typ(value)
    except (TypeError, ValueError):
        return default


def get_float(key: str) -> float:
    return _cast(key)  # type: ignore[return-value]


def get_int(key: str) -> int:
    return _cast(key)  # type: ignore[return-value]


def get_text(key: str, default: str = "") -> str:
    return _raw(key) or default


async def set_value(db: AsyncSession, key: str, value: str) -> None:
    row = (
        await db.execute(select(SystemConfig).where(SystemConfig.key == key))
    ).scalar_one_or_none()
    spec = CONFIG_SPECS.get(key, ("", str, ""))
    if row is None:
        row = SystemConfig(key=key, value=value, description=str(spec[2]))
        db.add(row)
    else:
        row.value = value
    _cache[key] = value
    await db.flush()


def all_values() -> dict:
    return {
        key: {
            "value": _cast(key),
            "default": spec[0],
            "description": spec[2],
        }
        for key, spec in CONFIG_SPECS.items()
    }
