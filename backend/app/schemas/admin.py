"""管理后台写入契约：先提交草稿，审核通过后才修改正式数据。"""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class RecipeUpsert(BaseModel):
    name: str
    category: str = "家常菜"
    cuisine: str = "家常"
    tags: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    minutes: int = 30
    difficulty: str = "简单"
    servings: int = 2
    cookware: list[str] = Field(default_factory=list, description="留空时按菜名、分类推断")
    image_url: str = ""
    description: str = ""
    ingredients: list[dict] = Field(default_factory=list)


class IngredientUpsert(BaseModel):
    name: str
    aliases: list[str] = Field(default_factory=list)
    # 未知成分保持 None；不能用 0 冒充已测得的零含量。
    kcal: Optional[float] = Field(None, allow_inf_nan=False)
    protein: Optional[float] = Field(None, allow_inf_nan=False)
    fat: Optional[float] = Field(None, allow_inf_nan=False)
    carbs: Optional[float] = Field(None, allow_inf_nan=False)
    fiber: Optional[float] = Field(None, allow_inf_nan=False)
    sodium: Optional[float] = Field(None, allow_inf_nan=False)
    edible_rate: float = Field(1.0, allow_inf_nan=False)
    allergen_codes: list[str] = Field(default_factory=list)
    source: str = ""


class ReviewDecision(BaseModel):
    status: Literal["approved", "rejected"]
    note: str = ""
    ack_warnings: bool = Field(
        False, strict=True, description="批准含非阻断告警的草稿时，必须明确传 true；不能豁免阻断问题"
    )


class ImportRequest(BaseModel):
    kind: Literal["recipe", "ingredient"] = "ingredient"
    records: list[dict] = Field(default_factory=list)
    source: str = ""


class ReindexRequest(BaseModel):
    recipe_ids: list[int] | None = Field(None, max_length=100)
    limit: int = Field(16, ge=1, le=32)


class ConfigUpdate(BaseModel):
    key: str
    value: str
