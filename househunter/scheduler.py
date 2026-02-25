"""APScheduler jobs: scraping, enrichment, and matching run on a schedule.

Jobs:
  - scrape_all        : every SCRAPE_INTERVAL_HOURS hours
  - enrich_pending    : every 30 minutes (picks up newly scraped listings)
  - match_and_alert   : every 30 minutes (immediately after enrichment)
"""

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from househunter.config import settings
from househunter.database import AsyncSessionLocal
from househunter.intelligence.enricher import enrich_pending_properties
from househunter.matching import record_alerts, run_matching
from househunter.alerts import send_alert_email
from househunter.scrapers.pipeline import ingest_listings, mark_inactive

# Import all scrapers
from househunter.scrapers.nagano import NaganoAkiyaScraper
from househunter.scrapers.tokushima import TokushimaAkiyaScraper
from househunter.scrapers.akita import AkitaAkiyaScraper


logger = logging.getLogger(__name__)

# Registry of all active scrapers
SCRAPERS = [
    NaganoAkiyaScraper,
    TokushimaAkiyaScraper,
    AkitaAkiyaScraper,
]


async def job_scrape_all():
    """Run all scrapers and ingest results into the database."""
    logger.info("[scheduler] Starting scrape_all job")
    async with AsyncSessionLocal() as db:
        for ScraperClass in SCRAPERS:
            scraper = ScraperClass()
            try:
                # Scraping is sync (httpx sync client) — run in thread to avoid blocking
                listings = await asyncio.to_thread(scraper.scrape)
                new, updated = await ingest_listings(listings, db)

                # Mark listings no longer on the site as inactive
                active_urls = [l.source_url for l in listings]
                await mark_inactive(scraper.name, active_urls, db)

                logger.info(
                    f"[scheduler] {scraper.name}: {new} new, {updated} updated"
                )
            except Exception as e:
                logger.error(f"[scheduler] Scraper {scraper.name} failed: {e}")
            finally:
                scraper.close()


async def job_enrich_pending():
    """Process pending properties through AI and geocoding."""
    logger.info("[scheduler] Starting enrich_pending job")
    async with AsyncSessionLocal() as db:
        await enrich_pending_properties(db, batch_size=20)


async def job_match_and_alert():
    """Match enriched properties to criteria profiles and send alerts."""
    logger.info("[scheduler] Starting match_and_alert job")
    async with AsyncSessionLocal() as db:
        matches = await run_matching(db)
        if not matches:
            logger.debug("[scheduler] No new matches")
            return

        # Group matches by profile for batched alerts
        by_profile: dict[int, list] = {}
        for prop, profile in matches:
            by_profile.setdefault(profile.id, (profile, []))[1].append(prop)

        for profile_id, (profile, props) in by_profile.items():
            if profile.alert_frequency == "immediate":
                await send_alert_email(profile.notify_email, props, profile)

        await record_alerts(matches, db)
        logger.info(f"[scheduler] Matched {len(matches)} property-profile pairs")


def create_scheduler() -> AsyncIOScheduler:
    """Build and configure the APScheduler instance."""
    scheduler = AsyncIOScheduler()

    # Scrape on the configured interval
    scheduler.add_job(
        job_scrape_all,
        trigger=IntervalTrigger(hours=settings.scrape_interval_hours),
        id="scrape_all",
        name="Scrape all akiya banks",
        replace_existing=True,
        max_instances=1,
    )

    # Enrich every 30 minutes
    scheduler.add_job(
        job_enrich_pending,
        trigger=IntervalTrigger(minutes=30),
        id="enrich_pending",
        name="Enrich pending properties",
        replace_existing=True,
        max_instances=1,
    )

    # Match every 30 minutes (5 min after enrich to allow completion)
    scheduler.add_job(
        job_match_and_alert,
        trigger=IntervalTrigger(minutes=30),
        id="match_and_alert",
        name="Match and send alerts",
        replace_existing=True,
        max_instances=1,
    )

    return scheduler
