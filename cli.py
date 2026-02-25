"""CLI for manual operations: scraping, enrichment, matching.

Usage:
  python cli.py scrape              # Run all scrapers now
  python cli.py scrape nagano       # Run a specific scraper
  python cli.py enrich              # Enrich pending properties
  python cli.py match               # Run matching and send alerts
  python cli.py stats               # Show DB stats
"""

import asyncio
import sys


async def cmd_scrape(scraper_name: str = None):
    from househunter.database import AsyncSessionLocal, init_db
    from househunter.scrapers.pipeline import ingest_listings, mark_inactive
    from househunter.scrapers.nagano import NaganoAkiyaScraper
    from househunter.scrapers.tokushima import TokushimaAkiyaScraper
    from househunter.scrapers.akita import AkitaAkiyaScraper

    await init_db()

    scrapers_map = {
        "nagano": NaganoAkiyaScraper,
        "tokushima": TokushimaAkiyaScraper,
        "akita": AkitaAkiyaScraper,
    }

    if scraper_name:
        if scraper_name not in scrapers_map:
            print(f"Unknown scraper '{scraper_name}'. Options: {list(scrapers_map.keys())}")
            return
        to_run = [(scraper_name, scrapers_map[scraper_name])]
    else:
        to_run = list(scrapers_map.items())

    async with AsyncSessionLocal() as db:
        for name, cls in to_run:
            print(f"Scraping {name}...")
            scraper = cls()
            listings = await asyncio.to_thread(scraper.scrape)
            new, updated = await ingest_listings(listings, db)
            active_urls = [l.source_url for l in listings]
            await mark_inactive(scraper.name, active_urls, db)
            scraper.close()
            print(f"  {name}: {new} new, {updated} updated")


async def cmd_enrich():
    from househunter.database import AsyncSessionLocal, init_db
    from househunter.intelligence.enricher import enrich_pending_properties

    await init_db()
    async with AsyncSessionLocal() as db:
        print("Enriching pending properties...")
        await enrich_pending_properties(db, batch_size=50)
    print("Done.")


async def cmd_match():
    from househunter.database import AsyncSessionLocal, init_db
    from househunter.matching import run_matching, record_alerts
    from househunter.alerts import send_alert_email

    await init_db()
    async with AsyncSessionLocal() as db:
        print("Running matching engine...")
        matches = await run_matching(db)
        print(f"Found {len(matches)} match(es)")

        by_profile = {}
        for prop, profile in matches:
            by_profile.setdefault(profile.id, (profile, []))[1].append(prop)

        for profile_id, (profile, props) in by_profile.items():
            print(f"  → Sending {len(props)} alert(s) to {profile.notify_email}")
            await send_alert_email(profile.notify_email, props, profile)

        await record_alerts(matches, db)
    print("Done.")


async def cmd_stats():
    from househunter.database import AsyncSessionLocal, init_db
    from househunter.models import Property, CriteriaProfile, Alert
    from sqlalchemy import select, func

    await init_db()
    async with AsyncSessionLocal() as db:
        props = (await db.execute(select(func.count()).select_from(Property))).scalar()
        active = (await db.execute(select(func.count()).where(Property.is_active == True))).scalar()
        pending = (await db.execute(select(func.count()).where(Property.ai_processed == False))).scalar()
        profiles = (await db.execute(select(func.count()).select_from(CriteriaProfile))).scalar()
        alerts = (await db.execute(select(func.count()).select_from(Alert))).scalar()

        print(f"Properties:    {props} total, {active} active, {pending} pending AI")
        print(f"Profiles:      {profiles}")
        print(f"Alerts sent:   {alerts}")


if __name__ == "__main__":
    commands = {
        "scrape": lambda: cmd_scrape(sys.argv[2] if len(sys.argv) > 2 else None),
        "enrich": cmd_enrich,
        "match": cmd_match,
        "stats": cmd_stats,
    }

    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd in commands:
        asyncio.run(commands[cmd]())
    else:
        print(__doc__)
