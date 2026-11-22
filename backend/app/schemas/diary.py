"""饮食日志请求模型"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

MealType = Literal["breakfast", "lunch", "dinner", "snack"]


class DiaryCreate(BaseModel):
    date: str = Field(..., description="YYYY-MM-DD")
    meal_type: MealType = "lunch"
    recipe_id: Optional[int] = None
    food_name: str = ""
    grams: Optional[float] = Field(None, ge=1, le=5000)
    servings: float = Field(1, ge=0.1, le=10)
    idem_key: Optional[str] = None


class DiaryEntryOut(BaseModel):
    id: int
    date: str
    meal_type: str
    recipe_id: Optional[int] = None
    food_name: str = ""
    grams: Optional[float] = None
    servings: float = 1
    nutrition: dict = Field(default_factory=dict)
