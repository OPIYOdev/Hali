"""
Unit Tests — Engine 3: Crossing Status and Priority Scoring

No external API calls or database connections.
Run: pytest backend/tests/unit/test_crossings.py -v
"""

import pytest
from app.core.constants import CrossingStatus, RiskLevel
from app.services.engine3.crossing_status import (
    classify_crossing_status,
    estimate_water_depth_at_crossing,
    build_data_basis_string,
)
from app.services.engine3.priority_scoring import (
    compute_demand_score,
    compute_structure_adequacy_score,
    recommend_structure_type,
)


# ── classify_crossing_status ──────────────────────────────────────────────────

class TestClassifyCrossingStatus:
    def test_safe_when_dry(self):
        assert classify_crossing_status(0.10, "LOW") == CrossingStatus.SAFE

    def test_safe_at_upper_boundary(self):
        assert classify_crossing_status(0.29, "LOW") == CrossingStatus.SAFE

    def test_caution_at_lower_boundary(self):
        assert classify_crossing_status(0.30, "LOW") == CrossingStatus.CAUTION

    def test_caution_within_range(self):
        assert classify_crossing_status(0.45, "LOW") == CrossingStatus.CAUTION

    def test_do_not_cross_at_boundary(self):
        assert classify_crossing_status(0.60, "LOW") == CrossingStatus.DO_NOT_CROSS

    def test_do_not_cross_above_threshold(self):
        assert classify_crossing_status(0.85, "MEDIUM") == CrossingStatus.DO_NOT_CROSS

    def test_critical_river_overrides_low_depth(self):
        # Even if depth is low, CRITICAL river risk → do not cross
        assert classify_crossing_status(0.10, "CRITICAL") == CrossingStatus.DO_NOT_CROSS

    def test_high_river_risk_triggers_caution(self):
        assert classify_crossing_status(0.10, "HIGH") == CrossingStatus.CAUTION

    def test_no_data_returns_caution(self):
        # Safer default than SAFE when no data
        assert classify_crossing_status(None, None) == CrossingStatus.CAUTION

    def test_no_depth_low_risk_returns_safe(self):
        assert classify_crossing_status(None, "LOW") == CrossingStatus.SAFE

    def test_no_depth_high_risk_returns_caution(self):
        assert classify_crossing_status(None, "HIGH") == CrossingStatus.CAUTION


# ── estimate_water_depth_at_crossing ─────────────────────────────────────────

class TestEstimateWaterDepth:
    def test_returns_none_when_no_ratio(self):
        result = estimate_water_depth_at_crossing(None, 5.0, 4.5)
        assert result is None

    def test_uses_bank_fill_as_proxy_when_no_elevation(self):
        result = estimate_water_depth_at_crossing(0.75, None, None)
        assert result == 0.75

    def test_returns_bank_fill_ratio_with_elevation(self):
        # Current implementation returns bank_fill_ratio directly
        # elevation data informs future hydraulic model
        result = estimate_water_depth_at_crossing(0.80, 5.2, 4.8)
        assert result == 0.80

    def test_rounds_to_four_decimal_places(self):
        result = estimate_water_depth_at_crossing(0.733333, None, None)
        assert result == round(0.733333, 4)


# ── build_data_basis_string ───────────────────────────────────────────────────

class TestDataBasisString:
    def test_contains_risk_level(self):
        basis = build_data_basis_string("HIGH", 0.88, 0.88)
        assert "river_risk=HIGH" in basis

    def test_contains_bank_fill(self):
        basis = build_data_basis_string("MEDIUM", 0.75, 0.75)
        assert "bank_fill_ratio=0.750" in basis

    def test_unavailable_when_no_risk(self):
        basis = build_data_basis_string(None, None, None)
        assert "river_risk=unavailable" in basis

    def test_default_warning_when_no_data(self):
        basis = build_data_basis_string(None, None, None, using_default=True)
        assert "WARNING:no_direct_measurement_available" in basis

    def test_always_includes_source_labels(self):
        basis = build_data_basis_string("LOW", 0.50, 0.50)
        assert "engine1_gauge_data" in basis
        assert "engine2_flow_model_estimate" in basis


# ── compute_demand_score ──────────────────────────────────────────────────────

class TestComputeDemandScore:
    def test_zero_population_returns_zero(self):
        assert compute_demand_score(0, 500) == 0.0

    def test_none_population_returns_zero(self):
        assert compute_demand_score(None, 500) == 0.0

    def test_high_population_far_alt_scores_high(self):
        # 20,000 people, 5km to nearest alternative — maximum isolation
        score = compute_demand_score(20000, 5000)
        assert score > 50

    def test_low_population_nearby_alt_scores_low(self):
        # 100 people, 100m to nearest alternative — minimal demand
        score = compute_demand_score(100, 100)
        assert score < 5

    def test_score_caps_at_100(self):
        # Extreme values should not exceed 100
        score = compute_demand_score(1000000, 10000000)
        assert score <= 100.0

    def test_none_distance_uses_default(self):
        # Should not raise — uses 500m default
        score = compute_demand_score(5000, None)
        assert score >= 0

    def test_higher_isolation_increases_score(self):
        score_near = compute_demand_score(10000, 200)
        score_far = compute_demand_score(10000, 2000)
        assert score_far > score_near


# ── compute_structure_adequacy_score ─────────────────────────────────────────

class TestStructureAdequacyScore:
    def test_none_structure_scores_highest(self):
        assert compute_structure_adequacy_score("none") == 100

    def test_informal_scores_second(self):
        assert compute_structure_adequacy_score("informal") == 80

    def test_ford_scores_mid(self):
        assert compute_structure_adequacy_score("ford") == 60

    def test_footbridge_scores_lower(self):
        assert compute_structure_adequacy_score("footbridge") == 30

    def test_bridge_scores_zero(self):
        assert compute_structure_adequacy_score("bridge") == 0

    def test_unknown_type_returns_midrange(self):
        score = compute_structure_adequacy_score("unknown_type")
        assert score == 50.0


# ── recommend_structure_type ──────────────────────────────────────────────────

class TestRecommendStructureType:
    def test_narrow_river_gets_culvert(self):
        rec = recommend_structure_type(river_width_max_m=2.0, demand_score=80)
        assert rec == "culvert"

    def test_medium_low_demand_gets_footbridge(self):
        rec = recommend_structure_type(river_width_max_m=6.0, demand_score=30)
        assert rec == "footbridge_single_span"

    def test_medium_high_demand_gets_light_vehicular(self):
        rec = recommend_structure_type(river_width_max_m=6.0, demand_score=70)
        assert rec == "vehicular_light"

    def test_wide_river_gets_single_span_vehicular(self):
        rec = recommend_structure_type(river_width_max_m=12.0, demand_score=50)
        assert rec == "vehicular_single_span"

    def test_very_wide_river_refers_to_engineer(self):
        rec = recommend_structure_type(river_width_max_m=20.0, demand_score=50)
        assert rec == "refer_to_engineer"

    def test_none_width_uses_default(self):
        # Should not raise
        rec = recommend_structure_type(river_width_max_m=None, demand_score=50)
        assert rec is not None
