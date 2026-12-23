import time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.providers.registry import list_configured_models
from app.schemas.proxy import ChatCompletionRequest
from app.services.proxy.gateway import authenticate_virtual_key, handle_chat_completions

router = APIRouter(prefix="/v1", tags=["proxy"])


@router.get("/models")
async def list_models() -> dict[str, object]:
    settings = get_settings()
    return {
        "object": "list",
        "data": list_configured_models(settings),
    }


@router.post("/chat/completions", response_model=None)
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> JSONResponse | StreamingResponse:
    t_start = time.perf_counter()
    api_key = await authenticate_virtual_key(authorization, db)
    payload = body.model_dump(exclude_none=True)
    return await handle_chat_completions(
        payload=payload,
        api_key=api_key,
        http_client=request.app.state.http_client,
        t_start=t_start,
    )
