"""API routes for property listing and detail."""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from househunter.database import get_db
from househunter.models import Property


router = APIRouter(prefix="/api/properties", tags=["properties"])


@router.get("/")
async def list_properties(
    prefecture: Optional[str] = Query(None),
    max_price: Optional[int] = Query(None),
    condition: Optional[str] = Query(None),
    min_land_sqm: Optional[float] = Query(None),
    municipality_program: Optional[bool] = Query(None),
    is_free: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List active properties with optional filters."""
    filters = [Property.is_active == True]

    if prefecture:
        filters.append(Property.prefecture.ilike(f"%{prefecture}%"))
    if max_price is not None:
        filters.append(Property.price <= max_price)
    if condition:
        filters.append(Property.condition_label == condition)
    if min_land_sqm is not None:
        filters.append(Property.land_area_sqm >= min_land_sqm)
    if municipality_program is not None:
        filters.append(Property.municipality_program == municipality_program)
    if is_free is not None:
        filters.append(Property.is_free == is_free)

    offset = (page - 1) * per_page
    result = await db.execute(
        select(Property)
        .where(and_(*filters))
        .order_by(Property.first_seen_at.desc())
        .offset(offset)
        .limit(per_page)
    )
    properties = result.scalars().all()

    return {
        "page": page,
        "per_page": per_page,
        "properties": [_serialize(p) for p in properties],
    }


@router.get("/{property_id}")
async def get_property(property_id: int, db: AsyncSession = Depends(get_db)):
    """Get a single property by ID."""
    result = await db.execute(select(Property).where(Property.id == property_id))
    prop = result.scalar_one_or_none()
    if prop is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Property not found")
    return _serialize(prop)


def _serialize(prop: Property) -> dict:
    return {
        "id": prop.id,
        "source_url": prop.source_url,
        "source_name": prop.source_name,
        "title": prop.title,
        "prefecture": prop.prefecture,
        "city": prop.city,
        "address": prop.address,
        "lat": prop.lat,
        "lng": prop.lng,
        "price": prop.price,
        "is_free": prop.is_free,
        "land_area_sqm": prop.land_area_sqm,
        "building_area_sqm": prop.building_area_sqm,
        "structure_type": prop.structure_type,
        "condition_label": prop.condition_label,
        "condition_score": prop.condition_score,
        "municipality_program": prop.municipality_program,
        "municipality_program_details": prop.municipality_program_details,
        "has_mains_water": prop.has_mains_water,
        "has_city_sewage": prop.has_city_sewage,
        "broadband_available": prop.broadband_available,
        "climate_zone": prop.climate_zone,
        "nearest_grocery_min": prop.nearest_grocery_min,
        "nearest_hospital_min": prop.nearest_hospital_min,
        "nearest_station_min": prop.nearest_station_min,
        "images": prop.images(),
        "first_seen_at": prop.first_seen_at.isoformat() if prop.first_seen_at else None,
        "last_seen_at": prop.last_seen_at.isoformat() if prop.last_seen_at else None,
    }
