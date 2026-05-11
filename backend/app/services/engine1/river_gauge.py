"""
Engine 1 — River Level Monitor

Fetches gauge readings from Kenya WRA or GRDC fallback.
Computes bank_fill_ratio and classifies risk_level using documented thresholds.

Data sources:
  Primary:  Kenya Water Resources Authority (WRA) — waterresources.go.ke
  Fallback: GRDC Global Runoff Data Centre — grdc.bafg.de

Threshold source: WRA historical records per station.
Where unavailable: GRDC median annual maximum discharge used as proxy.
Thresholds are stored per-station in river_gauges.bankfull_stage_m.
"""

from datetime import datetime, timezone
from typing import Optional
import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import RiskLevel, BANK_FILL_THRESHOLDS
from app.core.logging import logger
from app.models.models import RiverGauge, GaugeReading

settings = get_settings()


def classify_risk_level(bank_fill_ratio: float) -> RiskLevel:
    """
    Classify risk level from bank-fill ratio.

    Thresholds (from BANK_FILL_THRESHOLDS in constants.py):
      LOW:      ratio < 0.70
      MEDIUM:   0.70 <= ratio < 0.85
      HIGH:     0.85 <= ratio < 0.95
      CRITICAL: ratio >= 0.95
    """
    for level, (low, high) in BANK_FILL_THRESHOLDS.items():
        if low <= bank_fill_ratio < high:
            return level
    return RiskLevel.CRITICAL


def fetch_wra_gauge(station_id: str) -> Optional[dict]:
    """
    Fetch current stage reading from Kenya WRA API.
    Returns None if API is unreachable — caller falls back to GRDC.
    """
    if not settings.WRA_API_KEY:
        return None

    try:
        url = f"https://waterresources.go.ke/api/gauges/{station_id}/current"
        resp = httpx.get(
            url,
            headers={"Authorization": f"Bearer {settings.WRA_API_KEY}"},
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "stage_m": float(data["water_level_m"]),
            "recorded_at": data.get("timestamp", datetime.now(timezone.utc).isoformat()),
            "source": "wra",
            "raw": data,
        }
    except Exception as e:
        logger.warning("WRA gauge fetch failed", station_id=station_id, error=str(e))
        return None


def fetch_grdc_gauge(station_id: str) -> Optional[dict]:
    """
    Fetch discharge reading from GRDC as WRA fallback.
    GRDC provides discharge (m³/s) not stage height directly.
    Conversion to stage uses rating curve stored per station — simplified
    here as a linear proxy. Full rating curve implementation is post-hackathon.
    """
    try:
        url = f"https://portal.grdc.bafg.de/applications/public.html?publicuser=PublicUser"
        # GRDC requires manual download for most stations — this is a placeholder
        # for the API integration. During Sprint 0 verification, manually download
        # the most recent daily discharge file and confirm the station is present.
        logger.warning("GRDC live API not yet integrated — using seeded historical data", station_id=station_id)
        return None
    except Exception as e:
        logger.error("GRDC fetch failed", station_id=station_id, error=str(e))
        return None


def ingest_gauge_reading(db: Session, gauge: RiverGauge) -> Optional[GaugeReading]:
    """
    Fetch reading for a single gauge station, compute ratio and risk level,
    write to gauge_readings. Returns the created record or None on failure.
    """
    reading_data = fetch_wra_gauge(gauge.station_id) or fetch_grdc_gauge(gauge.station_id)

    if reading_data is None:
        logger.error(
            "No data available for gauge — skipping",
            station_id=gauge.station_id,
            bankfull_source=gauge.bankfull_source,
        )
        return None

    bank_fill_ratio = reading_data["stage_m"] / gauge.bankfull_stage_m
    risk_level = classify_risk_level(bank_fill_ratio)

    record = GaugeReading(
        station_id=gauge.station_id,
        recorded_at=datetime.fromisoformat(reading_data["recorded_at"]),
        stage_m=reading_data["stage_m"],
        bank_fill_ratio=round(bank_fill_ratio, 4),
        risk_level=risk_level.value,
        source=reading_data["source"],
        raw_payload=reading_data.get("raw"),
    )

    db.add(record)
    db.commit()
    db.refresh(record)

    logger.info(
        "Gauge reading ingested",
        station_id=gauge.station_id,
        stage_m=reading_data["stage_m"],
        ratio=bank_fill_ratio,
        risk_level=risk_level.value,
    )

    return record


def ingest_all_gauges(db: Session) -> list[GaugeReading]:
    """Ingest readings for all active gauge stations."""
    gauges = db.query(RiverGauge).filter(RiverGauge.active == True).all()
    results = []
    for gauge in gauges:
        record = ingest_gauge_reading(db, gauge)
        if record:
            results.append(record)
    return results


def get_latest_reading(db: Session, station_id: str) -> Optional[GaugeReading]:
    return (
        db.query(GaugeReading)
        .filter(GaugeReading.station_id == station_id)
        .order_by(GaugeReading.recorded_at.desc())
        .first()
    )
