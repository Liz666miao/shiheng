"""能量目标相关的 Pydantic 模型"""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class EnergyRequest(BaseModel):
    """能量目标计算请求"""
    gender: Literal["male", "female"] = Field(..., description="性别")
    age: int = Field(..., ge=1, le=120, description="年龄")
    height_cm: float = Field(..., ge=50, le=250, description="身高 cm")
    weight_kg: float = Field(..., ge=10, le=300, description="体重 kg")
    activity: Literal["sedentary", "light", "moderate", "active", "very_active"] = Field(
        "light", description="活动水平"
    )
    goal: Literal["lose", "maintain", "gain"] = Field("maintain", description="目标：减脂/维持/增肌")


class EnergyTargets(BaseModel):
    """能量目标计算结果"""
    bmi: float
    bmr: Optional[int] = None
    tdee: Optional[int] = None
    activity_factor: Optional[float] = None
    kcal: Optional[int] = None
    protein_g: Optional[int] = None
    fat_g: Optional[int] = None
    carbs_g: Optional[int] = None
    fiber_g: Optional[int] = None
    restricted: bool = False
    reason: str = ""
