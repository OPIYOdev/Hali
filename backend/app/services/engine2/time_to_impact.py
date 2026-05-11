"""
Engine 2 — Time-to-Impact Estimator

Estimates how many hours remain before flood water reaches a settlement
from a river burst point, using Manning's equation for open channel flow.

DECLARED LIMITATION:
  Manning's equation applied to a 10m DEM introduces uncertainty.
  Time window is presented as a RANGE, not a single number.
  The range reflects the uncertainty honestly — a narrow range would
  claim more precision than the data supports.

Manning's equation: V = (1/n) × R^(2/3) × S^(1/2)
  n = Manning's roughness coefficient
  R = hydraulic radius (estimated from channel width and depth)
  S = channel slope (computed from DEM elevation difference)

Sources:
  n = 0.035 for natural channels (Open channel hydraulics literature
      for tropical urban streams — see docs/assumptions/mannings_n.md)
  Channel width: from OSM where available, 2.0m default where unknown
    (declared in output when default is used)
  Slope: computed from Copernicus/SRTM DEM
"""

import numpy as np
from pathlib import Path
from typing import Optional
import rasterio
from pyproj import Transformer

from app.core.logging import logger

TERRAIN_DIR = Path("data/terrain")
DEM_UTM_PATH = TERRAIN_DIR / "dem_nairobi_10m_utm37s.tif"

# Manning's roughness coefficient for natural channels
# Source: documented in docs/assumptions/mannings_n.md
MANNINGS_N = 0.035

# Default hydraulic radius when channel width is unknown
# Declared in API response when this default is used
DEFAULT_HYDRAULIC_RADIUS_M = 1.0
DEFAULT_HYDRAULIC_RADIUS_BASIS = "default_assumption_channel_width_unknown_2m_assumed"

# Velocity reduction factor for conservative estimate
# Accounts for channel obstacles, vegetation, debris during flood
CONSERVATIVE_VELOCITY_FACTOR = 0.5


def compute_channel_slope(
    burst_lat: float,
    burst_lng: float,
    target_lat: float,
    target_lng: float,
) -> Optional[float]:
    """
    Compute mean channel slope between burst point and target along flow path.
    Approximated as elevation difference / horizontal distance from DEM.

    Returns slope as dimensionless ratio (rise/run), or None if DEM unavailable.
    """
    if not DEM_UTM_PATH.exists():
        logger.warning("UTM DEM not available for slope calculation")
        return None

    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32737", always_xy=True)

    burst_x, burst_y = transformer.transform(burst_lng, burst_lat)
    target_x, target_y = transformer.transform(target_lng, target_lat)

    try:
        with rasterio.open(DEM_UTM_PATH) as src:
            def sample_elevation(x, y):
                row, col = src.index(x, y)
                row = max(0, min(row, src.height - 1))
                col = max(0, min(col, src.width - 1))
                window = rasterio.windows.Window(col, row, 1, 1)
                data = src.read(1, window=window)
                val = float(data[0, 0])
                return val if val > -9000 else None

            elev_burst = sample_elevation(burst_x, burst_y)
            elev_target = sample_elevation(target_x, target_y)

        if elev_burst is None or elev_target is None:
            return None

        horizontal_dist_m = np.sqrt((burst_x - target_x) ** 2 + (burst_y - target_y) ** 2)
        elevation_diff_m = max(0.0, elev_burst - elev_target)

        if horizontal_dist_m < 1.0:
            return None

        slope = elevation_diff_m / horizontal_dist_m
        # Minimum slope to avoid near-zero velocity in flat terrain
        slope = max(slope, 0.0001)

        return round(slope, 6)

    except Exception as e:
        logger.error("Slope computation failed", error=str(e))
        return None


def compute_flow_velocity(
    slope: float,
    hydraulic_radius_m: float,
    n: float = MANNINGS_N,
) -> float:
    """
    Manning's equation: V = (1/n) × R^(2/3) × S^(1/2)

    Returns flow velocity in m/s.
    """
    velocity = (1.0 / n) * (hydraulic_radius_m ** (2.0 / 3.0)) * (slope ** 0.5)
    return round(velocity, 4)


def estimate_time_to_impact(
    burst_lat: float,
    burst_lng: float,
    target_lat: float,
    target_lng: float,
    channel_width_m: Optional[float] = None,
    channel_depth_m: Optional[float] = None,
) -> dict:
    """
    Estimate time window for flood water to travel from burst point to target.

    Returns dict with:
      - time_window_low_h: optimistic hours (clear channel, maximum velocity)
      - time_window_high_h: conservative hours (obstacles, reduced velocity)
      - velocity_ms: computed Manning's velocity
      - slope: DEM-derived channel slope
      - hydraulic_radius_m: used in calculation
      - basis: string documenting all assumptions
      - uncertainty_note: human-readable disclaimer for UI display

    If DEM is unavailable, returns directional guidance only (imminent / hours / day).
    """
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32737", always_xy=True)
    burst_x, burst_y = transformer.transform(burst_lng, burst_lat)
    target_x, target_y = transformer.transform(target_lng, target_lat)
    distance_m = np.sqrt((burst_x - target_x) ** 2 + (burst_y - target_y) ** 2)

    slope = compute_channel_slope(burst_lat, burst_lng, target_lat, target_lng)

    if slope is None:
        return {
            "time_window_low_h": None,
            "time_window_high_h": None,
            "directional_guidance": "hours",
            "basis": "dem_unavailable_directional_only",
            "uncertainty_note": (
                "DEM not available for time calculation. "
                "Based on distance and typical channel velocities, "
                "impact is estimated within hours."
            ),
        }

    # Hydraulic radius: R ≈ (width × depth) / (width + 2×depth)
    # Where width or depth unknown, use default with declaration
    hydraulic_radius_basis = "osm_channel_width"
    if channel_width_m is None:
        channel_width_m = 2.0
        hydraulic_radius_basis = DEFAULT_HYDRAULIC_RADIUS_BASIS

    channel_depth_m = channel_depth_m or 1.0
    hydraulic_radius_m = (channel_width_m * channel_depth_m) / (channel_width_m + 2 * channel_depth_m)
    hydraulic_radius_m = max(hydraulic_radius_m, 0.1)

    velocity_ms = compute_flow_velocity(slope, hydraulic_radius_m)

    # Optimistic: full velocity, clear channel
    time_low_h = distance_m / (velocity_ms * 3600)

    # Conservative: half velocity, obstacles and debris
    time_high_h = distance_m / (velocity_ms * CONSERVATIVE_VELOCITY_FACTOR * 3600)

    # Round to nearest 0.5h for honest representation of precision
    time_low_h = round(time_low_h * 2) / 2
    time_high_h = round(time_high_h * 2) / 2

    basis = (
        f"mannings_equation | n={MANNINGS_N} | "
        f"slope={slope:.6f} | R={hydraulic_radius_m:.2f}m | "
        f"width_basis={hydraulic_radius_basis} | "
        f"distance={distance_m:.0f}m | "
        f"dem=copernicus_10m_utm37s"
    )

    uncertainty_note = (
        f"Time window estimated using Manning's equation applied to 10m DEM terrain data. "
        f"Range reflects channel uncertainty — optimistic assumes clear flow path, "
        f"conservative assumes 50% velocity reduction from obstacles and debris. "
        f"This is not a hydraulic simulation."
    )

    return {
        "time_window_low_h": time_low_h,
        "time_window_high_h": time_high_h,
        "directional_guidance": "imminent" if time_low_h < 1 else "hours" if time_high_h < 12 else "day",
        "distance_m": round(distance_m, 0),
        "slope": slope,
        "velocity_ms": velocity_ms,
        "hydraulic_radius_m": round(hydraulic_radius_m, 3),
        "basis": basis,
        "uncertainty_note": uncertainty_note,
    }
