"""文本食谱确认请求：只接受可重新标准化的食材名称与用量。"""
from typing import Literal, Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.nutrition import MAX_INGREDIENT_GRAMS, to_grams


class TextConfirmItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    name: str = Field(min_length=1, max_length=100, validation_alias=AliasChoices("name", "raw"))
    grams: float | None = Field(None, gt=0, le=MAX_INGREDIENT_GRAMS, allow_inf_nan=False)
    amount: float | None = Field(None, gt=0, le=1_000_000, allow_inf_nan=False)
    unit: str = Field("g", min_length=1, max_length=20)
    ignored: bool = Field(False, strict=True, validation_alias=AliasChoices("ignored", "ignore"))
    status: Literal["resolved", "assumed", "unresolved", "ignored"] | None = None

    @field_validator("grams", "amount", mode="before")
    @classmethod
    def reject_boolean_quantity(cls, value):
        if isinstance(value, bool):
            raise ValueError("用量必须为正数，不能是布尔值")
        return value

    @model_validator(mode="after")
    def require_quantity(self) -> Self:
        if self.grams is None:
            if self.amount is None:
                raise ValueError("请填写正数克数，或填写数量和单位")
            to_grams(self.amount, self.unit, self.name)
        return self


class TextConfirmRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    name: str = Field("粘贴的食谱", min_length=1, max_length=200)
    servings: int = Field(2, ge=1, le=100, strict=True)
    items: list[TextConfirmItem] = Field(min_length=1, max_length=100)
