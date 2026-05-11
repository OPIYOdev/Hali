"""
Unit Tests — Engine 1: Risk Classification

Tests threshold logic, boundary values, and composite score computation.
No external API calls or database connections in these tests.
Run: pytest backend/tests/unit/test_risk.py -v
"""

import pytest
from app.core.constants import RiskLevel
from app.services.engine1.river_gauge import classify_risk_level
from app.services.engine1.composite_risk import (
    compute_composite_risk,
    compute_rainfall_component,
    elevate_risk,
    RAINFALL_24H_THRESHOLDS,
)
from app.services.engine1.soil_moisture import compute_runoff_multiplier


# ── classify_risk_level ────────────────────────────────────────────────────────

class TestClassifyRiskLevel:
    def test_low_risk_below_threshold(self):
        assert classify_risk_level(0.50) == RiskLevel.LOW

    def test_low_risk_at_upper_boundary(self):
        assert classify_risk_level(0.699) == RiskLevel.LOW

    def test_medium_at_lower_boundary(self):
        assert classify_risk_level(0.70) == RiskLevel.MEDIUM

    def test_medium_within_range(self):
        assert classify_risk_level(0.77) == RiskLevel.MEDIUM

    def test_medium_at_upper_boundary(self):
        assert classify_risk_level(0.849) == RiskLevel.MEDIUM

    def test_high_at_lower_boundary(self):
        assert classify_risk_level(0.85) == RiskLevel.HIGH

    def test_high_within_range(self):
        assert classify_risk_level(0.90) == RiskLevel.HIGH

    def test_high_at_upper_boundary(self):
        assert classify_risk_level(0.949) == RiskLevel.HIGH

    def test_critical_at_lower_boundary(self):
        assert classify_risk_level(0.95) == RiskLevel.CRITICAL

    def test_critical_above_one(self):
        # Possible if stage exceeds bankfull (flooding occurring)
        assert classify_risk_level(1.20) == RiskLevel.CRITICAL

    def test_zero_ratio(self):
        assert classify_risk_level(0.0) == RiskLevel.LOW


# ── compute_runoff_multiplier ─────────────────────────────────────────────────

class TestRunoffMultiplier:
    def test_dry_soil(self):
        assert compute_runoff_multiplier(0.0) == 1.0

    def test_saturated_soil(self):
        assert compute_runoff_multiplier(1.0) == 1.8

    def test_mid_range(self):
        result = compute_runoff_multiplier(0.5)
        assert 1.3 < result < 1.5

    def test_clamp_above_one(self):
        # Sensor values can slightly exceed 1.0 — must be clamped
        assert compute_runoff_multiplier(1.1) == 1.8

    def test_clamp_below_zero(self):
        assert compute_runoff_multiplier(-0.1) == 1.0

    def test_multiplier_increases_with_moisture(self):
        results = [compute_runoff_multiplier(x) for x in [0.0, 0.25, 0.5, 0.75, 1.0]]
        assert results == sorted(results)


# ── compute_rainfall_component ────────────────────────────────────────────────

class TestRainfallComponent:
    def test_none_returns_low(self):
        assert compute_rainfall_component(None) == RiskLevel.LOW

    def test_zero_returns_low(self):
        assert compute_rainfall_component(0.0) == RiskLevel.LOW

    def test_light_rain_low(self):
        assert compute_rainfall_component(10.0) == RiskLevel.LOW

    def test_at_medium_threshold(self):
        assert compute_rainfall_component(20.0) == RiskLevel.MEDIUM

    def test_heavy_rain_high(self):
        assert compute_rainfall_component(65.0) == RiskLevel.HIGH

    def test_extreme_rain_critical(self):
        assert compute_rainfall_component(100.0) == RiskLevel.CRITICAL


# ── elevate_risk ──────────────────────────────────────────────────────────────

class TestElevateRisk:
    def test_elevate_low_to_medium(self):
        assert elevate_risk(RiskLevel.LOW, 1) == RiskLevel.MEDIUM

    def test_elevate_medium_to_high(self):
        assert elevate_risk(RiskLevel.MEDIUM, 1) == RiskLevel.HIGH

    def test_elevate_high_to_critical(self):
        assert elevate_risk(RiskLevel.HIGH, 1) == RiskLevel.CRITICAL

    def test_critical_stays_critical(self):
        # Should not go beyond CRITICAL
        assert elevate_risk(RiskLevel.CRITICAL, 1) == RiskLevel.CRITICAL

    def test_elevate_by_two(self):
        assert elevate_risk(RiskLevel.LOW, 2) == RiskLevel.HIGH

    def test_elevate_by_three_caps_at_critical(self):
        assert elevate_risk(RiskLevel.LOW, 3) == RiskLevel.CRITICAL


# ── compute_composite_risk ────────────────────────────────────────────────────

class TestCompositeRisk:
    def test_all_low_inputs(self):
        level, score, breakdown = compute_composite_risk(
            bank_fill_ratio=0.50,
            runoff_multiplier=1.0,
            mm_24h=5.0,
            dam_storage_pct=None,
        )
        assert level == RiskLevel.LOW
        assert score == 0.25

    def test_critical_bank_fill(self):
        level, score, breakdown = compute_composite_risk(
            bank_fill_ratio=0.97,
            runoff_multiplier=1.0,
            mm_24h=10.0,
            dam_storage_pct=None,
        )
        assert level == RiskLevel.CRITICAL
        assert score == 1.0

    def test_saturated_soil_elevates_medium_to_high(self):
        level, score, breakdown = compute_composite_risk(
            bank_fill_ratio=0.75,  # MEDIUM base
            runoff_multiplier=1.6,  # saturated — triggers elevation
            mm_24h=10.0,
            dam_storage_pct=None,
        )
        assert level == RiskLevel.HIGH
        assert breakdown["soil_elevated"] is True

    def test_high_dam_storage_elevates(self):
        level, score, breakdown = compute_composite_risk(
            bank_fill_ratio=0.75,  # MEDIUM base
            runoff_multiplier=1.0,  # no soil elevation
            mm_24h=10.0,
            dam_storage_pct=90.0,  # triggers dam elevation
        )
        assert level == RiskLevel.HIGH
        assert breakdown["dam_elevated"] is True

    def test_no_dam_data_no_elevation(self):
        level, score, breakdown = compute_composite_risk(
            bank_fill_ratio=0.75,
            runoff_multiplier=1.0,
            mm_24h=10.0,
            dam_storage_pct=None,
        )
        assert breakdown["dam_elevated"] is False

    def test_rainfall_elevates_above_bank_fill(self):
        level, score, breakdown = compute_composite_risk(
            bank_fill_ratio=0.50,  # LOW base
            runoff_multiplier=1.0,
            mm_24h=90.0,           # CRITICAL rainfall
            dam_storage_pct=None,
        )
        # Rainfall component is CRITICAL — should override LOW bank fill
        assert level == RiskLevel.CRITICAL

    def test_breakdown_contains_all_components(self):
        _, _, breakdown = compute_composite_risk(
            bank_fill_ratio=0.80,
            runoff_multiplier=1.3,
            mm_24h=40.0,
            dam_storage_pct=70.0,
        )
        required_keys = [
            "bank_fill_ratio", "bank_fill_risk_level",
            "rainfall_24h_mm", "rainfall_risk_level",
            "runoff_multiplier", "soil_elevated",
            "dam_storage_pct", "dam_elevated",
            "final_risk_level", "final_risk_score",
            "computed_at",
        ]
        for key in required_keys:
            assert key in breakdown, f"Missing key: {key}"
