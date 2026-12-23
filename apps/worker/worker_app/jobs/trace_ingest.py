import logging
from typing import Any

from app.services.proxy.telemetry import persist_trace_payload

logger = logging.getLogger(__name__)


async def ingest_trace(ctx: dict[str, Any], payload: dict[str, Any]) -> str:
    """Persist a single trace payload asynchronously from the ARQ queue."""
    session_factory = ctx["session_factory"]
    async with session_factory() as session:
        await persist_trace_payload(session, payload)
    trace_id = str(payload.get("id", "unknown"))
    logger.debug("Persisted trace %s", trace_id)
    return trace_id
