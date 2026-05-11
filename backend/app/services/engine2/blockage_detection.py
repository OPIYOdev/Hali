"""
Engine 2 — Waterway Blockage Detection

Identifies probable obstructions on mapped waterways using
Sentinel-2 satellite imagery and a trained Random Forest classifier.

Method:
  1. Extract OSM waterway network as linestring geometries
  2. Buffer each waterway segment by 5m each side
  3. Classify Sentinel-2 imagery within buffers using per-pixel features:
       NDVI = (B8-B4)/(B8+B4)   — vegetation index
       NDWI = (B3-B8)/(B3+B8)   — water index
       B4  = Red reflectance     — bare surface proxy
       B11 = SWIR reflectance    — built surface proxy
  4. Flag buffer zones where built surface classification exceeds threshold
  5. Write candidates for ground verification

DECLARED LIMITATION:
  The classifier outputs a probability score. The system displays:
  'Probable blockage — field verification required.'
  It NEVER states a blockage is confirmed.
  Confidence threshold: 0.75 (declared in constants.py)
  Training set: ~80 labelled patches (small — uncertainty is high for
  ambiguous cases, which is correct behaviour).
  Accuracy documented in docs/model_cards/blockage_rf_v1.md
"""

import numpy as np
import joblib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Optional
import ee  # Google Earth Engine Python API
from shapely.geometry import Point
from sqlalchemy.orm import Session

from app.core.constants import BLOCKAGE_CONFIDENCE_THRESHOLD
from app.core.logging import logger
from app.models.models import BlockageCandidate

MODEL_PATH = Path("data/training/blockage_rf_v1.pkl")
TRAINING_LABELS_PATH = Path("data/training/labels.csv")
TERRAIN_DIR = Path("data/terrain")


def initialize_gee(project: str):
    """Initialize Google Earth Engine. Run once per session."""
    try:
        ee.Initialize(project=project)
        logger.info("GEE initialized", project=project)
    except Exception as e:
        logger.error("GEE initialization failed", error=str(e))
        raise


def extract_s2_features_for_waterway_buffer(
    waterway_geojson: dict,
    buffer_m: float = 5.0,
    days_back: int = 30,
) -> Optional[np.ndarray]:
    """
    Extract Sentinel-2 spectral features within a waterway buffer zone.

    Uses least-cloudy image in last `days_back` days.
    Cloud masking applied using QA60 band.

    Returns numpy array of shape (n_pixels, 4) with features:
      [NDVI, NDWI, B4_red, B11_swir]
    or None if extraction fails.
    """
    try:
        geom = ee.Geometry(waterway_geojson)
        buffered = geom.buffer(buffer_m)

        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=days_back)

        collection = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(buffered)
            .filterDate(start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"))
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 20))
            .sort("CLOUDY_PIXEL_PERCENTAGE")
        )

        if collection.size().getInfo() == 0:
            logger.warning("No Sentinel-2 images found for waterway buffer")
            return None

        image = collection.first()

        # Cloud mask using QA60 band
        def mask_clouds(img):
            qa = img.select("QA60")
            cloud_bit = 1 << 10
            cirrus_bit = 1 << 11
            mask = qa.bitwiseAnd(cloud_bit).eq(0).And(qa.bitwiseAnd(cirrus_bit).eq(0))
            return img.updateMask(mask).divide(10000)

        image = mask_clouds(image)

        b4 = image.select("B4")   # Red
        b3 = image.select("B3")   # Green
        b8 = image.select("B8")   # NIR
        b11 = image.select("B11") # SWIR

        ndvi = b8.subtract(b4).divide(b8.add(b4)).rename("NDVI")
        ndwi = b3.subtract(b8).divide(b3.add(b8)).rename("NDWI")

        feature_img = ee.Image.cat([ndvi, ndwi, b4.rename("B4"), b11.rename("B11")])

        sample = feature_img.sample(
            region=buffered,
            scale=10,
            numPixels=200,
            geometries=False,
        )

        features = sample.getInfo()
        if not features or not features.get("features"):
            return None

        rows = []
        for f in features["features"]:
            props = f["properties"]
            ndvi_val = props.get("NDVI", np.nan)
            ndwi_val = props.get("NDWI", np.nan)
            b4_val = props.get("B4", np.nan)
            b11_val = props.get("B11", np.nan)
            rows.append([ndvi_val, ndwi_val, b4_val, b11_val])

        return np.array(rows, dtype=np.float32)

    except Exception as e:
        logger.error("Sentinel-2 feature extraction failed", error=str(e))
        return None


def load_classifier() -> Optional[object]:
    """Load trained Random Forest classifier from disk."""
    if not MODEL_PATH.exists():
        logger.warning(
            "Blockage classifier model not found — train model first",
            path=str(MODEL_PATH),
        )
        return None
    return joblib.load(MODEL_PATH)


def classify_blockage_probability(features: np.ndarray, classifier) -> float:
    """
    Run classifier on feature array, return mean probability of blockage class.
    Handles NaN values by dropping those pixels before scoring.
    """
    valid_mask = ~np.any(np.isnan(features), axis=1)
    valid_features = features[valid_mask]

    if len(valid_features) == 0:
        return 0.0

    probs = classifier.predict_proba(valid_features)[:, 1]  # probability of class 1 (blockage)
    return float(np.mean(probs))


def detect_blockages_on_segment(
    db: Session,
    waterway_geojson: dict,
    waterway_ref: str,
    segment_id: int,
    classifier,
) -> Optional[BlockageCandidate]:
    """
    Run blockage detection for one waterway segment.
    Writes to blockage_candidates if confidence exceeds threshold.
    Returns candidate record, or None if below threshold.
    """
    features = extract_s2_features_for_waterway_buffer(waterway_geojson)

    if features is None:
        return None

    confidence = classify_blockage_probability(features, classifier)

    logger.info(
        "Blockage classification complete",
        waterway_ref=waterway_ref,
        confidence=round(confidence, 3),
        threshold=BLOCKAGE_CONFIDENCE_THRESHOLD,
        flagged=confidence >= BLOCKAGE_CONFIDENCE_THRESHOLD,
    )

    if confidence < BLOCKAGE_CONFIDENCE_THRESHOLD:
        return None

    # Compute centroid of waterway geometry for location storage
    from shapely.geometry import shape
    geom = shape(waterway_geojson)
    centroid = geom.centroid

    from geoalchemy2.shape import from_shape
    location_geom = from_shape(Point(centroid.x, centroid.y), srid=4326)

    candidate = BlockageCandidate(
        location=location_geom,
        waterway_ref=waterway_ref,
        segment_id=segment_id,
        detected_at=datetime.now(timezone.utc),
        confidence_score=round(confidence, 4),
        sentinel2_date=datetime.now(timezone.utc).date(),
        status="unverified",
    )

    db.add(candidate)
    db.commit()
    db.refresh(candidate)

    return candidate


def train_classifier(X_path: Path, y_path: Path, output_path: Path = MODEL_PATH):
    """
    Train Random Forest classifier on labelled Sentinel-2 patches.
    Saves model to disk and prints cross-validation accuracy.

    Training data preparation:
      X_path: numpy array of shape (n_samples, 4) — [NDVI, NDWI, B4, B11]
      y_path: numpy array of shape (n_samples,) — 0=clear, 1=blockage

    Minimum recommended: 30 positive (blockage) + 50 negative (clear) samples.
    Cross-validation accuracy and confusion matrix written to
    docs/model_cards/blockage_rf_v1.md on completion.
    """
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import cross_val_score
    from sklearn.metrics import confusion_matrix
    import numpy as np

    X = np.load(X_path)
    y = np.load(y_path)

    # Drop NaN rows
    valid = ~np.any(np.isnan(X), axis=1)
    X, y = X[valid], y[valid]

    clf = RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")

    cv_scores = cross_val_score(clf, X, y, cv=5, scoring="accuracy")
    logger.info(
        "Cross-validation accuracy",
        mean=round(cv_scores.mean(), 3),
        std=round(cv_scores.std(), 3),
        scores=cv_scores.tolist(),
    )

    clf.fit(X, y)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(clf, output_path)
    logger.info("Classifier saved", path=str(output_path))

    # Write model card
    model_card_path = Path("docs/model_cards/blockage_rf_v1.md")
    model_card_path.parent.mkdir(parents=True, exist_ok=True)
    with open(model_card_path, "w") as f:
        f.write(f"# Blockage Detection Model — Random Forest v1\n\n")
        f.write(f"Trained: {datetime.now(timezone.utc).isoformat()}\n")
        f.write(f"Samples: {len(X)} total ({int(y.sum())} positive, {int((1-y).sum())} negative)\n")
        f.write(f"Features: NDVI, NDWI, B4_red, B11_swir (Sentinel-2 SR)\n")
        f.write(f"CV Accuracy (5-fold): {cv_scores.mean():.3f} ± {cv_scores.std():.3f}\n")
        f.write(f"Confidence threshold in production: {BLOCKAGE_CONFIDENCE_THRESHOLD}\n\n")
        f.write(f"## Declared Limitations\n")
        f.write(f"- Small training set ({len(X)} samples) — uncertainty is high for ambiguous cases\n")
        f.write(f"- Classifier flags PROBABLE candidates for field verification only\n")
        f.write(f"- System never confirms a blockage autonomously\n")

    return clf
