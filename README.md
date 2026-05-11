# Hali — Flood Intelligence Platform

AI-driven flood intelligence for Nairobi's informal settlements.

**Hali connects upstream river behaviour to downstream human consequence — in time to act.**

---

## What Hali Does

| Mode | Who uses it | Output |
|------|-------------|--------|
| Before flood | City emergency coordinator | Settlement risk map, time-to-impact range, blockage alerts |
| During flood | Residents, community leaders | Crossing point status via WhatsApp/SMS in Swahili |
| After flood | County engineers, funders | Infrastructure priority map with structure type recommendations |

---

## Project Structure

```
hali-project/
├── backend/          # FastAPI + Python data processing
│   ├── app/
│   │   ├── api/      # REST + WebSocket endpoints
│   │   ├── core/     # Config, security, logging
│   │   ├── db/       # Database session, migrations
│   │   ├── models/   # SQLAlchemy ORM models
│   │   ├── schemas/  # Pydantic request/response schemas
│   │   ├── services/ # Engine 1, 2, 3 business logic
│   │   ├── workers/  # Celery async tasks
│   │   └── alerts/   # SMS/WhatsApp dispatch
│   ├── tests/        # Unit and integration tests
│   └── scripts/      # Data seeding, verification scripts
├── frontend/         # React + MapLibre GL dashboard
│   └── src/
│       ├── components/  # Map, dashboard, planning, alert UI
│       ├── hooks/       # Custom React hooks
│       ├── store/       # Zustand global state
│       ├── services/    # API client, WebSocket client
│       └── pages/       # Route-level page components
├── data/
│   ├── terrain/      # DEM rasters (not committed — download via script)
│   ├── training/     # Classifier training labels and arrays
│   ├── seeds/        # Database seed data (crossings, gauges)
│   └── exports/      # Generated county reports
├── infra/
│   ├── docker/       # Dockerfiles
│   └── nginx/        # Reverse proxy config
└── docs/
    ├── assumptions/  # Manning's n values, thresholds, weights
    ├── limitations/  # Declared limitations per feature
    └── model_cards/  # Classifier accuracy and training details
```

---

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+
- Docker + Docker Compose
- Google Earth Engine account (free research access)
- Africa's Talking account (free sandbox)

### 1. Start infrastructure
```bash
docker compose -f infra/docker/docker-compose.yml up -d
```

### 2. Backend
```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in credentials
python scripts/verify_sources.py   # Sprint 0 gate: all sources must pass
alembic upgrade head               # run DB migrations
python scripts/seed_db.py          # seed gauges, crossings, settlements
uvicorn app.main:app --reload
```

### 3. Frontend
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

### 4. Workers
```bash
cd backend
celery -A app.workers.celery_app worker --loglevel=info
celery -A app.workers.celery_app beat --loglevel=info
```

---

## Sprint Status

| Sprint | Name | Status |
|--------|------|--------|
| S0 | Foundation | 🔲 Not started |
| S1 | Engine 1 — Source Detection | 🔲 Not started |
| S2 | Engine 2 — Terrain & Flow | 🔲 Not started |
| S3 | Engine 2 — Blockage Detection | 🔲 Not started |
| S4 | Engine 3 — Crossing Intelligence | 🔲 Not started |
| S5 | Official Dashboard | 🔲 Not started |
| S6 | Infrastructure Planning Layer | 🔲 Not started |
| S7 | Hardening & Demo Prep | 🔲 Not started |
| S8 | Post-Hackathon Productionisation | 🔲 Not started |

---

## Data Sources

All data sources are publicly available. See `/docs/assumptions/` for thresholds and `/docs/limitations/` for declared limitations per feature.

| Source | What it provides | Access |
|--------|-----------------|--------|
| Kenya WRA | River gauge readings | waterresources.go.ke |
| GRDC | Historical discharge, bank-full thresholds | grdc.bafg.de |
| Open-Meteo | Rainfall forecast | api.open-meteo.com (no key needed) |
| TAHMO | East Africa weather stations | tahmo.org |
| NASA SMAP | Soil moisture | nsidc.org/data/smap |
| Copernicus DEM | 10m terrain elevation | spacedata.copernicus.eu |
| Sentinel-2 via GEE | Satellite imagery | earthengine.google.com |
| WorldPop | Population density | worldpop.org |
| OpenStreetMap | Roads, waterways, settlements | overpass-api.de |
| Africa's Talking | SMS/WhatsApp/USSD delivery | africastalking.com |

---

## Declared Limitations

Every limitation is documented before it is discovered in production. See `/docs/limitations/`.

- Population figures are **estimated** from WorldPop 100m grid — labelled as such everywhere
- Time-to-impact is a **range** from Manning's equation — not a hydraulic simulation  
- Blockage detection flags **probable candidates** for field verification — never auto-confirmed
- Documented incidents **undercount** actual events in informal settlements — acknowledged in UI
- Structure recommendations require **structural engineering validation** before construction

---

## Innovate4Cities 2026 — AI × City Climate Action Hackathon
