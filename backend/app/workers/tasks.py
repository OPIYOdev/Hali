"""
Celery Task Definitions

Each task wraps a service function in a Celery task with retry logic.
All tasks are idempotent — safe to re-run if a previous run failed.
"""

from celery import shared_task
from app.core.logging import logger
from app.db.session import SessionLocal


@shared_task(
    name="app.workers.tasks.task_ingest_river_gauges",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    autoretry_for=(Exception,),
)
def task_ingest_river_gauges(self):
    """Fetch and store current gauge readings for all active stations."""
    from app.services.engine1.river_gauge import ingest_all_gauges
    db = SessionLocal()
    try:
        results = ingest_all_gauges(db)
        logger.info("Gauge ingest complete", records_written=len(results))
        return {"status": "ok", "records": len(results)}
    except Exception as e:
        logger.error("Gauge ingest failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_ingest_rainfall",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    autoretry_for=(Exception,),
)
def task_ingest_rainfall(self):
    """Fetch and store rainfall accumulation for all river segments."""
    from app.services.engine1.rainfall import ingest_rainfall_for_segment
    from app.models.models import RiverSegment
    db = SessionLocal()
    try:
        segments = db.query(RiverSegment).all()
        count = 0
        for segment in segments:
            result = ingest_rainfall_for_segment(db, segment)
            if result:
                count += 1
        logger.info("Rainfall ingest complete", segments_updated=count)
        return {"status": "ok", "segments": count}
    except Exception as e:
        logger.error("Rainfall ingest failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_update_composite_risk",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
)
def task_update_composite_risk(self):
    """Recompute composite risk score for all river segments."""
    from app.services.engine1.composite_risk import update_segment_risk
    from app.models.models import RiverSegment
    db = SessionLocal()
    try:
        segments = db.query(RiverSegment).all()
        updated = 0
        for segment in segments:
            result = update_segment_risk(db, segment)
            if result:
                updated += 1
        logger.info("Composite risk update complete", segments_updated=updated)
        return {"status": "ok", "segments": updated}
    except Exception as e:
        logger.error("Composite risk update failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_compute_crossing_statuses",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
)
def task_compute_crossing_statuses(self):
    """Compute and log current status for all crossing points."""
    from app.services.engine3.crossing_status import compute_all_crossing_statuses
    db = SessionLocal()
    try:
        results = compute_all_crossing_statuses(db)
        logger.info("Crossing status update complete", crossings_updated=len(results))
        return {"status": "ok", "crossings": len(results)}
    except Exception as e:
        logger.error("Crossing status update failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_dispatch_crossing_alerts",
    bind=True,
    max_retries=3,
    default_retry_delay=300,
    autoretry_for=(Exception,),
)
def task_dispatch_crossing_alerts(self):
    """Find newly at-risk crossings and dispatch alerts to registered recipients."""
    from app.services.engine3.crossing_status import get_crossings_needing_alerts
    from app.alerts.dispatch import dispatch_crossing_alert
    db = SessionLocal()
    try:
        crossings = get_crossings_needing_alerts(db)
        dispatched = 0
        for crossing in crossings:
            dispatch_crossing_alert(db, crossing, crossing.current_status)
            dispatched += 1
        logger.info("Alert dispatch complete", alerts_dispatched=dispatched)
        return {"status": "ok", "alerts_dispatched": dispatched}
    except Exception as e:
        logger.error("Alert dispatch failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_update_soil_moisture",
    bind=True,
    max_retries=2,
    default_retry_delay=3600,
    autoretry_for=(Exception,),
)
def task_update_soil_moisture(self):
    """Download latest SMAP tile and update soil moisture multipliers."""
    from app.services.engine1.soil_moisture import get_soil_moisture_multiplier
    from app.models.models import RiverSegment
    from sqlalchemy import text
    db = SessionLocal()
    try:
        segments = db.query(RiverSegment).filter(RiverSegment.catchment_boundary.isnot(None)).all()
        updated = 0
        for segment in segments:
            moisture, multiplier, basis = get_soil_moisture_multiplier(segment.catchment_boundary)
            db.execute(
                text("""
                    INSERT INTO soil_moisture_readings
                      (catchment_id, recorded_at, moisture_fraction, runoff_multiplier, source)
                    VALUES
                      (:cid, NOW(), :moisture, :multiplier, :source)
                """),
                {
                    "cid": segment.id,
                    "moisture": moisture,
                    "multiplier": multiplier,
                    "source": basis,
                },
            )
            updated += 1
        db.commit()
        logger.info("Soil moisture update complete", segments_updated=updated)
        return {"status": "ok", "segments": updated}
    except Exception as e:
        logger.error("Soil moisture update failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_update_priority_scores",
    bind=True,
    max_retries=2,
    default_retry_delay=3600,
)
def task_update_priority_scores(self):
    """Recompute infrastructure priority scores for all crossing points."""
    from app.services.engine3.priority_scoring import update_all_priority_scores
    db = SessionLocal()
    try:
        results = update_all_priority_scores(db)
        logger.info("Priority score update complete", crossings_scored=len(results))
        return {"status": "ok", "crossings": len(results)}
    except Exception as e:
        logger.error("Priority score update failed", error=str(e))
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.tasks.task_run_blockage_detection",
    bind=True,
    max_retries=1,
    default_retry_delay=3600,
)
def task_run_blockage_detection(self):
    """Run monthly Sentinel-2 blockage detection on all waterway segments."""
    from app.services.engine2.blockage_detection import (
        load_classifier, detect_blockages_on_segment
    )
    import osmnx as ox
    from app.core.config import get_settings
    db = SessionLocal()
    settings = get_settings()
    try:
        clf = load_classifier()
        if clf is None:
            return {"status": "skipped", "reason": "classifier_not_trained"}

        # Fetch Nairobi waterway network from OSM
        waterways = ox.features_from_place(
            "Nairobi, Kenya",
            tags={"waterway": ["river", "stream", "drain", "canal"]},
        )

        flagged = 0
        for idx, row in waterways.iterrows():
            if row.geometry is None:
                continue
            from shapely.geometry import mapping
            geojson = mapping(row.geometry)
            ref = str(idx[1]) if isinstance(idx, tuple) else str(idx)

            candidate = detect_blockages_on_segment(
                db=db,
                waterway_geojson=geojson,
                waterway_ref=ref,
                segment_id=None,
                classifier=clf,
            )
            if candidate:
                flagged += 1

        logger.info("Blockage detection complete", waterways_scanned=len(waterways), flagged=flagged)
        return {"status": "ok", "waterways_scanned": len(waterways), "flagged": flagged}
    except Exception as e:
        logger.error("Blockage detection failed", error=str(e))
        raise
    finally:
        db.close()
