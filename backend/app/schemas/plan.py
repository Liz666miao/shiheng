"""膳食计划与采购清单请求模型"""
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class DayPlanRequest(BaseModel):
    date: Optional[date] = None
    meal_count: int = Field(3, ge=2, le=3, description="2=午晚餐，3=三餐")
    exclude_ids: list[int] = Field(
        default_factory=list, max_length=30, description="换一套时排除已展示的菜谱"
    )


class ShoppingListRequest(BaseModel):
    recipe_ids: list[int] = Field(..., min_length=1, max_length=20)
    include_staples: bool = Field(False, description="是否把常备调料也列入采购")
