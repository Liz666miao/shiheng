"""菜谱相关的 Pydantic 模型"""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class IngredientItem(BaseModel):
    """食材项"""
    name: str
    amount: float
    unit: str = "g"


class NutritionInfo(BaseModel):
    """营养信息（每份）"""
    kcal: Optional[float] = Field(None, description="能量 kcal")
    protein: Optional[float] = Field(None, description="蛋白质 g")
    fat: Optional[float] = Field(None, description="脂肪 g")
    carbs: Optional[float] = Field(None, description="碳水 g")
    fiber: Optional[float] = Field(None, description="膳食纤维 g")
    sodium: Optional[float] = Field(None, description="钠 mg")
    vitamin_a: Optional[float] = Field(None, description="维生素A µg")
    vitamin_b1: Optional[float] = Field(None, description="维生素B1 mg")
    vitamin_b2: Optional[float] = Field(None, description="维生素B2 mg")
    vitamin_c: Optional[float] = Field(None, description="维生素C mg")
    vitamin_e: Optional[float] = Field(None, description="维生素E mg")
    calcium: Optional[float] = Field(None, description="钙 mg")
    iron: Optional[float] = Field(None, description="铁 mg")
    zinc: Optional[float] = Field(None, description="锌 mg")
    selenium: Optional[float] = Field(None, description="硒 µg")
    potassium: Optional[float] = Field(None, description="钾 mg")
    coverage: float = Field(1.0, description="数据覆盖度 0~1")
    warnings: list[str] = Field(default_factory=list)


class RecipeBrief(BaseModel):
    """菜谱简要信息（列表用）"""
    id: int
    name: str
    category: str = ""
    cuisine: str = ""
    tags: list[str] = Field(default_factory=list)
    minutes: int = 30
    difficulty: str = "简单"
    servings: int = 2
    image_url: str = ""
    description: str = ""
    nutrition: Optional[NutritionInfo] = None
    ai_generated: bool = False
    reason_source: str = "description"


class RecipeDetail(RecipeBrief):
    """菜谱详情"""
    steps: list[str] = Field(default_factory=list)
    ingredients: list[IngredientItem] = Field(default_factory=list)


class RecommendRequest(BaseModel):
    """推荐请求"""
    taste: Optional[str] = Field(None, description="口味偏好，如清淡/辣/酸甜")
    cuisine: Optional[str] = Field(None, description="菜系偏好")
    max_minutes: Optional[int] = Field(None, ge=1, le=600, description="最大烹饪时间")
    category: Optional[str] = Field(None, description="分类，如家常菜/汤羹")
    ingredients_have: Optional[list[str]] = Field(None, description="已有食材")
    exclude: Optional[list[str]] = Field(None, description="排除食材/忌口")
    exclude_ids: Optional[list[int]] = Field(None, max_length=200, description="排除的菜谱 ID（换一批时不重复出现）")
    top_k: int = Field(10, ge=1, le=50, description="返回数量")
    use_llm: bool = Field(True, description="是否用 LLM 生成推荐理由")


class ChatMessage(BaseModel):
    """对话消息"""
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    """自然语言推荐请求"""
    message: str = Field(..., min_length=1, max_length=300, description="用户这句话")
    history: list[ChatMessage] = Field(default_factory=list, description="最近几轮对话")
    conditions: Optional[dict] = Field(None, description="上一轮已确认的条件")


class ChatResponse(BaseModel):
    """自然语言推荐结果"""
    reply: str
    conditions: dict = Field(default_factory=dict)
    recipes: list[RecipeBrief] = Field(default_factory=list)
    need_clarify: bool = False
    llm_ready: bool = True
