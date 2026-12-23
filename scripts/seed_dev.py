"""Idempotently seed a default local project and virtual API key for Week 1 testing.

Run inside the API container:
    docker compose exec api python /app/scripts/seed_dev.py
"""

import asyncio
import sys
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import close_engine, get_session_factory  # noqa: E402
from app.core.security import generate_virtual_api_key  # noqa: E402
from app.models import ApiKey, Project  # noqa: E402


async def seed() -> None:
    settings = get_settings()
    session_factory = get_session_factory()
    try:
        async with session_factory() as session:
            result = await session.execute(
                select(Project).where(Project.slug == "paretollm-demo")
            )
            project = result.scalar_one_or_none()
            if project is None:
                project = Project(name="ParetoLLM Demo", slug="paretollm-demo")
                session.add(project)
                await session.flush()
                print(f"Created project: {project.name} (id={project.id})")
            else:
                print(f"Using existing project: {project.name} (id={project.id})")

            key_result = await session.execute(
                select(ApiKey).where(
                    ApiKey.project_id == project.id,
                    ApiKey.name == "local-dev-key",
                    ApiKey.is_active.is_(True),
                )
            )
            existing_key = key_result.scalar_one_or_none()
            if existing_key is not None:
                print(
                    f"Existing active virtual API key found: prefix={existing_key.key_prefix}... "
                    "(raw key is only shown once on creation; pass --rotate to create a new one)."
                )
                await session.commit()
                return

            raw_key, key_prefix, key_hash = generate_virtual_api_key(settings.virtual_api_key_prefix)
            api_key = ApiKey(
                project_id=project.id,
                name="local-dev-key",
                key_prefix=key_prefix,
                key_hash=key_hash,
                rate_limit_rpm=120,
                is_active=True,
            )
            session.add(api_key)
            await session.commit()
            print("")
            print("=== SAVE THIS VIRTUAL API KEY (shown once) ===")
            print(f"PARETOLLM_API_KEY={raw_key}")
            print("==============================================")
            print("Copy it into your local .env or pass it to scripts/smoke_test_sdk.py.")
    finally:
        await close_engine()


async def rotate_and_seed() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        result = await session.execute(select(Project).where(Project.slug == "paretollm-demo"))
        project = result.scalar_one_or_none()
        if project is not None:
            key_result = await session.execute(
                select(ApiKey).where(
                    ApiKey.project_id == project.id,
                    ApiKey.name == "local-dev-key",
                    ApiKey.is_active.is_(True),
                )
            )
            for old_key in key_result.scalars().all():
                old_key.is_active = False
            await session.commit()
    await seed()


if __name__ == "__main__":
    if "--rotate" in sys.argv:
        asyncio.run(rotate_and_seed())
    else:
        asyncio.run(seed())
