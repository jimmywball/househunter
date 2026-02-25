"""Abstract base class for all HouseHunter scrapers/importers.

Every scraper must implement fetch() and parse(), and must return
a list of NormalizedListing dicts. The pipeline in scheduler.py
handles deduplication, storage, and AI enrichment.
"""

import hashlib
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from househunter.config import settings


logger = logging.getLogger(__name__)


@dataclass
class NormalizedListing:
    """Standardized property listing output from any scraper."""

    source_url: str
    source_name: str

    # Content
    title: Optional[str] = None
    raw_text: Optional[str] = None
    image_urls: list[str] = field(default_factory=list)

    # Location
    prefecture: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None

    # Price (JPY; 0 = free listing)
    price: Optional[int] = None
    is_free: bool = False

    # Dimensions
    land_area_sqm: Optional[float] = None
    building_area_sqm: Optional[float] = None

    # Type / condition (raw strings; AI will normalize)
    structure_type_raw: Optional[str] = None
    condition_raw: Optional[str] = None

    # Municipality programs (raw; AI will confirm)
    has_program_hint: bool = False

    def content_hash(self) -> str:
        """SHA-256 of the raw listing text — used for deduplication."""
        text = (self.raw_text or "") + (self.title or "")
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        import json
        return {
            "source_url": self.source_url,
            "source_name": self.source_name,
            "title": self.title,
            "raw_text": self.raw_text,
            "images_json": json.dumps(self.image_urls),
            "prefecture": self.prefecture,
            "city": self.city,
            "address": self.address,
            "price": self.price,
            "is_free": self.is_free,
            "land_area_sqm": self.land_area_sqm,
            "building_area_sqm": self.building_area_sqm,
            "content_hash": self.content_hash(),
        }


class BaseScraper(ABC):
    """Base class for all scrapers. Handles HTTP, robots.txt, and rate limiting."""

    name: str = "base"  # Override in subclass
    base_url: str = ""  # Override in subclass

    def __init__(self):
        self._robots_allowed: Optional[bool] = None
        self.client = httpx.Client(
            timeout=30,
            follow_redirects=True,
            headers={
                "User-Agent": (
                    "HouseHunterBot/1.0 (akiya research tool; "
                    "contact: contact@househunter.app)"
                )
            },
        )

    def _check_robots(self, url: str) -> bool:
        """Return True if robots.txt permits crawling this URL."""
        if not settings.respect_robots_txt:
            return True

        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        rp = RobotFileParser()
        rp.set_url(robots_url)
        try:
            rp.read()
            return rp.can_fetch("HouseHunterBot", url)
        except Exception:
            # If robots.txt is unreachable, assume allowed (public site)
            return True

    def get(self, url: str) -> Optional[httpx.Response]:
        """Fetch a URL with rate limiting and robots.txt compliance."""
        if not self._check_robots(url):
            logger.warning(f"[{self.name}] robots.txt disallows: {url}")
            return None

        time.sleep(settings.request_delay_seconds)

        try:
            response = self.client.get(url)
            response.raise_for_status()
            logger.debug(f"[{self.name}] GET {url} → {response.status_code}")
            return response
        except httpx.HTTPStatusError as e:
            logger.error(f"[{self.name}] HTTP {e.response.status_code} for {url}")
            return None
        except Exception as e:
            logger.error(f"[{self.name}] Request failed for {url}: {e}")
            return None

    def soup(self, html: str, parser: str = "lxml") -> BeautifulSoup:
        return BeautifulSoup(html, parser)

    @abstractmethod
    def fetch_listing_urls(self) -> list[str]:
        """Return a list of individual listing page URLs to scrape."""
        ...

    @abstractmethod
    def parse_listing(self, url: str, html: str) -> Optional[NormalizedListing]:
        """Parse a single listing page HTML into a NormalizedListing."""
        ...

    def scrape(self) -> list[NormalizedListing]:
        """Full scrape cycle: discover URLs → fetch each → parse → return."""
        logger.info(f"[{self.name}] Starting scrape")
        results = []

        try:
            urls = self.fetch_listing_urls()
            logger.info(f"[{self.name}] Found {len(urls)} listing URLs")
        except Exception as e:
            logger.error(f"[{self.name}] Failed to fetch listing URLs: {e}")
            return results

        for url in urls:
            resp = self.get(url)
            if resp is None:
                continue
            try:
                listing = self.parse_listing(url, resp.text)
                if listing:
                    results.append(listing)
            except Exception as e:
                logger.error(f"[{self.name}] Failed to parse {url}: {e}")

        logger.info(f"[{self.name}] Scraped {len(results)} listings")
        return results

    def close(self):
        self.client.close()
