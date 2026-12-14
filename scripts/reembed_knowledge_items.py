"""Replace stored knowledge vectors with embeddings from Jina."""

import asyncio
import json
import logging
from uuid import UUID

from sqlalchemy import select

from skillfolio_api.db.session import SessionFactory, engine
from skillfolio_api.models.knowledge_item import KnowledgeItem
from skillfolio_api.services.embeddings import embed_texts

logger = logging.getLogger("skillfolio_api.embedding_backfill")
BATCH_SIZE = 32


def _item_text(item: KnowledgeItem) -> str:
    """Use the same text representation as semantic retrieval."""
    return "\n".join(
        part
        for part in (
            item.type,
            item.title,
            " ".join(item.labels),
            json.dumps(item.data, ensure_ascii=False, sort_keys=True, default=str),
        )
        if part
    )


async def _reembed_all() -> int:
    """Update embeddings in bounded batches without changing the database schema."""
    processed = 0
    last_id: UUID | None = None

    async with SessionFactory() as session:
        while True:
            statement = select(KnowledgeItem).order_by(KnowledgeItem.id).limit(BATCH_SIZE)
            if last_id is not None:
                statement = statement.where(KnowledgeItem.id > last_id)
            items = (await session.scalars(statement)).all()
            if not items:
                break

            vectors = await asyncio.to_thread(
                embed_texts,
                [_item_text(item) for item in items],
                "retrieval.passage",
            )
            for item, vector in zip(items, vectors, strict=True):
                item.embedding = vector
            await session.commit()

            processed += len(items)
            last_id = items[-1].id
            logger.info("Re-embedded knowledge items count=%d", processed)

    return processed


async def main() -> None:
    """Run the backfill and close the async database engine."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        count = await _reembed_all()
        logger.info("Knowledge embedding backfill completed total_items=%d", count)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
