"""能量估算接口（任务书 U-02）"""
from fastapi import APIRouter

from app.schemas.energy import EnergyRequest, EnergyTargets
from app.services.energy import calc_daily_targets, calc_tdee, is_restricted

router = APIRouter(prefix="/energy", tags=["能量"])


@router.post("/targets", response_model=EnergyTargets)
async def energy_targets(req: EnergyRequest):
    """
    根据身体数据计算 BMR / TDEE / 每日营养目标。
    未成年人或低 BMI 减脂会返回受限提示，不给个性化热量目标。
    """
    bmi = round(req.weight_kg / ((req.height_cm / 100) ** 2), 1)
    restricted, reason = is_restricted(req.age, bmi, req.goal)

    if req.age < 18:
        # 未成年人公式不适用，仅返回 BMI 与提示
        return EnergyTargets(bmi=bmi, restricted=restricted, reason=reason)

    if restricted:
        # 低 BMI 减脂：保留代谢数据，但不给热量目标
        tdee_info = calc_tdee(req.gender, req.weight_kg, req.height_cm, req.age, req.activity)
        return EnergyTargets(**tdee_info, bmi=bmi, restricted=True, reason=reason)

    targets = calc_daily_targets(
        req.gender, req.weight_kg, req.height_cm, req.age, req.activity, req.goal
    )
    targets.pop("restricted", None)
    return EnergyTargets(bmi=bmi, restricted=False, reason="", **targets)
