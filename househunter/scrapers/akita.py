"""Scraper for Akita Prefecture Akiya Bank.

Source: https://www.akita-akiyabank.jp/ (and municipal sub-portals)
Akita has one of the highest akiya rates in Japan (~21.7%).
The prefecture portal aggregates listings from individual municipalities.
"""

import logging
import re
from typing import Optional
from urllib.parse import urljoin

from househunter.scrapers.base import BaseScraper, NormalizedListing
from househunter.scrapers.nagano import _parse_area, _parse_price


logger = logging.getLogger(__name__)


class AkitaAkiyaScraper(BaseScraper):
    """
    Akita Prefecture Akiya Bank scraper.

    Akita's portal is operated by the prefecture government and aggregates
    listings from across all 25 municipalities. High akiya density makes
    this a valuable source.
    """

    name = "akita_akiya_bank"
    base_url = "https://akita-akiya.jp"
    listing_path = "/property/list"

    def fetch_listing_urls(self) -> list[str]:
        urls = []
        page = 1

        while page <= 50:
            page_url = f"{self.base_url}{self.listing_path}/?p={page}"
            resp = self.get(page_url)
            if resp is None:
                break

            soup = self.soup(resp.text)
            found_any = False

            # Common patterns in Japanese government CMS portals
            for selector in [
                "a[href*='/property/detail']",
                "a[href*='/detail/']",
                ".property-list-item a",
                ".listing-item a",
                "article.property a",
                ".search-result a",
            ]:
                links = soup.select(selector)
                if links:
                    for link in links:
                        href = link.get("href", "")
                        if href:
                            full_url = urljoin(self.base_url, href)
                            if full_url not in urls:
                                urls.append(full_url)
                    found_any = True
                    break

            if not found_any:
                logger.debug(f"[{self.name}] No listings on page {page}")
                break

            # Next page detection
            next_btn = soup.select_one(
                "a.next, a[rel='next'], .wp-pagenavi a.nextpostslink, "
                ".pagination li.next a, a:contains('次へ'), a:contains('次のページ')"
            )
            if not next_btn:
                break
            page += 1

        logger.info(f"[{self.name}] Discovered {len(urls)} listing URLs")
        return urls

    def parse_listing(self, url: str, html: str) -> Optional[NormalizedListing]:
        soup = self.soup(html)

        # Title — try several common patterns
        title = None
        for selector in ["h1.property-title", "h1.entry-title", "h1", ".property-name", ".listing-title"]:
            el = soup.select_one(selector)
            if el:
                title = el.get_text(strip=True)
                if title:
                    break

        # Main content text for AI parsing
        content_el = soup.select_one(
            "main, .property-detail, .entry-content, article, .content-area, #main-content"
        )
        raw_text = content_el.get_text("\n", strip=True) if content_el else soup.get_text("\n", strip=True)

        # Images
        image_urls = []
        for img in soup.select(
            ".property-images img, .gallery img, .photo-area img, "
            ".slider-image img, .property-photo img"
        ):
            src = img.get("src") or img.get("data-src") or img.get("data-lazy-src", "")
            if src and not src.endswith(".gif"):  # Skip decorative GIFs
                image_urls.append(urljoin(url, src))

        # Price — check common CSS classes and table structure
        price, is_free = None, False
        for selector in [".price", ".bukken-price", ".property-price", ".kakaku"]:
            el = soup.select_one(selector)
            if el:
                price, is_free = _parse_price(el.get_text())
                if price is not None:
                    break

        if price is None:
            for row in soup.select("tr, dl"):
                label_el = row.select_one("th, dt")
                val_el = row.select_one("td, dd")
                if label_el and val_el:
                    label = label_el.get_text(strip=True)
                    if "価格" in label or "売買価格" in label:
                        price, is_free = _parse_price(val_el.get_text())
                        break

        # Location
        prefecture, city, address = "秋田県", None, None
        addr_text = None

        for selector in [".address", ".location", ".property-address", ".bukken-location"]:
            el = soup.select_one(selector)
            if el:
                addr_text = el.get_text(strip=True)
                break

        if addr_text is None:
            for row in soup.select("tr, dl"):
                label_el = row.select_one("th, dt")
                val_el = row.select_one("td, dd")
                if label_el and val_el and "所在地" in label_el.get_text():
                    addr_text = val_el.get_text(strip=True)
                    break

        if addr_text:
            address = addr_text
            city_match = re.search(r"秋田県(.+?(?:市|町|村))", addr_text)
            if city_match:
                city = city_match.group(1)

        # Land and building areas
        land_area = building_area = None
        for row in soup.select("tr, dl"):
            label_el = row.select_one("th, dt")
            val_el = row.select_one("td, dd")
            if not label_el or not val_el:
                continue
            label = label_el.get_text(strip=True)
            val = val_el.get_text(strip=True)
            if re.search(r"土地面積|敷地面積", label):
                land_area = _parse_area(val)
            elif re.search(r"建物面積|延べ床|床面積", label):
                building_area = _parse_area(val)

        # Municipal program detection
        has_program = bool(re.search(
            r"補助金|助成金|支援金|リフォーム補助|移住支援|空き家補助|定住支援",
            raw_text
        ))

        # Structure type hints
        structure_raw = None
        for row in soup.select("tr, dl"):
            label_el = row.select_one("th, dt")
            val_el = row.select_one("td, dd")
            if label_el and val_el and re.search(r"構造|種別|建物種別", label_el.get_text()):
                structure_raw = val_el.get_text(strip=True)
                break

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
            structure_type_raw=structure_raw,
            has_program_hint=has_program,
        )
