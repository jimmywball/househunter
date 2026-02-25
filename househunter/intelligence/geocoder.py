"""Geo-enrichment: geocode Japanese addresses and look up amenity distances.

Uses Nominatim (OpenStreetMap) for geocoding — free, no API key required.
Amenity distances are estimated using Overpass API (OSM data).

Rate limits: Nominatim requires max 1 req/sec and a valid User-Agent.
"""

import logging
import time
from typing import Optional

from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter


logger = logging.getLogger(__name__)


class GeoEnricher:
    """Geocode addresses and estimate amenity distances via OSM."""

    def __init__(self):
        self.geocoder = Nominatim(
            user_agent="HouseHunter/1.0 (akiya research; contact@househunter.app)"
        )
        # Nominatim strict rate limit: 1 req/sec
        self.geocode = RateLimiter(self.geocoder.geocode, min_delay_seconds=1.1)

    def geocode_address(self, address: str, prefecture: str = "") -> Optional[tuple[float, float]]:
        """
        Returns (lat, lng) for a Japanese address string.
        Appends prefecture to improve accuracy if provided.
        """
        query = f"{prefecture} {address}".strip() if prefecture else address

        try:
            location = self.geocode(query, language="ja", country_codes="jp")
            if location:
                logger.debug(f"[geocoder] {query} → ({location.latitude}, {location.longitude})")
                return location.latitude, location.longitude
        except Exception as e:
            logger.warning(f"[geocoder] Failed for '{query}': {e}")

        return None

    def estimate_amenity_distances(
        self, lat: float, lng: float
    ) -> dict[str, Optional[int]]:
        """
        Estimate drive/walk time in minutes to nearest grocery, hospital, station.

        Uses a simple distance-based heuristic (Overpass API for POI lookup
        + straight-line distance converted to drive-time estimate).

        This is intentionally approximate — useful for filtering, not navigation.
        """
        import httpx

        results = {
            "nearest_grocery_min": None,
            "nearest_hospital_min": None,
            "nearest_station_min": None,
        }

        overpass_url = "https://overpass-api.de/api/interpreter"

        # Amenity types to search for (OSM tags)
        queries = {
            "nearest_grocery_min": """
                [out:json][timeout:10];
                (
                  node["shop"~"supermarket|convenience|grocery"](around:20000,{lat},{lng});
                  way["shop"~"supermarket|convenience|grocery"](around:20000,{lat},{lng});
                );
                out center 1;
            """,
            "nearest_hospital_min": """
                [out:json][timeout:10];
                (
                  node["amenity"~"hospital|clinic"](around:60000,{lat},{lng});
                  way["amenity"~"hospital|clinic"](around:60000,{lat},{lng});
                );
                out center 1;
            """,
            "nearest_station_min": """
                [out:json][timeout:10];
                (
                  node["railway"="station"](around:30000,{lat},{lng});
                );
                out 1;
            """,
        }

        for key, query_template in queries.items():
            query = query_template.format(lat=lat, lng=lng)
            try:
                time.sleep(1)  # Be polite to Overpass
                resp = httpx.post(overpass_url, data={"data": query}, timeout=15)
                data = resp.json()

                elements = data.get("elements", [])
                if not elements:
                    continue

                el = elements[0]
                # Get POI coordinates
                if el.get("type") == "node":
                    poi_lat, poi_lng = el["lat"], el["lon"]
                elif "center" in el:
                    poi_lat = el["center"]["lat"]
                    poi_lng = el["center"]["lon"]
                else:
                    continue

                # Haversine distance in km
                dist_km = _haversine(lat, lng, poi_lat, poi_lng)

                # Convert to drive-time minutes (assume avg 40 km/h rural roads)
                drive_min = int((dist_km / 40) * 60)
                results[key] = max(1, drive_min)

            except Exception as e:
                logger.warning(f"[geocoder] Overpass query failed for {key}: {e}")

        return results


def _haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance between two lat/lng points in km."""
    import math
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
