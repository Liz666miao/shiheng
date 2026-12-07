"""ORM 模型定义"""
from datetime import datetime
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Index,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class Recipe(Base):
    """菜谱"""
    __tablename__ = "recipes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(50), default="")  # 分类：家常菜/凉菜/汤羹等
    cuisine: Mapped[str] = mapped_column(String(50), default="")  # 菜系：川菜/粤菜等
    tags: Mapped[str] = mapped_column(String(500), default="")  # 标签 JSON 数组字符串
    steps: Mapped[str] = mapped_column(Text, default="")  # 步骤 JSON 数组字符串
    minutes: Mapped[int] = mapped_column(Integer, default=30)  # 烹饪时间（分钟）
    difficulty: Mapped[str] = mapped_column(String(20), default="简单")  # 难度
    servings: Mapped[int] = mapped_column(Integer, default=2)  # 份量
    cookware: Mapped[str] = mapped_column(String(200), default="[]")  # 需要的厨具 JSON 数组
    image_url: Mapped[str] = mapped_column(String(500), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    knowledge_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    ingredients: Mapped[list["RecipeIngredient"]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan"
    )


class RecipeEmbedding(Base):
    __tablename__ = "recipe_embeddings"

    recipe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True, autoincrement=False,
    )
    recipe_version: Mapped[int] = mapped_column(Integer)
    model_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    document: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(1024).with_variant(JSON(), "sqlite"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index(
            "ix_recipe_embeddings_cosine", "embedding", postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ).ddl_if(dialect="postgresql"),
    )


class Ingredient(Base):
    """食材营养库（每 100g 可食部成分）"""
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    aliases: Mapped[str] = mapped_column(String(500), default="")  # 别名 JSON 数组字符串
    kcal: Mapped[float] = mapped_column(Float, nullable=True)  # 能量 kcal
    protein: Mapped[float] = mapped_column(Float, nullable=True)  # 蛋白质 g
    fat: Mapped[float] = mapped_column(Float, nullable=True)  # 脂肪 g
    carbs: Mapped[float] = mapped_column(Float, nullable=True)  # 碳水 g
    fiber: Mapped[float] = mapped_column(Float, nullable=True)  # 膳食纤维 g
    sodium: Mapped[float] = mapped_column(Float, nullable=True)  # 钠 mg
    vitamin_a: Mapped[float] = mapped_column(Float, nullable=True)  # 维生素A µg
    vitamin_b1: Mapped[float] = mapped_column(Float, nullable=True)  # 维生素B1 mg
    vitamin_b2: Mapped[float] = mapped_column(Float, nullable=True)  # 维生素B2 mg
    vitamin_c: Mapped[float] = mapped_column(Float, nullable=True)  # 维生素C mg
    vitamin_e: Mapped[float] = mapped_column(Float, nullable=True)  # 维生素E mg
    calcium: Mapped[float] = mapped_column(Float, nullable=True)  # 钙 mg
    iron: Mapped[float] = mapped_column(Float, nullable=True)  # 铁 mg
    zinc: Mapped[float] = mapped_column(Float, nullable=True)  # 锌 mg
    selenium: Mapped[float] = mapped_column(Float, nullable=True)  # 硒 µg
    potassium: Mapped[float] = mapped_column(Float, nullable=True)  # 钾 mg
    edible_rate: Mapped[float] = mapped_column(Float, default=1.0)  # 可食部比例
    allergen_codes: Mapped[str] = mapped_column(String(200), default="")  # 过敏原代码 JSON
    source: Mapped[str] = mapped_column(String(100), default="")  # 数据来源
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RecipeIngredient(Base):
    """菜谱-食材关联"""
    __tablename__ = "recipe_ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recipe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ingredient_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ingredients.id"), nullable=False, index=True
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)  # 用量
    unit: Mapped[str] = mapped_column(String(20), default="g")  # 单位：g/个/勺/片等

    recipe: Mapped["Recipe"] = relationship(back_populates="ingredients")
    ingredient: Mapped["Ingredient"] = relationship()


class UserProfile(Base):
    """用户饮食档案（当前为单机版，user_id 固定 local）"""
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, default="local")
    gender: Mapped[str] = mapped_column(String(10), default="female")  # male/female
    age: Mapped[int] = mapped_column(Integer, default=25)
    height_cm: Mapped[float] = mapped_column(Float, default=165.0)
    weight_kg: Mapped[float] = mapped_column(Float, default=55.0)
    activity: Mapped[str] = mapped_column(String(20), default="light")
    goal: Mapped[str] = mapped_column(String(20), default="maintain")  # lose/gain/maintain/control_sugar

    # 脱敏标签来源：过敏原代码、忌口食材、素食类型、辣度、时长偏好、厨具
    allergy_codes: Mapped[str] = mapped_column(String(300), default="[]")  # JSON list
    dislikes: Mapped[str] = mapped_column(String(500), default="[]")  # JSON list
    diet_type: Mapped[str] = mapped_column(String(20), default="normal")  # normal/vegetarian/vegan
    spice_level: Mapped[int] = mapped_column(Integer, default=1)  # 0 不辣 ~ 3 重辣
    max_minutes: Mapped[int] = mapped_column(Integer, default=60)
    cookware: Mapped[str] = mapped_column(String(300), default="[]")  # JSON list
    special_flags: Mapped[str] = mapped_column(String(300), default="[]")  # JSON list
    cuisine: Mapped[str] = mapped_column(String(20), default="")  # 菜系偏好，空=不限
    # HC-4：目标触及下限时，用户选择「按安全下限调整」或「仅浏览通用菜谱」
    target_mode: Mapped[str] = mapped_column(String(20), default="auto")  # auto/browse
    target_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class MealLog(Base):
    """饮食日志：一条 = 某天某餐的一项食物"""
    __tablename__ = "meal_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, default="local")
    log_date: Mapped[str] = mapped_column(String(10), index=True)  # YYYY-MM-DD
    meal_type: Mapped[str] = mapped_column(String(20), default="lunch")  # breakfast/lunch/dinner/snack
    recipe_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    food_name: Mapped[str] = mapped_column(String(200), default="")
    grams: Mapped[float | None] = mapped_column(Float, nullable=True)
    servings: Mapped[float] = mapped_column(Float, default=1.0)
    # 自定义食物的营养快照（每份）；菜谱项留空，读取时实时计算
    nutrition_json: Mapped[str] = mapped_column(Text, default="")
    idem_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RecipeFeedback(Base):
    """收藏 / 不喜欢 / 做过 / 评分"""
    __tablename__ = "recipe_feedback"
    __table_args__ = (UniqueConstraint("user_id", "recipe_id", name="uq_feedback_user_recipe"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, default="local")
    recipe_id: Mapped[int] = mapped_column(Integer, index=True)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    disliked: Mapped[bool] = mapped_column(Boolean, default=False)
    cooked: Mapped[bool] = mapped_column(Boolean, default=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1~5
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class CallLog(Base):
    """模型与工具调用日志（trace 回溯用）"""
    __tablename__ = "call_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), default="local")
    session_id: Mapped[str] = mapped_column(String(64), default="")
    intent: Mapped[str] = mapped_column(String(40), default="")
    tools: Mapped[str] = mapped_column(String(500), default="[]")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    input_text: Mapped[str] = mapped_column(Text, default="")
    output_text: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="{}")  # trace 详情 JSON
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReviewItem(Base):
    """数据审核队列（HC-5）：导入/修改先入库为草稿，审核后生效"""
    __tablename__ = "review_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20), default="recipe")  # recipe/ingredient
    action: Mapped[str] = mapped_column(String(20), default="create")  # create/update
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[str] = mapped_column(Text, default="{}")
    warnings: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending/approved/rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    """管理员操作审计"""
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(64), default="admin")
    action: Mapped[str] = mapped_column(String(80), default="")
    target: Mapped[str] = mapped_column(String(120), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SystemConfig(Base):
    """可配置阈值（热量下限、覆盖度阈值、召回条数、工具调用上限等）"""
    __tablename__ = "system_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    value: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(String(300), default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class ChatSession(Base):
    """会话索引（浏览器/小程序侧持有 session_id）"""
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, default="local")
    title: Mapped[str] = mapped_column(String(200), default="新的对话")
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
