"""
Engine 1 — Soil Moisture Monitor

Downloads NASA SMAP soil moisture composite tiles and extracts
per-catchment moisture fraction. Computes runoff_multiplier applied
to base risk score.

Source: NASA SMAP Level-3 (SPL3SMP) — 36km resolution, 2-3 day composite
Access: NASA EarthData (urs.earthdata.nasa.gov) — free registration required

Runoff multiplier range: 1.0 (dry) to 1.8 (saturated)
Basis: Infiltration research for clay-dominant East African soils
Declared limitation: 36km resolution means multiplier is a catchment average,
not a spatially precise measurement.
"""

import os
import numpy as np
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional
import requests
import rasterio
from rasterio.mask import mask
from shapely.geometry import shape
from geoalchemy2.shape import to_shape

from app.core.config import get_settings
from app.core.constants import RUNOFF_MULTIPLIER_DRY, RUNOFF_MULTIPLIER_SATURATED
from app.core.logging import logger

settings = get_settings()

SMAP_BASE_URL = "https://n5eil01u.ecs.nsidc.org/SMAP/SPL3SMP.008"
TERRAIN_DIR = Path("data/terrain")


def compute_runoff_multiplier(moisture_fraction: float) -> float:
    """
    Linear interpolation between dry (1.0) and saturated (1.8) multiplier.
    Input moisture_fraction expected in range 0.0 to 1.0.
    Clamped to valid range before interpolation.
    """
    fraction = max(0.0, min(1.0, moisture_fraction))
    multiplier = RUNOFF_MULTIPLIER_DRY + fraction * (RUNOFF_MULTIPLIER_SATURATED - RUNOFF_MULTIPLIER_DRY)
    return round(multiplier, 3)


def download_smap_tile(date: datetime) -> Optional[Path]:
    """
    Download NASA SMAP SPL3SMP HDF5 tile for the given date.
    Requires EarthData credentials in environment.

    SMAP is a 2-3 day composite — use the most recent available date.
    Returns local path to downloaded file, or None on failure.
    """
    if not settings.EARTHDATA_USERNAME or not settings.EARTHDATA_PASSWORD:
        logger.warning("EarthData credentials not set — soil moisture unavailable")
        return None

    date_str = date.strftime("%Y.%m.%d")
    filename = f"SMAP_L3_SM_P_{date.strftime('%Y%m%d')}_R18290_001.h5"
    local_path = TERRAIN_DIR / filename

    if local_path.exists():
        logger.info("SMAP tile already cached", path=str(local_path))
        return local_path

    url = f"{SMAP_BASE_URL}/{date_str}/{filename}"

    try:
        with requests.Session() as session:
            session.auth = (settings.EARTHDATA_USERNAME, settings.EARTHDATA_PASSWORD)
            resp = session.get(url, stream=True, timeout=60)
            resp.raise_for_status()

            TERRAIN_DIR.mkdir(parents=True, exist_ok=True)
            with open(local_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)

        logger.info("SMAP tile downloaded", path=str(local_path))
        return local_path

    except Exception as e:
        logger.error("SMAP download failed", date=date_str, error=str(e))
        return None


def extract_moisture_for_catchment(tile_path: Path, catchment_geom) -> Optional[float]:
    """
    Extract mean soil moisture value within a catchment polygon from SMAP HDF5.
    Returns moisture_fraction in range 0.0-1.0, or None if extraction fails.

    SMAP HDF5 structure: Soil_Moisture_Retrieval_Data/soil_moisture
    Fill value: -9999.0 (masked out before mean)
    """
    try:
        # HDF5 access via rasterio with GDAL HDF4/5 driver
        smap_dataset = f'HDF5:"{tile_path}"://Soil_Moisture_Retrieval_Data/soil_moisture'
        catchment_shape = to_shape(catchment_geom)

        with rasterio.open(smap_dataset) as src:
            out_image, _ = mask(src, [catchment_shape.__geo_interface__], crop=True)
            data = out_image[0].astype(float)
            data[data < 0] = np.nan  # mask fill values

            if np.all(np.isnan(data)):
                logger.warning("No valid SMAP pixels in catchment — using default multiplier")
                return None

            mean_moisture = float(np.nanmean(data))
            return round(mean_moisture, 4)

    except Exception as e:
        logger.error("SMAP extraction failed", tile_path=str(tile_path), error=str(e))
        return None


def get_soil_moisture_multiplier(catchment_geom, date: Optional[datetime] = None) -> tuple[float, float, str]:
    """
    Returns (moisture_fraction, runoff_multiplier, basis_note).

    If SMAP is unavailable, returns a conservative default multiplier of 1.3
    clearly labelled as a default assumption.
    """
    DEFAULT_MULTIPLIER = 1.3
    DEFAULT_BASIS = "default_assumption_smap_unavailable — conservative fixed value 1.3"

    if date is None:
        date = datetime.now(timezone.utc) - timedelta(days=2)

    tile_path = download_smap_tile(date)

    if tile_path is None or catchment_geom is None:
        return (None, DEFAULT_MULTIPLIER, DEFAULT_BASIS)

    moisture = extract_moisture_for_catchment(tile_path, catchment_geom)

    if moisture is None:
        return (None, DEFAULT_MULTIPLIER, DEFAULT_BASIS)

    multiplier = compute_runoff_multiplier(moisture)
    basis = f"nasa_smap_spl3smp_{date.strftime('%Y%m%d')}_36km_composite"

    return (moisture, multiplier, basis)
