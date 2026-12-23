import logging
from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.database import close_engine, get_session_factory
from app.core.logging import setup_logging
from worker_app.jobs.trace_ingest import ingest_trace

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    ctx["session_factory"] = get_session_factory()
    logger.info("ParetoLLM ARQ worker started")


async def shutdown(ctx: dict[str, Any]) -> None:
    await close_engine()
    logger.info("ParetoLLM ARQ worker stopped")


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    functions = [ingest_trace]
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 20
    job_timeout = 120
