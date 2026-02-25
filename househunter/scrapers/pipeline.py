"""Ingestion pipeline: takes NormalizedListings → deduplicates → saves to DB.

Called by the scheduler after each scrape run. New listings are flagged
for AI enrichment (ai_processed=False) which the intelligence worker picks up.
"""

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from househunter.models import Property
from househunter.scrapers.base import NormalizedListing


logger = logging.getLogger(__name__)


async def ingest_listings(
    listings: list[NormalizedListing],
    db: AsyncSession,
) -> tuple[int, int]:
    """
    Save listings to DB with deduplication.

    Dedup strategy:
    1. Skip if source_url already exists and content_hash is unchanged.
    2. Update last_seen_at if URL exists but content changed.
    3. Insert as new if URL is unseen.

    Returns (new_count, updated_count).
    """
    new_count = 0
    updated_count = 0

    for listing in listings:
        if not listing.source_url:
            continue

        result = await db.execute(
            select(Property).where(Property.source_url == listing.source_url)
        )
        existing = result.scalar_one_or_none()

        if existing is None:
            # New listing
            prop = Property(
                source_url=listing.source_url,
                source_name=listing.source_name,
                title=listing.title,
                raw_text=listing.raw_text,
                images_json=listing.to_dict()["images_json"],
                prefecture=listing.prefecture,
                city=listing.city,
                address=listing.address,
                price=listing.price,
                is_free=listing.is_free,
                land_area_sqm=listing.land_area_sqm,
                building_area_sqm=listing.building_area_sqm,
                content_hash=listing.content_hash(),
                first_seen_at=datetime.utcnow(),
                last_seen_at=datetime.utcnow(),
                is_active=True,
                ai_processed=False,
            )
            db.add(prop)
            new_count += 1
            logger.debug(f"[pipeline] New: {listing.source_url}")

        else:
            new_hash = listing.content_hash()
            existing.last_seen_at = datetime.utcnow()
            existing.is_active = True

            if existing.content_hash != new_hash:
                # Content changed — update and re-queue for AI processing
                existing.raw_text = listing.raw_text
                existing.title = listing.title or existing.title
                existing.price = listing.price if listing.price is not None else existing.price
                existing.content_hash = new_hash
                existing.ai_processed = False  # Re-process updated content
                updated_count += 1
                logger.debug(f"[pipeline] Updated: {listing.source_url}")

    await db.commit()
    logger.info(f"[pipeline] Ingested {len(listings)} → {new_count} new, {updated_count} updated")
    return new_count, updated_count


async def mark_inactive(source_name: str, active_urls: list[str], db: AsyncSession) -> int:
    """Mark properties from a source as inactive if they weren't in the latest scrape."""
    result = await db.execute(
        select(Property).where(
            Property.source_name == source_name,
            Property.is_active == True,
        )
    )
    properties = result.scalars().all()

    active_set = set(active_urls)
    marked = 0
    for prop in properties:
        if prop.source_url not in active_set:
            prop.is_active = False
            marked += 1

    if marked:
        await db.commit()
        logger.info(f"[pipeline] Marked {marked} listings inactive from {source_name}")

    return marked
