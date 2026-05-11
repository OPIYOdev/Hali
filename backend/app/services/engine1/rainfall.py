"""
Engine 1 — Rainfall Accumulation Monitor

Fetches 1h, 6h, 24h rainfall accumulation per catchment centroid.

Primary source:  Open-Meteo (no API key required for free tier)
Secondary source: TAHMO East Africa weather station network

Catchment centroids are derived from PostGIS-stored catchment polygons
computed in Sprint 2 using PySheds D8 flow direction on Copernicus DEM.
"""

from datetime import datetime, timezone
from typing import Optional
import httpx
from sqlalchemy.orm import Session
from sqlalchemy import func
from geoalchemy2.functions import ST_X, ST_Y, ST_Centroid

from app.core.config import get_settings
from app.core.logging import logger
from app.models.models import RiverSegment, RainfallReading  # RainfallReading added in Sprint 1

settings = get_settings()


def fetch_open_meteo_rainfall(lat: float, lng: float) -> Optional[dict]:
    """
    Fetch hourly rainfall forecast and recent accumulation from Open-Meteo.
    No API key required. Free tier supports up to 10,000 requests/day.

    Returns mm for last 1h, 6h, 24h based on hourly precipitation sum.
    """
    try:
        resp = httpx.get(
            f"{settings.OPEN_METEO_BASE_URL}/forecast",
            params={
                "latitude": lat,
                "longitude": lng,
                "hourly": "precipitation",
                "past_days": 1,
                "forecast_days": 2,
                "timezone": "Africa/Nairobi",
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()

        times = data["hourly"]["time"]
        precip = data["hourly"]["precipitation"]

        now_idx = len(times) // 2  # approximate current hour

        mm_1h = precip[now_idx] if now_idx < len(precip) else 0.0
        mm_6h = sum(precip[max(0, now_idx - 6):now_idx + 1])
        mm_24h = sum(precip[max(0, now_idx - 24):now_idx + 1])

        return {
            "mm_1h": round(mm_1h, 2),
            "mm_6h": round(mm_6h, 2),
            "mm_24h": round(mm_24h, 2),
            "source": "open_meteo",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        logger.error("Open-Meteo fetch failed", lat=lat, lng=lng, error=str(e))
        return None


def fetch_tahmo_rainfall(lat: float, lng: float) -> Optional[dict]:
    """
    Fetch most recent hourly rainfall from nearest TAHMO station.
    Requires TAHMO_API_KEY and TAHMO_API_SECRET in environment.

    TAHMO covers East Africa with ~600 stations. Coverage near Nairobi
    informal settlements may be sparse — Open-Meteo is primary.
    """
    if not settings.TAHMO_API_KEY:
        return None

    try:
        # TAHMO API: find nearest station then fetch measurements
        resp = httpx.get(
            "https://datahub.tahmo.org/services/measurements/v2/stations/nearest",
            params={"lat": lat, "lon": lng, "variable": "pr"},
            auth=(settings.TAHMO_API_KEY, settings.TAHMO_API_SECRET),
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()

        if not data.get("results"):
            return None

        station = data["results"][0]
        mm_1h = float(station.get("value", 0.0))

        return {
            "mm_1h": mm_1h,
            "mm_6h": None,  # requires time series query — implement in Sprint 1 Week 2
            "mm_24h": None,
            "source": "tahmo",
            "station_id": station.get("station"),
            "recorded_at": station.get("timestamp", datetime.now(timezone.utc).isoformat()),
        }
    except Exception as e:
        logger.warning("TAHMO fetch failed", error=str(e))
        return None


def ingest_rainfall_for_segment(db: Session, segment: RiverSegment) -> Optional[dict]:
    """
    Fetch rainfall for a river segment's catchment centroid.
    Uses catchment_boundary centroid if available, falls back to geometry midpoint.
    """
    # Get catchment centroid coordinates from PostGIS
    if segment.catchment_boundary:
        centroid = db.query(
            ST_X(ST_Centroid(segment.catchment_boundary)),
            ST_Y(ST_Centroid(segment.catchment_boundary)),
        ).first()
    else:
        centroid = db.query(
            ST_X(ST_Centroid(segment.geometry)),
            ST_Y(ST_Centroid(segment.geometry)),
        ).first()

    if not centroid:
        logger.warning("No geometry for segment", segment_id=segment.id)
        return None

    lng, lat = centroid

    data = fetch_open_meteo_rainfall(lat, lng) or fetch_tahmo_rainfall(lat, lng)

    if data is None:
        logger.error("No rainfall data available for segment", segment_id=segment.id)
        return None

    logger.info(
        "Rainfall ingested",
        segment_id=segment.id,
        mm_1h=data["mm_1h"],
        mm_24h=data.get("mm_24h"),
        source=data["source"],
    )

    return data
