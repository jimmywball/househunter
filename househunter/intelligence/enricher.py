"""Enrichment worker: processes new listings through Claude + geocoder.

Called on a schedule to pick up ai_processed=False properties and
run them through the full intelligence pipeline.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from househunter.models import Property
from househunter.intelligence.parser import ListingParser
from househunter.intelligence.geocoder import GeoEnricher


logger = logging.getLogger(__name__)


async def enrich_pending_properties(db: AsyncSession, batch_size: int = 10):
    """
    Pull unprocessed properties and enrich them with AI + geocoding.
    Runs in batches to avoid overloading the Claude API.
    """
    result = await db.execute(
        select(Property)
        .where(Property.ai_processed == False, Property.is_active == True)
        .limit(batch_size)
    )
    properties = result.scalars().all()

    if not properties:
        logger.debug("[enricher] No properties pending enrichment")
        return

    logger.info(f"[enricher] Enriching {len(properties)} properties")
    parser = ListingParser()
    geocoder = GeoEnricher()

    for prop in properties:
        try:
            await _enrich_property(prop, parser, geocoder, db)
        except Exception as e:
            logger.error(f"[enricher] Failed to enrich property {prop.id}: {e}")
            # Mark as processed anyway to avoid infinite retries on bad data
            prop.ai_processed = True

    await db.commit()
    logger.info(f"[enricher] Finished enriching batch of {len(properties)}")


async def _enrich_property(
    prop: Property,
    parser: ListingParser,
    geocoder: GeoEnricher,
    db: AsyncSession,
):
    """Run a single property through AI parsing and geo-enrichment."""

    # --- AI Parsing ---
    parsed = parser.parse(prop.raw_text or "", prop.title or "")
    if parsed:
        prop.condition_label = parsed.get("condition_label")
        prop.condition_score = parser.condition_score(parsed.get("condition_label", ""))
        prop.structure_type = parsed.get("structure_type")
        prop.has_mains_water = parsed.get("has_mains_water")
        prop.has_city_sewage = parsed.get("has_city_sewage")
        prop.has_gas = parsed.get("has_gas")
        prop.has_lp_gas = parsed.get("has_lp_gas")
        prop.has_ac = parsed.get("has_ac")
        prop.broadband_available = parsed.get("broadband_available")
        prop.municipality_program = parsed.get("municipality_program", False)
        prop.municipality_program_details = parsed.get("municipality_program_details")
        prop.climate_zone = parsed.get("climate_zone")

        year_built = parsed.get("year_built_approx")
        if year_built and isinstance(year_built, int):
            prop.year_built = year_built

        # Store English summary in title if we don't have one
        summary = parsed.get("summary_en")
        if summary and not prop.title:
            prop.title = summary[:255]

        logger.debug(f"[enricher] AI parsed property {prop.id}: {prop.condition_label}")

    # --- Geocoding ---
    address_for_geocode = " ".join(filter(None, [prop.prefecture, prop.city, prop.address]))
    if address_for_geocode and (prop.lat is None or prop.lng is None):
        coords = geocoder.geocode_address(address_for_geocode)
        if coords:
            prop.lat, prop.lng = coords
            logger.debug(f"[enricher] Geocoded property {prop.id}: {prop.lat}, {prop.lng}")

            # Amenity distance lookup (only if we have coordinates)
            distances = geocoder.estimate_amenity_distances(prop.lat, prop.lng)
            prop.nearest_grocery_min = distances.get("nearest_grocery_min")
            prop.nearest_hospital_min = distances.get("nearest_hospital_min")
            prop.nearest_station_min = distances.get("nearest_station_min")

    prop.ai_processed = True
