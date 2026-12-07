"""智能体接口请求/响应模型"""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class AgentRequirement(BaseModel):
    meal_type: Optional[Literal["breakfast", "lunch", "dinner", "snack"]] = None
    taste: Optional[Literal["清淡", "辣", "酸甜", "下饭", "甜鲜", "微辣"]] = None
    cuisine: Optional[str] = Field(None, max_length=30)
    category: Optional[Literal["家常菜", "主食", "凉菜", "汤羹"]] = None
    max_minutes: Optional[int] = Field(None, ge=1, le=600)
    ingredients_have: list[str] = Field(default_factory=list, max_length=30)
    exclude: list[str] = Field(default_factory=list, max_length=30)
    protein_min: Optional[float] = Field(None, ge=1, le=100, description="每份蛋白质最低克数")
    meat_only: Optional[bool] = Field(None, description="用户明确要肉菜时为真")
    fiber_min: Optional[float] = Field(None, ge=1, le=40, description="每份膳食纤维最低克数")
    vitamin_c_min: Optional[float] = Field(None, ge=1, le=500, description="每份维生素C最低毫克数")
    vitamin_a_min: Optional[float] = Field(None, ge=10, le=3000, description="每份维生素A最低微克数")
    calcium_min: Optional[float] = Field(None, ge=10, le=2000, description="每份钙最低毫克数")
    iron_min: Optional[float] = Field(None, ge=1, le=50, description="每份铁最低毫克数")
    servings: Optional[int] = Field(None, ge=1, le=20)
    query: Optional[str] = Field(None, max_length=1000)


class ParsedRequirement(AgentRequirement):
    need_clarify: bool = False
    question: str = Field("", max_length=200)
    options: list[str] = Field(default_factory=list, max_length=5)


class ExtractedIngredient(BaseModel):
    raw: str = Field(..., min_length=1, max_length=100)
    qty: Optional[float] = Field(None, gt=0, le=10000, allow_inf_nan=False)
    unit: str = Field("适量", max_length=10)


class ExtractedRecipe(BaseModel):
    name: str = Field("", max_length=100)
    servings: int = Field(2, ge=1, le=20)
    items: list[ExtractedIngredient] = Field(default_factory=list, max_length=50)


class ComposedIngredient(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    grams: float = Field(..., gt=0, le=1000, allow_inf_nan=False)


class ComposedDish(BaseModel):
    name: str = Field("", max_length=50)
    method: str = Field("炒", max_length=10)
    servings: int = Field(1, ge=1, le=20)
    minutes: int = Field(20, ge=1, le=600)
    ingredients: list[ComposedIngredient] = Field(..., min_length=1, max_length=12)
    steps: list[str] = Field(default_factory=list, max_length=12)
    description: str = Field("", max_length=200)


class AgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    session_id: Optional[str] = None
    history: list[dict] = Field(default_factory=list)
    conditions: Optional[dict] = None


class AgentChatResponse(BaseModel):
    session_id: str
    reply: str = ""
    intent: str = ""
    cards: list[dict] = Field(default_factory=list)
    conditions: dict = Field(default_factory=dict)
    need_clarify: bool = False
    llm_ready: bool = True
    ai_generated: bool = True
    tool_calls: list[str] = Field(default_factory=list)
    trace_id: str = ""
    verify: dict = Field(default_factory=dict)
    interrupt: Optional[dict] = None
    finished: bool = True
    latency_ms: int = 0
    tokens: dict[str, int] = Field(default_factory=dict)


class ResumeRequest(BaseModel):
    session_id: str
    answer: dict = Field(default_factory=dict, description="用户在卡片上的选择")


class MatchRequest(BaseModel):
    items: list[dict] = Field(..., description="[{name, amount?, unit?}]")
    assume_staples: bool = True
    max_minutes: Optional[int] = None
    top_k: int = Field(8, ge=1, le=20)


class TextAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=4, max_length=2000)


class FavoriteRequest(BaseModel):
    recipe_id: int
    favorite: Optional[bool] = None
    disliked: Optional[bool] = None
    cooked: Optional[bool] = None
    rating: Optional[int] = Field(None, ge=1, le=5)
