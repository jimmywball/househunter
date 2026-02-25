"""Scraper for Tokushima Prefecture Akiya Bank.

Source: https://www.tokushima-akiyabank.jp/
Tokushima has a high akiya rate (~21%) and an active official portal.
"""

import logging
import re
from typing import Optional
from urllib.parse import urljoin

from househunter.scrapers.base import BaseScraper, NormalizedListing
from househunter.scrapers.nagano import _parse_area, _parse_price


logger = logging.getLogger(__name__)


class TokushimaAkiyaScraper(BaseScraper):
    """
    Tokushima Prefecture Akiya Bank scraper.

    The Tokushima portal lists properties with pagination.
    Many Shikoku akiya banks share a common CMS, so selectors overlap.
    """

    name = "tokushima_akiya_bank"
    base_url = "https://www.tokushima-akiyabank.jp"
    listing_path = "/list"

    def fetch_listing_urls(self) -> list[str]:
        urls = []
        page = 1

        while page <= 50:
            page_url = f"{self.base_url}{self.listing_path}?page={page}"
            resp = self.get(page_url)
            if resp is None:
                break

            soup = self.soup(resp.text)
            found = False

            for selector in [
                "a[href*='/detail']",
                "a[href*='/property']",
                ".property-list a",
                ".listing a",
                ".item-list a",
                "article a",
            ]:
                links = soup.select(selector)
                if links:
                    for link in links:
                        href = link.get("href", "")
                        if href and ("/detail" in href or "/property" in href):
                            full_url = urljoin(self.base_url, href)
                            if full_url not in urls:
                                urls.append(full_url)
                    found = True
                    break

            if not found:
                break

            # Pagination check
            next_link = soup.select_one("a.next, a[rel='next'], .next-page a, .pagination a[href*='page=']:last-child")
            if not next_link:
                break
            page += 1

        logger.info(f"[{self.name}] Discovered {len(urls)} listing URLs")
        return urls

    def parse_listing(self, url: str, html: str) -> Optional[NormalizedListing]:
        soup = self.soup(html)

        # Title
        title = None
        for selector in ["h1", ".property-name", ".bukken-name", ".listing-title"]:
            el = soup.select_one(selector)
            if el:
                title = el.get_text(strip=True)
                if title:
                    break

        # Raw text for AI
        content_el = soup.select_one("main, article, .property-detail, .content, #main")
        raw_text = content_el.get_text("\n", strip=True) if content_el else soup.get_text("\n", strip=True)

        # Images
        image_urls = []
        for img in soup.select(".gallery img, .photos img, .property-photos img, .slider img"):
            src = img.get("src") or img.get("data-src", "")
            if src:
                image_urls.append(urljoin(url, src))

        # Price
        price, is_free = None, False
        for selector in [".price", ".kakaku", ".property-price"]:
            el = soup.select_one(selector)
            if el:
                price, is_free = _parse_price(el.get_text())
                break

        # Also search table rows
        if price is None:
            for row in soup.select("tr"):
                th = row.select_one("th")
                td = row.select_one("td")
                if th and td and "価格" in th.get_text():
                    price, is_free = _parse_price(td.get_text())
                    break

        # Location
        prefecture, city, address = "徳島県", None, None
        for selector in [".address", ".location", ".property-address"]:
            el = soup.select_one(selector)
            if el:
                addr_text = el.get_text(strip=True)
                address = addr_text
                city_match = re.search(r"徳島県(.+?(?:市|町|村))", addr_text)
                if city_match:
                    city = city_match.group(1)
                break

        if address is None:
            for row in soup.select("tr"):
                th = row.select_one("th")
                td = row.select_one("td")
                if th and td and "所在地" in th.get_text():
                    address = td.get_text(strip=True)
                    city_match = re.search(r"徳島県(.+?(?:市|町|村))", address)
                    if city_match:
                        city = city_match.group(1)
                    break

        # Areas
        land_area = building_area = None
        for row in soup.select("tr"):
            th = row.select_one("th")
            td = row.select_one("td")
            if not th or not td:
                continue
            label = th.get_text(strip=True)
            val = td.get_text(strip=True)
            if "土地" in label or "敷地" in label:
                land_area = _parse_area(val)
            elif "建物" in label or "床面積" in label:
                building_area = _parse_area(val)

        # Program hints
        has_program = bool(re.search(r"補助|助成|支援|空き家.*バンク.*登録|移住", raw_text))

        if not raw_text:
            return None

        return NormalizedListing(
            source_url=url,
            source_name=self.name,
            title=title,
            raw_text=raw_text[:10_000],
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
