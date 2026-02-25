"""HTMX + Jinja2 UI routes: onboarding wizard and dashboard."""

import json
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
import os

from househunter.database import get_db
from househunter.models import CriteriaProfile, Property


router = APIRouter(tags=["ui"])

_template_path = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=_template_path)


# ── Onboarding Wizard ────────────────────────────────────────────────────────

@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("onboarding/start.html", {"request": request})


@router.get("/onboarding/step/{step}", response_class=HTMLResponse)
async def onboarding_step(request: Request, step: int):
    template = f"onboarding/step{step}.html"
    return templates.TemplateResponse(template, {"request": request, "step": step})


@router.post("/onboarding/complete", response_class=HTMLResponse)
async def onboarding_complete(
    request: Request,
    db: AsyncSession = Depends(get_db),
    # Step 1 — Region
    regions: str = Form("[]"),
    climate_zones: str = Form("[]"),
    # Step 2 — Location & Services
    max_grocery_min: Optional[str] = Form(None),
    max_hospital_min: Optional[str] = Form(None),
    transit_required: Optional[str] = Form(None),
    broadband_required: str = Form("false"),
    # Step 3 — Utilities
    mains_water_required: str = Form("false"),
    # Step 4 — Property
    max_price: Optional[str] = Form(None),
    free_listings_only: str = Form("false"),
    min_land_sqm: Optional[str] = Form(None),
    structure_types: str = Form("[]"),
    max_condition_level: Optional[str] = Form(None),
    municipality_program_required: str = Form("false"),
    # Step 5 — Alerts
    notify_email: str = Form(...),
    alert_frequency: str = Form("immediate"),
    search_name: str = Form("My Akiya Search"),
):
    """Process the completed onboarding form and save the criteria profile."""

    def _parse_int(val: Optional[str]) -> Optional[int]:
        if val and val.strip():
            try:
                return int(val)
            except ValueError:
                return None
        return None

    def _parse_float(val: Optional[str]) -> Optional[float]:
        if val and val.strip():
            try:
                return float(val)
            except ValueError:
                return None
        return None

    def _parse_bool(val: str) -> bool:
        return val.lower() in ("true", "1", "on", "yes")

    def _parse_json_list(val: str) -> list:
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    profile = CriteriaProfile(
        name=search_name,
        notify_email=notify_email,
        alert_frequency=alert_frequency,
        regions_json=regions if regions else "[]",
        climate_zones_json=climate_zones if climate_zones else "[]",
        max_price=_parse_int(max_price),
        free_listings_only=_parse_bool(free_listings_only),
        min_land_sqm=_parse_float(min_land_sqm),
        structure_types_json=structure_types if structure_types else "[]",
        max_condition_level=_parse_int(max_condition_level),
        municipality_program_required=_parse_bool(municipality_program_required),
        max_grocery_min=_parse_int(max_grocery_min),
        max_hospital_min=_parse_int(max_hospital_min),
        transit_required=transit_required,
        broadband_required=_parse_bool(broadband_required),
        mains_water_required=_parse_bool(mains_water_required),
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)

    return templates.TemplateResponse(
        "onboarding/success.html",
        {"request": request, "profile": profile},
    )


# ── Dashboard ────────────────────────────────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    """Main dashboard: property count stats."""
    result = await db.execute(
        select(func.count()).where(Property.is_active == True)
    )
    total = result.scalar_one()

    new_result = await db.execute(
        select(func.count()).where(
            Property.is_active == True,
            Property.ai_processed == False,
        )
    )
    pending_ai = new_result.scalar_one()

    return templates.TemplateResponse(
        "dashboard/index.html",
        {"request": request, "total_properties": total, "pending_ai": pending_ai},
    )


@router.get("/dashboard/properties", response_class=HTMLResponse)
async def property_list(
    request: Request,
    prefecture: Optional[str] = None,
    max_price: Optional[int] = None,
    condition: Optional[str] = None,
    page: int = 1,
    db: AsyncSession = Depends(get_db),
):
    """Property list partial (HTMX target)."""
    from sqlalchemy import and_
    filters = [Property.is_active == True]
    if prefecture:
        filters.append(Property.prefecture.ilike(f"%{prefecture}%"))
    if max_price:
        filters.append(Property.price <= max_price)
    if condition:
        filters.append(Property.condition_label == condition)

    per_page = 20
    offset = (page - 1) * per_page
    result = await db.execute(
        select(Property)
        .where(and_(*filters))
        .order_by(Property.first_seen_at.desc())
        .offset(offset)
        .limit(per_page)
    )
    properties = result.scalars().all()

    return templates.TemplateResponse(
        "dashboard/property_list.html",
        {
            "request": request,
            "properties": properties,
            "page": page,
            "prefecture": prefecture,
            "max_price": max_price,
            "condition": condition,
        },
    )


@router.get("/dashboard/properties/{property_id}", response_class=HTMLResponse)
async def property_detail(
    request: Request,
    property_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Property detail page."""
    result = await db.execute(select(Property).where(Property.id == property_id))
    prop = result.scalar_one_or_none()
    if prop is None:
        return HTMLResponse("<p>Property not found.</p>", status_code=404)
    return templates.TemplateResponse(
        "dashboard/property_detail.html",
        {"request": request, "prop": prop},
    )


@router.get("/dashboard/searches", response_class=HTMLResponse)
async def saved_searches(request: Request, db: AsyncSession = Depends(get_db)):
    """Manage saved criteria profiles."""
    result = await db.execute(
        select(CriteriaProfile).where(CriteriaProfile.is_active == True)
    )
    profiles = result.scalars().all()
    return templates.TemplateResponse(
        "dashboard/searches.html",
        {"request": request, "profiles": profiles},
    )
