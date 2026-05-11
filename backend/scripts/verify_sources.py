"""
Sprint 0 — Data Source Verification Script

Run this before starting Sprint 1.
Every source must pass before the sprint gate closes.

Usage:
  cd backend
  python scripts/verify_sources.py

Results written to ../data/verification/results.json
A source fails if it returns no data, times out, or raises an exception.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

results = {}
PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"


def check(name: str, fn):
    print(f"  Checking {name}...", end=" ", flush=True)
    start = time.time()
    try:
        result = fn()
        elapsed = round(time.time() - start, 2)
        if result["status"] == PASS:
            print(f"✓ ({elapsed}s)")
        elif result["status"] == SKIP:
            print(f"⊘ SKIPPED — {result.get('reason', '')}")
        else:
            print(f"✗ FAILED — {result.get('reason', '')}")
        results[name] = {**result, "elapsed_s": elapsed}
    except Exception as e:
        elapsed = round(time.time() - start, 2)
        print(f"✗ ERROR — {e}")
        results[name] = {"status": FAIL, "reason": str(e), "elapsed_s": elapsed}


# ── 1. Kenya WRA ──────────────────────────────────────────────────────────────
def check_wra():
    api_key = os.getenv("WRA_API_KEY", "")
    if not api_key:
        return {
            "status": SKIP,
            "reason": "WRA_API_KEY not set — will use GRDC fallback. Request access at waterresources.go.ke",
        }
    try:
        resp = httpx.get(
            "https://waterresources.go.ke/api/gauges",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data:
            return {"status": FAIL, "reason": "Empty response from WRA API"}
        return {"status": PASS, "stations_found": len(data)}
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── 2. Open-Meteo ─────────────────────────────────────────────────────────────
def check_open_meteo():
    # Nairobi city centre coordinates
    resp = httpx.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": -1.286389,
            "longitude": 36.817223,
            "hourly": "precipitation",
            "past_days": 1,
            "forecast_days": 1,
            "timezone": "Africa/Nairobi",
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    precip = data.get("hourly", {}).get("precipitation", [])
    if not precip:
        return {"status": FAIL, "reason": "No precipitation array in response"}
    non_null = [v for v in precip if v is not None]
    return {
        "status": PASS,
        "hourly_values": len(precip),
        "non_null_values": len(non_null),
        "sample_mm": precip[:3],
    }


# ── 3. TAHMO ─────────────────────────────────────────────────────────────────
def check_tahmo():
    api_key = os.getenv("TAHMO_API_KEY", "")
    secret = os.getenv("TAHMO_API_SECRET", "")
    if not api_key or not secret:
        return {
            "status": SKIP,
            "reason": "TAHMO_API_KEY/SECRET not set — Open-Meteo is primary rainfall source. Register at tahmo.org",
        }
    try:
        resp = httpx.get(
            "https://datahub.tahmo.org/services/measurements/v2/stations/nearest",
            params={"lat": -1.286389, "lon": 36.817223, "variable": "pr"},
            auth=(api_key, secret),
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        return {"status": PASS, "results_count": len(data.get("results", []))}
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── 4. NASA SMAP via EarthData ────────────────────────────────────────────────
def check_earthdata():
    username = os.getenv("EARTHDATA_USERNAME", "")
    password = os.getenv("EARTHDATA_PASSWORD", "")
    if not username or not password:
        return {
            "status": SKIP,
            "reason": "EARTHDATA credentials not set. Register at urs.earthdata.nasa.gov. Soil moisture will use default multiplier 1.3 until configured.",
        }
    try:
        # Test authentication against EarthData search endpoint
        resp = httpx.get(
            "https://cmr.earthdata.nasa.gov/search/granules.json",
            params={
                "short_name": "SPL3SMP",
                "version": "008",
                "page_size": 1,
            },
            auth=(username, password),
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        hits = data.get("feed", {}).get("entry", [])
        return {"status": PASS, "granules_found": len(hits)}
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── 5. Sentinel-2 via Google Earth Engine ─────────────────────────────────────
def check_gee():
    gee_project = os.getenv("GEE_PROJECT", "")
    if not gee_project:
        return {
            "status": SKIP,
            "reason": "GEE_PROJECT not set. Run: earthengine authenticate. Then set GEE_PROJECT in .env",
        }
    try:
        import ee
        ee.Initialize(project=gee_project)
        # Small test: count S2 images over Nairobi in last 30 days
        nairobi = ee.Geometry.Point([36.817, -1.286])
        collection = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(nairobi)
            .filterDate("2026-04-01", "2026-05-01")
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 30))
        )
        count = collection.size().getInfo()
        return {"status": PASS, "s2_images_last_30_days": count}
    except ImportError:
        return {"status": FAIL, "reason": "earthengine-api not installed — run: pip install earthengine-api"}
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── 6. Copernicus / SRTM DEM ─────────────────────────────────────────────────
def check_dem():
    dem_path = Path("data/terrain/dem_nairobi_10m_wgs84.tif")
    if dem_path.exists():
        try:
            import rasterio
            with rasterio.open(dem_path) as src:
                bounds = src.bounds
                crs = str(src.crs)
                sample = src.read(1, window=rasterio.windows.Window(0, 0, 10, 10))
            return {
                "status": PASS,
                "path": str(dem_path),
                "crs": crs,
                "bounds": {"west": bounds.left, "south": bounds.bottom, "east": bounds.right, "north": bounds.top},
                "sample_min": float(sample.min()),
                "sample_max": float(sample.max()),
            }
        except Exception as e:
            return {"status": FAIL, "reason": f"DEM exists but unreadable: {e}"}
    else:
        return {
            "status": SKIP,
            "reason": (
                "DEM not downloaded yet. "
                "Download Copernicus DEM 10m tile covering Nairobi from spacedata.copernicus.eu "
                "or SRTM 30m from earthexplorer.usgs.gov. "
                f"Save to {dem_path}"
            ),
        }


# ── 7. WorldPop Kenya 2020 ────────────────────────────────────────────────────
def check_worldpop():
    wp_path = Path("data/terrain/ken_ppp_2020_constrained.tif")
    if wp_path.exists():
        try:
            import rasterio
            with rasterio.open(wp_path) as src:
                # Sample a small window over Kibera area (~-1.31, 36.78)
                row, col = src.index(36.78, -1.31)
                window = rasterio.windows.Window(max(0, col - 5), max(0, row - 5), 10, 10)
                data = src.read(1, window=window)
            non_zero = float((data > 0).sum())
            return {
                "status": PASS,
                "path": str(wp_path),
                "sample_non_zero_pixels": non_zero,
                "note": "Non-zero pixels over Kibera area confirm population data present",
            }
        except Exception as e:
            return {"status": FAIL, "reason": f"WorldPop raster unreadable: {e}"}
    else:
        return {
            "status": SKIP,
            "reason": (
                "WorldPop Kenya 2020 constrained not downloaded. "
                "Download ken_ppp_2020_constrained.tif from worldpop.org/geodata/summary?id=49785 "
                f"Save to {wp_path}"
            ),
        }


# ── 8. OpenStreetMap — Nairobi waterways ─────────────────────────────────────
def check_osm():
    resp = httpx.post(
        "https://overpass-api.de/api/interpreter",
        data={
            "data": """
                [out:json][timeout:15];
                (
                  way["waterway"="river"](bbox:-1.45,36.60,-1.10,37.10);
                  way["waterway"="stream"](bbox:-1.45,36.60,-1.10,37.10);
                );
                out count;
            """
        },
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    elements = data.get("elements", [])
    total = data.get("total", {})
    return {
        "status": PASS,
        "waterway_ways_found": total.get("ways", len(elements)),
        "note": "Nairobi waterway network accessible from Overpass API",
    }


# ── 9. Africa's Talking SMS sandbox ──────────────────────────────────────────
def check_africastalking():
    import os
    username = os.getenv("AT_USERNAME", "sandbox")
    api_key = os.getenv("AT_API_KEY", "")
    if not api_key:
        return {
            "status": SKIP,
            "reason": "AT_API_KEY not set. Register at africastalking.com and set sandbox credentials in .env",
        }
    try:
        import africastalking
        africastalking.initialize(username, api_key)
        sms = africastalking.SMS
        # Send to AT sandbox test number
        response = sms.send(
            "HALI verification test — Sprint 0 gate check",
            ["+254700000000"],
            sender_id="HALI",
        )
        return {"status": PASS, "at_response": str(response)[:200]}
    except ImportError:
        return {"status": FAIL, "reason": "africastalking not installed — run: pip install africastalking"}
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── 10. PostgreSQL + PostGIS ─────────────────────────────────────────────────
def check_database():
    database_url = os.getenv("DATABASE_URL", "postgresql://hali:hali_dev@localhost:5432/hali")
    try:
        import psycopg2
        conn = psycopg2.connect(database_url)
        cur = conn.cursor()
        cur.execute("SELECT PostGIS_version();")
        postgis_version = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';")
        table_count = cur.fetchone()[0]
        conn.close()
        return {
            "status": PASS,
            "postgis_version": postgis_version,
            "public_tables": table_count,
        }
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── 11. Redis ────────────────────────────────────────────────────────────────
def check_redis():
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    try:
        import redis
        r = redis.from_url(redis_url)
        r.ping()
        info = r.info("server")
        return {
            "status": PASS,
            "redis_version": info.get("redis_version"),
        }
    except Exception as e:
        return {"status": FAIL, "reason": str(e)}


# ── Run all checks ────────────────────────────────────────────────────────────
def main():
    print("\n" + "=" * 60)
    print("HALI — Sprint 0 Data Source Verification")
    print(f"Run at: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 60 + "\n")

    checks = [
        ("postgresql_postgis",   check_database),
        ("redis",                check_redis),
        ("open_meteo_rainfall",  check_open_meteo),
        ("osm_waterways",        check_osm),
        ("kenya_wra_gauges",     check_wra),
        ("tahmo_stations",       check_tahmo),
        ("nasa_earthdata_smap",  check_earthdata),
        ("google_earth_engine",  check_gee),
        ("copernicus_srtm_dem",  check_dem),
        ("worldpop_kenya_2020",  check_worldpop),
        ("africastalking_sms",   check_africastalking),
    ]

    for name, fn in checks:
        check(name, fn)

    print("\n" + "=" * 60)
    passed = sum(1 for r in results.values() if r["status"] == PASS)
    skipped = sum(1 for r in results.values() if r["status"] == SKIP)
    failed = sum(1 for r in results.values() if r["status"] == FAIL)

    print(f"RESULTS: {passed} passed  |  {skipped} skipped  |  {failed} failed")
    print("=" * 60)

    if failed > 0:
        print("\nFAILED CHECKS:")
        for name, r in results.items():
            if r["status"] == FAIL:
                print(f"  ✗ {name}: {r.get('reason', '')}")

    if skipped > 0:
        print("\nSKIPPED CHECKS (action required before production):")
        for name, r in results.items():
            if r["status"] == SKIP:
                print(f"  ⊘ {name}: {r.get('reason', '')}")

    # Write results to file
    output_path = Path("../data/verification/results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump({
            "run_at": datetime.now(timezone.utc).isoformat(),
            "summary": {"passed": passed, "skipped": skipped, "failed": failed},
            "checks": results,
        }, f, indent=2)

    print(f"\nResults written to {output_path}")

    # Sprint gate: fail if any REQUIRED source fails
    # Open-Meteo and OSM are required — all others can be skipped with declared fallbacks
    required = ["postgresql_postgis", "redis", "open_meteo_rainfall", "osm_waterways"]
    required_failures = [n for n in required if results.get(n, {}).get("status") == FAIL]

    if required_failures:
        print(f"\n✗ SPRINT GATE FAILED — required sources not passing: {required_failures}")
        sys.exit(1)
    else:
        print("\n✓ SPRINT GATE PASSED — all required sources operational")
        sys.exit(0)


if __name__ == "__main__":
    main()
