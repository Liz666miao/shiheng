"""档案与目标相关的请求模型"""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Gender = Literal["male", "female"]
Activity = Literal["sedentary", "light", "moderate", "active", "very_active"]
Goal = Literal["lose", "gain", "maintain", "control_sugar"]
DietType = Literal["normal", "vegetarian", "vegan"]

MAX_LIST_ITEMS = 30
MAX_ITEM_LEN = 30


class ProfileUpdate(BaseModel):
    gender: Gender = "female"
    age: int = Field(25, ge=10, le=100)
    height_cm: float = Field(165, ge=100, le=230)
    weight_kg: float = Field(55, ge=25, le=200)
    activity: Activity = "light"
    goal: Goal = "maintain"
    allergy_codes: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)
    diet_type: DietType = "normal"
    spice_level: int = Field(1, ge=0, le=3)
    max_minutes: int = Field(60, ge=5, le=180)
    cookware: list[str] = Field(default_factory=list)
    cuisine: str = ""
    special_flags: list[str] = Field(default_factory=list)

    @field_validator("allergy_codes", "dislikes", "cookware", "special_flags")
    @classmethod
    def _limit_items(cls, value: list[str]) -> list[str]:
        """限制条目数量与长度，避免把超长文本带进提示词"""
        if len(value) > MAX_LIST_ITEMS:
            raise ValueError(f"最多 {MAX_LIST_ITEMS} 条")
        if any(len(str(v)) > MAX_ITEM_LEN for v in value):
            raise ValueError(f"单条不超过 {MAX_ITEM_LEN} 个字符")
        return value


class ProfileOut(ProfileUpdate):
    bmi: Optional[float] = None
    targets: dict = Field(default_factory=dict)
    tags: dict = Field(default_factory=dict)
    allergy_options: list[dict] = Field(default_factory=list)
    target_mode: Literal["auto", "browse"] = "auto"


class TargetDecision(BaseModel):
    """HC-4 高风险目标确认：adjust=接受安全下限；browse=仅浏览通用菜谱"""
    action: Literal["adjust", "browse"]
