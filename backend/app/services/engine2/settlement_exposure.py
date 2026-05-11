"""
Engine 2 — Settlement Exposure Calculator

Intersects predicted inundation extent with settlement boundaries
and WorldPop population density raster to compute estimated affected population.

Population source: WorldPop Kenya 2020 constrained estimates
  - 100m resolution
  - Aligned to 2019 Kenya census
  - Download: worldpop.org/geodata/summary?id=49785

All population figures are labelled 'estimated' — WorldPop 100m resolution
means values are approximations, not precise headcounts. Informal settlements
are likely undercounted in WorldPop 2020 data.

DECLARED LIMITATION: Population figures are estimates from WorldPop 100m grid.
This is declared in every API response that returns a population number.
"""

import numpy as np
from pathlib import Path
from typing import Optional
from shapely.geometry import shape
import geopandas as gpd
import rasterio
from rasterio.mask import mask as rio_mask
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models.models import Settlement

TERRAIN_DIR = Path("data/terrain")
WORLDPOP_PATH = TERRAIN_DIR / "ken_ppp_2020_constrained.tif"

# Population estimate disclaimer attached to every response
POP_ESTIMATE_DISCLAIMER = (
    "Estimated population from WorldPop Kenya 2020 constrained 100m grid. "
    "Figures are approximations — informal settlements may be undercounted."
)


def compute_population_in_polygon(polygon_geojson: dict) -> Optional[int]:
    """
    Sum WorldPop population raster values within a given polygon.
    Each pixel value = persons per pixel (not per km²).

    Returns integer estimate, or None if raster unavailable.
    """
    if not WORLDPOP_PATH.exists():
        logger.warning(
            "WorldPop raster not found — download from worldpop.org",
            expected_path=str(WORLDPOP_PATH),
        )
        return None

    try:
        poly_shape = shape(polygon_geojson)

        with rasterio.open(WORLDPOP_PATH) as src:
            out_image, _ = rio_mask(src, [poly_shape.__geo_interface__], crop=True)
            data = out_image[0].astype(float)

            # WorldPop nodata value is typically -99999 or 0
            nodata = src.nodata if src.nodata is not None else -99999
            data[data == nodata] = 0
            data[data < 0] = 0

            total_population = int(np.sum(data))
            return total_population

    except Exception as e:
        logger.error("WorldPop raster extraction failed", error=str(e))
        return None


def get_affected_settlements(db: Session, inundation_geojson: dict) -> list[dict]:
    """
    Find all settlements that intersect the inundation extent.
    Uses PostGIS ST_Intersects for spatial query.

    Returns list of dicts with settlement info and intersection area.
    """
    from sqlalchemy import text

    inundation_wkt = shape(inundation_geojson).wkt

    rows = db.execute(
        text("""
            SELECT
                s.id,
                s.name,
                s.pop_estimate,
                s.pop_source,
                ST_Area(ST_Intersection(
                    s.boundary,
                    ST_GeomFromText(:wkt, 4326)
                )::geography) AS intersection_area_m2,
                ST_Area(s.boundary::geography) AS total_area_m2
            FROM settlements s
            WHERE ST_Intersects(
                s.boundary,
                ST_GeomFromText(:wkt, 4326)
            )
        """),
        {"wkt": inundation_wkt},
    ).fetchall()

    results = []
    for row in rows:
        coverage_pct = (row.intersection_area_m2 / row.total_area_m2 * 100) if row.total_area_m2 > 0 else 0
        results.append({
            "settlement_id": row.id,
            "name": row.name,
            "worldpop_estimate": row.pop_estimate,
            "intersection_area_m2": round(row.intersection_area_m2, 0),
            "settlement_coverage_pct": round(coverage_pct, 1),
        })

    return results


def compute_settlement_exposure(
    db: Session,
    inundation_geojson: dict,
) -> dict:
    """
    Full settlement exposure computation for a given inundation extent.

    Returns:
      - affected_settlements: list of settlement summaries
      - estimated_population_in_path: int from WorldPop raster
      - pop_estimate_disclaimer: string to attach to all API responses
      - total_inundation_area_m2: float
    """
    inundation_shape = shape(inundation_geojson)
    total_area_m2 = float(
        gpd.GeoDataFrame(geometry=[inundation_shape], crs="EPSG:4326")
        .to_crs("EPSG:32737")
        .geometry[0]
        .area
    )

    affected_settlements = get_affected_settlements(db, inundation_geojson)
    pop_in_path = compute_population_in_polygon(inundation_geojson)

    logger.info(
        "Settlement exposure computed",
        affected_count=len(affected_settlements),
        estimated_population=pop_in_path,
        inundation_area_m2=round(total_area_m2, 0),
    )

    return {
        "affected_settlements": affected_settlements,
        "estimated_population_in_path": pop_in_path,
        "pop_estimate_disclaimer": POP_ESTIMATE_DISCLAIMER,
        "total_inundation_area_m2": round(total_area_m2, 0),
    }
