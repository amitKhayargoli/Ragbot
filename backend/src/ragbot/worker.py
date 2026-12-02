import asyncio
import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ragbot.database import create_engine, database_session_scope
from ragbot.ingestion import discover_run, ingest_run
from ragbot.models import WebsiteCrawlRun
from ragbot.settings import get_settings

logger = logging.getLogger(__name__)


async def _claim_next(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, str] | None:
    async with database_session_scope(factory) as session:
        run = await session.scalar(
            select(WebsiteCrawlRun)
            .where(WebsiteCrawlRun.status == "queued")
            .order_by(WebsiteCrawlRun.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if run is None:
            return None
        run.status = "claimed"
        return run.id, run.kind


async def run_worker() -> None:
    settings = get_settings()
    if not settings.ingestion_enabled:
        raise RuntimeError("Website ingestion is disabled by INGESTION_ENABLED.")
    engine = create_engine(settings)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with database_session_scope(factory) as session:
            await session.execute(
                update(WebsiteCrawlRun)
                .where(WebsiteCrawlRun.status == "claimed")
                .values(status="queued")
            )
        while True:
            claimed = await _claim_next(factory)
            if claimed is None:
                await asyncio.sleep(1)
                continue
            run_id, kind = claimed
            try:
                if kind == "discovery":
                    await discover_run(run_id)
                elif kind == "ingestion":
                    await ingest_run(run_id)
                else:
                    raise RuntimeError(f"Unsupported crawl kind: {kind}")
            except Exception:
                logger.exception("Ingestion run failed", extra={"run_id": str(run_id)})
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_worker())
