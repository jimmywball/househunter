"""Scraper for Nagano Prefecture Akiya Bank (official portal).

Source: https://www.nagano-akiya.jp/
This is one of Japan's most active akiya bank portals with hundreds of listings.
"""

import logging
import re
from typing import Optional
from urllib.parse import urljoin

from househunter.scrapers.base import BaseScraper, NormalizedListing


logger = logging.getLogger(__name__)


def _parse_area(text: str) -> Optional[float]:
    """Extract numeric area in sqm from Japanese text like '約120㎡' or '120.5m2'."""
    match = re.search(r"([\d,]+\.?\d*)\s*(?:㎡|m²|m2|平方メートル)", text)
    if match:
        return float(match.group(1).replace(",", ""))
    return None


def _parse_price(text: str) -> tuple[Optional[int], bool]:
    """
    Extract price in JPY from Japanese text.
    Returns (price_jpy, is_free).
    Handles: '無料', '0円', '500万円', '1,200万円', '250,000円'
    """
    text = text.strip()
    if re.search(r"無料|0円|¥0|¥０|贈与", text):
        return 0, True

    # 万円 (10,000 yen units)
    man = re.search(r"([\d,]+)\s*万円", text)
    if man:
        return int(man.group(1).replace(",", "")) * 10_000, False

    # Plain yen
    yen = re.search(r"([\d,]+)\s*円", text)
    if yen:
        return int(yen.group(1).replace(",", "")), False

    return None, False


class NaganoAkiyaScraper(BaseScraper):
    """
    Nagano Prefecture Akiya Bank scraper.

    The Nagano akiya bank uses a paginated listing format.
    We iterate pages until no more listings are found.
    """

    name = "nagano_akiya_bank"
    base_url = "https://www.nagano-akiya.jp"
    listing_path = "/list/"

    def fetch_listing_urls(self) -> list[str]:
        urls = []
        page = 1

        while True:
            page_url = f"{self.base_url}{self.listing_path}?p={page}"
            resp = self.get(page_url)
            if resp is None:
                break

            soup = self.soup(resp.text)

            # Listings are typically in article or li tags with a link to detail
            # Try common patterns for Japanese government portal CMS
            found = False
            for selector in [
                "article.property-item a",
                ".list-item a",
                ".bukken-list a",
                "a[href*='/detail/']",
                "a[href*='/list/detail']",
                ".item a",
            ]:
                links = soup.select(selector)
                if links:
                    for link in links:
                        href = link.get("href", "")
                        if href:
                            full_url = urljoin(self.base_url, href)
                            if full_url not in urls:
                                urls.append(full_url)
                    found = True
                    break

            if not found:
                logger.info(f"[{self.name}] No listings found on page {page}, stopping")
                break

            # Check for next page
            next_link = soup.select_one("a.next, a[rel='next'], .pagination .next a")
            if not next_link:
                break
            page += 1
            if page > 50:  # Safety cap
                break

        return urls

    def parse_listing(self, url: str, html: str) -> Optional[NormalizedListing]:
        soup = self.soup(html)

        # Extract title
        title = None
        for selector in ["h1.property-title", "h1.title", ".bukken-title h1", "h1"]:
            el = soup.select_one(selector)
            if el:
                title = el.get_text(strip=True)
                break

        # Extract full text for AI processing
        main = soup.select_one("main, .property-detail, .bukken-detail, article, #content")
        raw_text = main.get_text("\n", strip=True) if main else soup.get_text("\n", strip=True)

        # Extract images
        image_urls = []
        for img in soup.select("img.property-image, .gallery img, .photo img, .image img"):
            src = img.get("src") or img.get("data-src", "")
            if src:
                image_urls.append(urljoin(url, src))

        # Price
        price, is_free = None, False
        for selector in [".price", ".bukken-price", "dt:contains('価格') + dd", ".kakaku"]:
            el = soup.select_one(selector)
            if el:
                price, is_free = _parse_price(el.get_text())
                break

        # Location
        prefecture, city, address = "長野県", None, None
        for selector in [".address", ".bukken-address", "dt:contains('所在地') + dd", ".location"]:
            el = soup.select_one(selector)
            if el:
                addr_text = el.get_text(strip=True)
                address = addr_text
                # Try to extract city from address
                city_match = re.search(r"長野県(.+?(?:市|町|村))", addr_text)
                if city_match:
                    city = city_match.group(1)
                break

        # Areas
        land_area = building_area = None
        for el in soup.select("dt, th"):
            text = el.get_text(strip=True)
            sibling = el.find_next_sibling(["dd", "td"])
            if not sibling:
                continue
            sibling_text = sibling.get_text(strip=True)
            if "土地面積" in text or "敷地面積" in text:
                land_area = _parse_area(sibling_text)
            elif "建物面積" in text or "床面積" in text:
                building_area = _parse_area(sibling_text)

        # Municipality program hints
        has_program = bool(re.search(r"補助|助成|支援|リフォーム.*補助|移住.*支援", raw_text))

        if not title and not raw_text:
            return None

        return NormalizedListing(
            source_url=url,
            source_name=self.name,
            title=title,
            raw_text=raw_text[:10_000],  # Cap to avoid DB bloat
            image_urls=image_urls[:20],
            prefecture=prefecture,
            city=city,
            address=address,
            price=price,
            is_free=is_free,
            land_area_sqm=land_area,
            building_area_sqm=building_area,
            has_program_hint=has_program,
        )
