# HouseHunter (Akiya Scout) — Project Plan

## Context
Jimmy wants a system to find akiya (vacant/abandoned Japanese properties) *before* aggregator services like Akiya & Inaka pick them up. The key advantage is going directly to source: municipal akiya banks and official open data, processing on a schedule and alerting immediately on user-defined criteria.

---

## Legal Data Strategy
Avoid scraping commercial real estate portals (Suumo, AtHome, Homes) — their ToS prohibit automated access.

**Preferred sources (legal & reliable):**
1. **Municipal akiya banks** — Government-run, public interest sites. Polite scraping (delays, robots.txt-compliant) is generally acceptable. ~1,000+ municipalities, many with simple HTML pages.
2. **MLIT Open Data** — Japan's Ministry of Land, Infrastructure, Transport and Tourism publishes housing datasets as open data.
3. **e-Stat** — Japan's official government statistics portal; housing vacancy data by prefecture.
4. **Municipal CSV/Excel exports** — Many municipalities publish akiya lists as downloadable files.
5. **RSS feeds** — Some akiya banks publish RSS; subscribe directly.
6. **Future: API partnerships** — If product goes commercial, pursue formal data agreements with portals.

---

## Architecture

### Stack
- **Python** (backend, scrapers, agent)
- **FastAPI** — API + serves onboarding UI and dashboard
- **SQLite** → PostgreSQL when scale warrants
- **APScheduler** — scheduled scraping jobs
- **HTMX + Jinja2** — UI (simple and returnable-to)
- **Claude API (claude-sonnet-4-6)** — parse Japanese listing text, classify condition, evaluate free-text criteria

### Layers
```
Official Open Data + Municipal Akiya Banks
         ↓
   Scrapers / Importers (normalized output)
         ↓
  Deduplication + Storage (SQLite)
         ↓
    Criteria Matching Engine
         ↓
  Onboarding UI  ←→  Dashboard + Alerts (email)
```

---

## Onboarding UI
A guided setup flow to help users define what they're looking for — replaces a raw form with a conversational/wizard experience.

### Onboarding Sections

#### 1. Region Preferences
- Select by **prefecture name** or **region** (Tohoku, Kyushu, Shikoku, Kansai, etc.)
- Filter by **climate type**:
  - Heavy snow / mild snow / snow-free winters
  - Hot humid summers / mild summers / cool summers
  - Pacific coast / Sea of Japan / mountain interior
- Filter by **average akiya price band** (¥0–free, under ¥1M, ¥1–5M, ¥5M+)

#### 2. Location & Services
- **Proximity to grocery store**: within 5 min drive / 15 min / 30 min / don't care
- **Nearest hospital**: within 30 min / 1 hour / don't care
- **Train/transit access**: walking distance / within 30 min by car / rural OK
- **Broadband internet**: fiber available / any connection / don't care
- **Development level**: remote rural / small town / small city

#### 3. Utilities & Infrastructure
- **Mains water** vs well water preference
- **City sewage** vs septic
- **Natural gas** vs LP gas vs all-electric
- **Air conditioning** ready (existing unit / wiring present / none)

#### 4. Property Criteria
- **Price**: max budget (including ¥0 listings toggle)
- **Land area**: minimum sqm
- **Building size**: approximate range
- **Structure type**: traditional kominka / modern / either / land-only
- **Condition**: move-in ready / light fixer / major renovation / ruin OK
- **Municipality programs**: only show properties with renovation subsidies or residency incentives

#### 5. Alerts
- Email address for notifications
- Alert frequency: immediately / daily digest / weekly digest

---

## Database Schema

**properties**
- id, source_id, source_url (unique), title
- prefecture, city, address, lat, lng
- price, land_area_sqm, building_area_sqm, structure_type
- condition_label, municipality_program (bool)
- has_mains_water, has_city_sewage, has_gas
- nearest_grocery_min, nearest_hospital_min, nearest_station_min
- broadband_available, climate_zone
- raw_text, images_json
- first_seen_at, last_seen_at, is_active

**criteria_profiles** (saved user searches from onboarding)
- id, name, notify_email, alert_frequency
- regions_json, climate_zones_json
- max_price, free_listings_only
- min_land_sqm, min_building_sqm, max_building_sqm
- structure_types_json, max_condition_level
- municipality_program_required
- max_grocery_min, max_hospital_min, transit_required
- broadband_required, mains_water_required

**alerts**
- id, property_id, criteria_profile_id, sent_at

---

## Phased Build

### Phase 1 — Data Pipeline ✅
- [x] Project structure, venv, dependencies
- [x] Database models (SQLAlchemy)
- [x] Base scraper/importer class with normalize() → standard dict
- [x] 3 pilot municipal akiya bank scrapers (Nagano, Tokushima, Akita)
- [x] Deduplication (URL + content hash)
- [x] APScheduler: scrape every 6 hours

### Phase 2 — Intelligence Layer ✅
- [x] Claude API: parse Japanese listing text → structured fields
- [x] Auto-classify condition (move-in / fixer / ruin)
- [x] Detect municipality program mentions
- [x] Geo-enrichment: reverse geocode address → lat/lng, amenity distances (OSM/Nominatim)
- [x] Climate zone tagging by prefecture/region

### Phase 3 — Onboarding UI + Criteria Engine ✅
- [x] Onboarding wizard (5-step flow)
- [x] Criteria matching engine: evaluate properties against saved profiles
- [x] Email alert system (SMTP, HTML template)

### Phase 4 — Dashboard ✅
- [x] Property list view with filter/sort
- [x] Property detail page (photos, map, full info)
- [x] Saved searches management
- [x] OSM map on property detail (Leaflet, no API key)

### Phase 5 — Expand Coverage (Next)
- [ ] Add more municipal banks (target 20+ prefectures)
- [ ] RSS feed subscriptions where available
- [ ] CSV/Excel bulk import for municipalities that publish data files
- [ ] MLIT / e-Stat open data importer
- [ ] Daily / weekly digest batching (currently only immediate)
- [ ] Alembic migration files

---

## Project Structure
```
househunter/
├── househunter/
│   ├── app.py                  # FastAPI factory
│   ├── config.py               # Settings from .env
│   ├── database.py             # Async SQLAlchemy engine
│   ├── models.py               # ORM models
│   ├── matching.py             # Criteria matching engine
│   ├── alerts.py               # Email alert system
│   ├── scheduler.py            # APScheduler jobs
│   ├── scrapers/
│   │   ├── base.py             # Abstract base scraper
│   │   ├── pipeline.py         # Ingest + dedup
│   │   ├── nagano.py           # Nagano akiya bank
│   │   ├── tokushima.py        # Tokushima akiya bank
│   │   └── akita.py            # Akita akiya bank
│   ├── intelligence/
│   │   ├── parser.py           # Claude API integration
│   │   ├── geocoder.py         # Nominatim + Overpass
│   │   └── enricher.py         # Enrichment worker
│   ├── api/
│   │   ├── properties.py       # REST: /api/properties
│   │   └── profiles.py         # REST: /api/profiles
│   └── ui/
│       ├── routes.py           # HTMX + Jinja2 UI routes
│       ├── templates/
│       │   ├── base.html
│       │   ├── onboarding/     # 5-step wizard
│       │   ├── dashboard/      # List, detail, searches
│       │   ├── emails/         # Alert email template
│       │   └── partials/
│       └── static/css/main.css
├── main.py                     # uvicorn entry point
├── cli.py                      # Manual ops: scrape/enrich/match/stats
├── requirements.txt
├── .env.example
└── plan.md
```

## Quick Start
```bash
# 1. Create virtual environment
python3 -m venv .venv && source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure
cp .env.example .env
# Edit .env: add ANTHROPIC_API_KEY and SMTP credentials

# 4. Run
python main.py

# 5. Or use CLI for one-off operations
python cli.py scrape
python cli.py enrich
python cli.py stats
```

## Verification Checklist
1. `python cli.py scrape` → properties appear in DB
2. `python cli.py stats` → shows property count
3. Complete onboarding at http://localhost:8000 → criteria profile saved
4. `python cli.py match` → matching properties → email alert sent (or logged if no SMTP)
5. Open dashboard at http://localhost:8000/dashboard → browse and filter listings
6. Scheduler cycle → new listings detected within 6 hours of appearing on source
