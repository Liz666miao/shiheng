"""FastAPI 应用入口"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.v1 import router as api_router
from app.common.logger import logger
from app.db.database import AsyncSessionLocal, init_db
from app.services import config_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"🚀 {settings.app_name} 启动中...")
    await init_db()
    async with AsyncSessionLocal() as db:
        await config_store.load_configs(db)
    try:
        yield
    finally:
        from app.core.redis import close_redis
        from app.external.llm import doubao

        await doubao.close()
        await close_redis()
    logger.info(f"👋 {settings.app_name} 已关闭")


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="基于大语言模型的个性化菜谱推荐与营养分析系统",
    lifespan=lifespan,
)

# CORS：只放开本机 H5 / 后台（可用 CORS_ORIGINS 覆盖）；不使用 Cookie 凭据
_cors_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 路由
app.include_router(api_router)


@app.get("/health", tags=["系统"])
async def health():
    """健康检查"""
    return {"status": "ok", "app": settings.app_name, "version": "1.0.0"}


@app.get("/", tags=["系统"])
async def root():
    return {
        "app": settings.app_name,
        "docs": "/docs",
        "health": "/health",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )
