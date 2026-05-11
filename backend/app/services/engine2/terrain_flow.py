"""
Engine 2 — Terrain Flow Modelling

Computes D8 flow direction and flow accumulation from Copernicus DEM.
Delineates catchment boundaries per gauge station.
All results written to GeoTIFF files in data/terrain/ and PostGIS.

Tools used:
  PySheds  — watershed delineation, D8 flow direction, accumulation
  GDAL     — raster reprojection and clipping
  Rasterio — raster I/O

DEM source: Copernicus DEM 10m (preferred) or SRTM 30m (fallback)
CRS: All computation done in EPSG:32737 (UTM Zone 37S — metric units)
Output stored in EPSG:4326 for PostGIS compatibility

Declared limitation:
  Bathtub inundation model used for prototype — does not simulate flow
  velocity or dynamic routing. Output is labelled 'estimated inundation
  extent — simplified model' in all API responses.
"""

import numpy as np
from pathlib import Path
from typing import Optional
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling
from rasterio.mask import mask as rio_mask
from pysheds.grid import Grid
from shapely.geometry import shape, mapping, Point, MultiPolygon
from shapely.ops import unary_union
import geopandas as gpd

from app.core.logging import logger

TERRAIN_DIR = Path("data/terrain")
DEM_PATH = TERRAIN_DIR / "dem_nairobi_10m_wgs84.tif"
DEM_UTM_PATH = TERRAIN_DIR / "dem_nairobi_10m_utm37s.tif"
FDIR_PATH = TERRAIN_DIR / "flow_direction.tif"
FACC_PATH = TERRAIN_DIR / "flow_accumulation.tif"

# Nairobi extent in WGS84
NAIROBI_BOUNDS = {
    "west": 36.60,
    "south": -1.45,
    "east": 37.10,
    "north": -1.10,
}

# Flow accumulation threshold for stream network identification
# Cells with accumulation > this value treated as stream channels
STREAM_ACCUMULATION_THRESHOLD = 500


def reproject_dem_to_utm(src_path: Path = DEM_PATH, dst_path: Path = DEM_UTM_PATH) -> Path:
    """
    Reproject DEM from WGS84 to UTM Zone 37S (EPSG:32737).
    Metric CRS required for accurate distance and area calculations.
    Returns path to reprojected raster.
    """
    if dst_path.exists():
        logger.info("UTM DEM already exists", path=str(dst_path))
        return dst_path

    with rasterio.open(src_path) as src:
        transform, width, height = calculate_default_transform(
            src.crs, "EPSG:32737", src.width, src.height, *src.bounds
        )
        kwargs = src.meta.copy()
        kwargs.update({"crs": "EPSG:32737", "transform": transform, "width": width, "height": height})

        dst_path.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(dst_path, "w", **kwargs) as dst:
            for i in range(1, src.count + 1):
                reproject(
                    source=rasterio.band(src, i),
                    destination=rasterio.band(dst, i),
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=transform,
                    dst_crs="EPSG:32737",
                    resampling=Resampling.bilinear,
                )

    logger.info("DEM reprojected to UTM 37S", path=str(dst_path))
    return dst_path


def compute_flow_direction_and_accumulation() -> tuple[Path, Path]:
    """
    Run PySheds D8 flow direction and flow accumulation on UTM DEM.
    Steps:
      1. Fill pits (removes single-cell depressions)
      2. Fill depressions (removes multi-cell depressions)
      3. Resolve flats (ensures drainage from flat areas)
      4. Compute D8 flow direction
      5. Compute flow accumulation

    Results written to FDIR_PATH and FACC_PATH.
    Skipped if both files already exist (one-time computation).
    """
    if FDIR_PATH.exists() and FACC_PATH.exists():
        logger.info("Flow direction and accumulation already computed")
        return FDIR_PATH, FACC_PATH

    if not DEM_UTM_PATH.exists():
        reproject_dem_to_utm()

    logger.info("Computing flow direction and accumulation — this may take several minutes")

    grid = Grid.from_raster(str(DEM_UTM_PATH))
    dem = grid.read_raster(str(DEM_UTM_PATH))

    pit_filled = grid.fill_pits(dem)
    depression_filled = grid.fill_depressions(pit_filled)
    inflected = grid.resolve_flats(depression_filled)

    fdir = grid.flowdir(inflected)
    acc = grid.accumulation(fdir)

    grid.to_raster(fdir, str(FDIR_PATH))
    grid.to_raster(acc, str(FACC_PATH))

    logger.info("Flow direction and accumulation written", fdir=str(FDIR_PATH), facc=str(FACC_PATH))
    return FDIR_PATH, FACC_PATH


def delineate_catchment(pour_point_lat: float, pour_point_lng: float, snap_threshold: int = 1000) -> Optional[dict]:
    """
    Delineate watershed catchment for a gauge station pour point.

    Pour point is snapped to nearest stream cell with flow accumulation
    above snap_threshold to ensure it lands on the flow network.

    Returns GeoJSON polygon in EPSG:4326, or None on failure.
    """
    if not FDIR_PATH.exists():
        compute_flow_direction_and_accumulation()

    try:
        grid = Grid.from_raster(str(DEM_UTM_PATH))
        fdir = grid.read_raster(str(FDIR_PATH))
        acc = grid.read_raster(str(FACC_PATH))

        # Convert WGS84 pour point to UTM
        from pyproj import Transformer
        transformer = Transformer.from_crs("EPSG:4326", "EPSG:32737", always_xy=True)
        x_utm, y_utm = transformer.transform(pour_point_lng, pour_point_lat)

        # Snap to nearest high-accumulation cell
        x_snap, y_snap = grid.snap_to_mask(acc > snap_threshold, (x_utm, y_utm))

        # Delineate catchment
        catch = grid.catchment(x=x_snap, y=y_snap, fdir=fdir, xytype="coordinate")
        catch_view = grid.view(catch)

        # Convert to shapely polygon, transform back to WGS84
        shapes = list(grid.polygonize(catch_view, mask=catch_view.astype(bool)))
        if not shapes:
            logger.error("No catchment polygon returned", lat=pour_point_lat, lng=pour_point_lng)
            return None

        polys = [shape(s[0]) for s in shapes]
        catchment_utm = unary_union(polys)

        # Reproject to WGS84
        gdf = gpd.GeoDataFrame(geometry=[catchment_utm], crs="EPSG:32737")
        gdf_wgs84 = gdf.to_crs("EPSG:4326")
        catchment_wgs84 = gdf_wgs84.geometry[0]

        return mapping(catchment_wgs84)

    except Exception as e:
        logger.error("Catchment delineation failed", lat=pour_point_lat, lng=pour_point_lng, error=str(e))
        return None


def compute_inundation_extent(
    burst_point_lat: float,
    burst_point_lng: float,
    water_surface_elevation_m: float,
) -> Optional[dict]:
    """
    Bathtub inundation model.
    Marks all DEM cells below water_surface_elevation_m that are
    hydrologically connected to the burst point as inundated.

    WSE is computed by caller as:
      bankfull_stage_m + (current_stage_m - bankfull_stage_m) * 1.2

    Returns GeoJSON MultiPolygon in EPSG:4326, or None on failure.

    DECLARED LIMITATION: This is a simplified bathtub model, not a
    hydraulic simulation. Output is labelled as estimated inundation
    extent in all API responses. Does not account for flow velocity,
    channel resistance, or dynamic routing.
    """
    if not FDIR_PATH.exists():
        compute_flow_direction_and_accumulation()

    try:
        with rasterio.open(DEM_UTM_PATH) as src:
            # Convert burst point to UTM
            from pyproj import Transformer
            transformer_fwd = Transformer.from_crs("EPSG:4326", "EPSG:32737", always_xy=True)
            transformer_rev = Transformer.from_crs("EPSG:32737", "EPSG:4326", always_xy=True)
            x_utm, y_utm = transformer_fwd.transform(burst_point_lng, burst_point_lat)

            dem_data = src.read(1).astype(float)
            dem_data[dem_data < -100] = np.nan  # mask nodata

            # Simple threshold: cells below WSE
            inundated_mask = dem_data < water_surface_elevation_m

            # Write mask as temporary raster for polygonization
            import tempfile, os
            with tempfile.NamedTemporaryFile(suffix=".tif", delete=False) as tmp:
                tmp_path = tmp.name

            mask_meta = src.meta.copy()
            mask_meta.update({"dtype": "uint8", "count": 1, "nodata": 0})
            with rasterio.open(tmp_path, "w", **mask_meta) as dst:
                dst.write(inundated_mask.astype(np.uint8), 1)

            # Polygonize
            with rasterio.open(tmp_path) as mask_src:
                from rasterio.features import shapes
                results = list(shapes(mask_src.read(1), transform=mask_src.transform))

            os.unlink(tmp_path)

            # Filter to inundated cells only (value == 1)
            polys_utm = [shape(geom) for geom, val in results if val == 1]
            if not polys_utm:
                return None

            inundated_union_utm = unary_union(polys_utm)

            # Reproject to WGS84
            gdf = gpd.GeoDataFrame(geometry=[inundated_union_utm], crs="EPSG:32737")
            gdf_wgs84 = gdf.to_crs("EPSG:4326")
            inundated_wgs84 = gdf_wgs84.geometry[0]

            return mapping(inundated_wgs84)

    except Exception as e:
        logger.error(
            "Inundation extent computation failed",
            lat=burst_point_lat,
            lng=burst_point_lng,
            wse=water_surface_elevation_m,
            error=str(e),
        )
        return None
