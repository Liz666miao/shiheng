"""统一配置管理 —— Pydantic Settings，从 .env 读取"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 服务
    app_name: str = "食衡"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    debug: bool = True

    # PostgreSQL + pgvector；密码通过环境中的 DATABASE_URL 提供，不设默认密码。
    # SQLite 仅供显式配置的离线测试或旧预览，不提供向量知识库能力。
    database_url: str = "postgresql+asyncpg://shiheng@127.0.0.1:55432/shiheng"

    # Redis：连接失败时缓存/限流自动降级为进程内实现
    redis_host: str = ""
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str = ""

    # 豆包 LLM
    doubao_api_key: str = ""
    doubao_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    doubao_model: str = "doubao-seed-2-1-lite-260915"

    # 嵌入服务：api = SiliconFlow 远程 API；local = fastembed 本地模型（无需 Key，可离线演示）
    embedding_provider: str = "api"
    embedding_dimensions: int = 1024
    siliconflow_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"
    embedding_base_url: str = "https://api.siliconflow.cn/v1"

    # 微信
    wechat_appid: str = ""
    wechat_secret: str = ""
    # 消息推送 Token：用于媒体检测回调签名校验
    wechat_msg_token: str = ""
    # 公网 HTTPS 地址（如 https://api.example.com），用于拼接回调与媒体地址
    public_base_url: str = ""

    # JWT
    jwt_secret_key: str = "dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_days: int = 7

    # 智能体阈值（对应 U-A6 可配置项，运行时以 system_configs 表覆盖）
    coverage_threshold: float = 0.9      # 营养数据覆盖度阈值
    kcal_min_female: int = 1200          # 女性热量下限
    kcal_min_male: int = 1500            # 男性热量下限
    retrieve_top_k: int = 30             # 召回条数
    nutrition_top_n: int = 6             # 参与营养计算与理由生成的条数
    max_tool_steps: int = 6              # 单轮工具调用上限
    max_clarify_rounds: int = 2          # 追问轮数上限
    sodium_high_mg: float = 2000         # 一餐高钠阈值
    fat_high_g: float = 40               # 一餐高脂阈值

    # 管理后台令牌（开发用）
    admin_token: str = "shiheng-admin"

    # 允许跨域的来源（逗号分隔；默认只放开本机 H5 与后台）
    cors_origins: str = (
        "http://127.0.0.1:10086,http://localhost:10086,"
        "http://127.0.0.1:10087,http://localhost:10087"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
