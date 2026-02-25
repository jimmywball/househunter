"""API routes for criteria profiles (saved searches)."""

import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from househunter.database import get_db
from househunter.models import CriteriaProfile


router = APIRouter(prefix="/api/profiles", tags=["profiles"])


class ProfileCreate(BaseModel):
    name: str
    notify_email: str
    alert_frequency: str = "immediate"  # immediate / daily / weekly

    # Region
    regions: list[str] = []
    climate_zones: list[str] = []

    # Price
    max_price: Optional[int] = None
    free_listings_only: bool = False

    # Size
    min_land_sqm: Optional[float] = None
    min_building_sqm: Optional[float] = None
    max_building_sqm: Optional[float] = None

    # Type / condition
    structure_types: list[str] = []
    max_condition_level: Optional[int] = None  # 1=move_in, 4=ruin

    # Programs
    municipality_program_required: bool = False

    # Services
    max_grocery_min: Optional[int] = None
    max_hospital_min: Optional[int] = None
    transit_required: Optional[str] = None
    broadband_required: bool = False
    mains_water_required: bool = False


@router.post("/", status_code=201)
async def create_profile(data: ProfileCreate, db: AsyncSession = Depends(get_db)):
    """Create a new criteria profile from onboarding form data."""
    profile = CriteriaProfile(
        name=data.name,
        notify_email=data.notify_email,
        alert_frequency=data.alert_frequency,
        regions_json=json.dumps(data.regions),
        climate_zones_json=json.dumps(data.climate_zones),
        max_price=data.max_price,
        free_listings_only=data.free_listings_only,
        min_land_sqm=data.min_land_sqm,
        min_building_sqm=data.min_building_sqm,
        max_building_sqm=data.max_building_sqm,
        structure_types_json=json.dumps(data.structure_types),
        max_condition_level=data.max_condition_level,
        municipality_program_required=data.municipality_program_required,
        max_grocery_min=data.max_grocery_min,
        max_hospital_min=data.max_hospital_min,
        transit_required=data.transit_required,
        broadband_required=data.broadband_required,
        mains_water_required=data.mains_water_required,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return {"id": profile.id, "name": profile.name}


@router.get("/")
async def list_profiles(db: AsyncSession = Depends(get_db)):
    """List all active criteria profiles."""
    result = await db.execute(
        select(CriteriaProfile).where(CriteriaProfile.is_active == True)
    )
    profiles = result.scalars().all()
    return [_serialize(p) for p in profiles]


@router.get("/{profile_id}")
async def get_profile(profile_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CriteriaProfile).where(CriteriaProfile.id == profile_id)
    )
    profile = result.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return _serialize(profile)


@router.delete("/{profile_id}", status_code=204)
async def delete_profile(profile_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CriteriaProfile).where(CriteriaProfile.id == profile_id)
    )
    profile = result.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    profile.is_active = False
    await db.commit()


def _serialize(p: CriteriaProfile) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "notify_email": p.notify_email,
        "alert_frequency": p.alert_frequency,
        "regions": p.regions(),
        "climate_zones": p.climate_zones(),
        "max_price": p.max_price,
        "free_listings_only": p.free_listings_only,
        "min_land_sqm": p.min_land_sqm,
        "structure_types": p.structure_types(),
        "max_condition_level": p.max_condition_level,
        "municipality_program_required": p.municipality_program_required,
        "broadband_required": p.broadband_required,
        "mains_water_required": p.mains_water_required,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }
