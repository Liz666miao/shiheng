"""显式回填已审核菜谱的 bge-m3 向量，不导入业务库或修改营养数据。"""
import argparse
import asyncio
import json

from app.db.database import AsyncSessionLocal, engine, init_db
from app.services import embedding


async def run(batch_size: int, status_only: bool) -> int:
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("此命令仅用于 PostgreSQL + pgvector；不会改写 SQLite 预览")
        await init_db()
        async with AsyncSessionLocal() as db:
            print(json.dumps(await embedding.index_status(db), ensure_ascii=False))
            if status_only:
                return 0
            if not embedding.available():
                raise ValueError("请先配置后端 SILICONFLOW_API_KEY；不会生成伪向量")
            while True:
                result = await embedding.index_recipes(db, limit=batch_size)
                await db.commit()
                print(json.dumps(result, ensure_ascii=False))
                if result["failed"] or result["stale"]:
                    return 1
                if result["remaining"] == 0:
                    return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="回填或查看已审核菜谱向量；会调用配置的嵌入 API")
    parser.add_argument("--status", action="store_true", help="只读索引状态，不调用嵌入服务")
    parser.add_argument("--batch-size", type=int, choices=range(1, 33), default=16, metavar="1..32")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.batch_size, args.status)))
