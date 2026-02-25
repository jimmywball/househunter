"""SQLAlchemy ORM models for HouseHunter."""

from datetime import datetime
from typing import Optional
import json

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from househunter.database import Base


class Property(Base):
    """A single akiya (vacant property) listing."""

    __tablename__ = "properties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # Source tracking
    source_id: Mapped[Optional[str]] = mapped_column(String(255))
    source_url: Mapped[str] = mapped_column(String(1024), unique=True, index=True)
    source_name: Mapped[Optional[str]] = mapped_column(String(255))  # e.g. "nagano_akiya_bank"
    content_hash: Mapped[Optional[str]] = mapped_column(String(64))  # SHA-256 of raw_text

    # Listing content
    title: Mapped[Optional[str]] = mapped_column(String(512))
    raw_text: Mapped[Optional[str]] = mapped_column(Text)
    images_json: Mapped[Optional[str]] = mapped_column(Text)  # JSON list of image URLs

    # Location
    prefecture: Mapped[Optional[str]] = mapped_column(String(50), index=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), index=True)
    address: Mapped[Optional[str]] = mapped_column(String(512))
    lat: Mapped[Optional[float]] = mapped_column(Float)
    lng: Mapped[Optional[float]] = mapped_column(Float)
    climate_zone: Mapped[Optional[str]] = mapped_column(String(50))  # e.g. "heavy_snow", "pacific"

    # Pricing
    price: Mapped[Optional[int]] = mapped_column(Integer, index=True)  # JPY; 0 = free
    is_free: Mapped[bool] = mapped_column(Boolean, default=False)

    # Property details
    land_area_sqm: Mapped[Optional[float]] = mapped_column(Float)
    building_area_sqm: Mapped[Optional[float]] = mapped_column(Float)
    structure_type: Mapped[Optional[str]] = mapped_column(String(50))  # kominka / modern / land_only
    year_built: Mapped[Optional[int]] = mapped_column(Integer)

    # Condition (Claude-classified)
    condition_label: Mapped[Optional[str]] = mapped_column(String(50))  # move_in / light_fixer / major_reno / ruin
    condition_score: Mapped[Optional[int]] = mapped_column(Integer)  # 1=move_in, 4=ruin

    # Municipality programs (Claude-detected)
    municipality_program: Mapped[bool] = mapped_column(Boolean, default=False)
    municipality_program_details: Mapped[Optional[str]] = mapped_column(Text)

    # Infrastructure
    has_mains_water: Mapped[Optional[bool]] = mapped_column(Boolean)
    has_city_sewage: Mapped[Optional[bool]] = mapped_column(Boolean)
    has_gas: Mapped[Optional[bool]] = mapped_column(Boolean)
    has_lp_gas: Mapped[Optional[bool]] = mapped_column(Boolean)
    has_ac: Mapped[Optional[bool]] = mapped_column(Boolean)
    broadband_available: Mapped[Optional[bool]] = mapped_column(Boolean)

    # Amenity distances (minutes, estimated via geocoding + OSM)
    nearest_grocery_min: Mapped[Optional[int]] = mapped_column(Integer)
    nearest_hospital_min: Mapped[Optional[int]] = mapped_column(Integer)
    nearest_station_min: Mapped[Optional[int]] = mapped_column(Integer)

    # Lifecycle
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    ai_processed: Mapped[bool] = mapped_column(Boolean, default=False)

    alerts: Mapped[list["Alert"]] = relationship("Alert", back_populates="property")

    def images(self) -> list[str]:
        if not self.images_json:
            return []
        return json.loads(self.images_json)


class CriteriaProfile(Base):
    """A saved user search / alert profile created during onboarding."""

    __tablename__ = "criteria_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    notify_email: Mapped[str] = mapped_column(String(255))
    alert_frequency: Mapped[str] = mapped_column(String(20), default="immediate")  # immediate / daily / weekly

    # Region & climate
    regions_json: Mapped[Optional[str]] = mapped_column(Text)  # JSON list of prefecture/region names
    climate_zones_json: Mapped[Optional[str]] = mapped_column(Text)  # JSON list

    # Price
    max_price: Mapped[Optional[int]] = mapped_column(Integer)  # JPY; None = no limit
    free_listings_only: Mapped[bool] = mapped_column(Boolean, default=False)

    # Size
    min_land_sqm: Mapped[Optional[float]] = mapped_column(Float)
    min_building_sqm: Mapped[Optional[float]] = mapped_column(Float)
    max_building_sqm: Mapped[Optional[float]] = mapped_column(Float)

    # Property type & condition
    structure_types_json: Mapped[Optional[str]] = mapped_column(Text)  # JSON list
    max_condition_level: Mapped[Optional[int]] = mapped_column(Integer)  # 1-4 (1=move_in, 4=ruin)

    # Programs
    municipality_program_required: Mapped[bool] = mapped_column(Boolean, default=False)

    # Services / access
    max_grocery_min: Mapped[Optional[int]] = mapped_column(Integer)
    max_hospital_min: Mapped[Optional[int]] = mapped_column(Integer)
    transit_required: Mapped[Optional[str]] = mapped_column(String(50))  # walking / 30min_drive / rural_ok
    broadband_required: Mapped[bool] = mapped_column(Boolean, default=False)
    mains_water_required: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    alerts: Mapped[list["Alert"]] = relationship("Alert", back_populates="criteria_profile")

    def regions(self) -> list[str]:
        if not self.regions_json:
            return []
        return json.loads(self.regions_json)

    def climate_zones(self) -> list[str]:
        if not self.climate_zones_json:
            return []
        return json.loads(self.climate_zones_json)

    def structure_types(self) -> list[str]:
        if not self.structure_types_json:
            return []
        return json.loads(self.structure_types_json)


class Alert(Base):
    """Record of an alert sent for a property matching a criteria profile."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    property_id: Mapped[int] = mapped_column(Integer, ForeignKey("properties.id"), index=True)
    criteria_profile_id: Mapped[int] = mapped_column(Integer, ForeignKey("criteria_profiles.id"), index=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    property: Mapped["Property"] = relationship("Property", back_populates="alerts")
    criteria_profile: Mapped["CriteriaProfile"] = relationship("CriteriaProfile", back_populates="alerts")
