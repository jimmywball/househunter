"""Criteria matching engine.

Evaluates properties against saved CriteriaProfiles and triggers alerts
for matches that haven't been alerted before.
"""

import json
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from househunter.models import Alert, CriteriaProfile, Property


logger = logging.getLogger(__name__)


def property_matches_criteria(prop: Property, profile: CriteriaProfile) -> bool:
    """
    Return True if a property satisfies all constraints in the profile.
    None/unset profile fields mean "don't care" — they never filter out a listing.
    """

    # --- Region / prefecture ---
    if profile.regions_json:
        regions = json.loads(profile.regions_json)
        if regions:
            prop_region = prop.prefecture or ""
            if not any(r in prop_region or prop_region in r for r in regions):
                return False

    # --- Climate zone ---
    if profile.climate_zones_json:
        zones = json.loads(profile.climate_zones_json)
        if zones and prop.climate_zone and prop.climate_zone not in zones:
            return False

    # --- Price ---
    if profile.free_listings_only and not prop.is_free:
        return False
    if profile.max_price is not None and prop.price is not None:
        if prop.price > profile.max_price:
            return False

    # --- Size ---
    if profile.min_land_sqm is not None and prop.land_area_sqm is not None:
        if prop.land_area_sqm < profile.min_land_sqm:
            return False
    if profile.min_building_sqm is not None and prop.building_area_sqm is not None:
        if prop.building_area_sqm < profile.min_building_sqm:
            return False
    if profile.max_building_sqm is not None and prop.building_area_sqm is not None:
        if prop.building_area_sqm > profile.max_building_sqm:
            return False

    # --- Structure type ---
    if profile.structure_types_json:
        types = json.loads(profile.structure_types_json)
        if types and prop.structure_type and prop.structure_type not in types:
            return False

    # --- Condition ---
    if profile.max_condition_level is not None and prop.condition_score:
        if prop.condition_score > profile.max_condition_level:
            return False

    # --- Municipality program ---
    if profile.municipality_program_required and not prop.municipality_program:
        return False

    # --- Amenity distances ---
    if profile.max_grocery_min is not None and prop.nearest_grocery_min is not None:
        if prop.nearest_grocery_min > profile.max_grocery_min:
            return False
    if profile.max_hospital_min is not None and prop.nearest_hospital_min is not None:
        if prop.nearest_hospital_min > profile.max_hospital_min:
            return False

    # --- Infrastructure ---
    if profile.broadband_required and prop.broadband_available is False:
        return False
    if profile.mains_water_required and prop.has_mains_water is False:
        return False

    return True


async def run_matching(db: AsyncSession) -> list[tuple[Property, CriteriaProfile]]:
    """
    Match all newly enriched properties against all active criteria profiles.
    Returns pairs (property, profile) that need alerts sent.
    Deduplicates: won't return a pair that already has an Alert row.
    """
    # Get enriched, active properties
    props_result = await db.execute(
        select(Property).where(
            Property.ai_processed == True,
            Property.is_active == True,
        )
    )
    properties = props_result.scalars().all()

    # Get active profiles
    profiles_result = await db.execute(
        select(CriteriaProfile).where(CriteriaProfile.is_active == True)
    )
    profiles = profiles_result.scalars().all()

    if not properties or not profiles:
        return []

    # Load existing alert pairs to avoid duplicates
    alerts_result = await db.execute(select(Alert))
    existing_alerts = {
        (a.property_id, a.criteria_profile_id)
        for a in alerts_result.scalars().all()
    }

    matches = []
    for prop in properties:
        for profile in profiles:
            if (prop.id, profile.id) in existing_alerts:
                continue
            if property_matches_criteria(prop, profile):
                matches.append((prop, profile))
                logger.info(
                    f"[matching] Property {prop.id} matches profile '{profile.name}' ({profile.notify_email})"
                )

    return matches


async def record_alerts(
    matches: list[tuple[Property, CriteriaProfile]],
    db: AsyncSession,
):
    """Save Alert rows for matched pairs."""
    for prop, profile in matches:
        alert = Alert(
            property_id=prop.id,
            criteria_profile_id=profile.id,
            sent_at=datetime.utcnow(),
        )
        db.add(alert)
    await db.commit()
