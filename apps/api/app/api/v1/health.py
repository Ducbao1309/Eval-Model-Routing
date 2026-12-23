from fastapi import APIRouter
from sqlalchemy import text

from app.core.database import get_session_factory
from app.core.redis import get_redis

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict[str, str]:
    db_status = "ok"
    redis_status = "ok"

    try:
        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    try:
        redis = await get_redis()
        await redis.ping()
    except Exception:
        redis_status = "error"

    overall = "ok" if db_status == "ok" and redis_status == "ok" else "degraded"
    return {
        "status": overall,
        "postgres": db_status,
        "redis": redis_status,
    }
