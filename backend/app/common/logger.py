"""日志配置"""
import sys
from loguru import logger

logger.remove()
logger.add(
    sys.stdout,
    level="INFO",
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
)
logger.add("logs/app.log", rotation="10 MB", retention="7 days", level="DEBUG")

__all__ = ["logger"]
