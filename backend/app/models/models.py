from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Date, Text, ARRAY, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from geoalchemy2 import Geometry
from app.db.session import Base


class RiverGauge(Base):
    __tablename__ = "river_gauges"

    id = Column(Integer, primary_key=True)
    station_id = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False)
    river = Column(String, nullable=False)
    location = Column(Geometry("POINT", srid=4326))
    bankfull_stage_m = Column(Float, nullable=False)
    bankfull_source = Column(String, nullable=False)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class GaugeReading(Base):
    __tablename__ = "gauge_readings"

    id = Column(Integer, primary_key=True)
    station_id = Column(String, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    stage_m = Column(Float, nullable=False)
    bank_fill_ratio = Column(Float, nullable=False)
    risk_level = Column(String, nullable=False)
    source = Column(String, nullable=False)
    raw_payload = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class RiverSegment(Base):
    __tablename__ = "river_segments"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    river = Column(String, nullable=False)
    geometry = Column(Geometry("LINESTRING", srid=4326))
    upstream_station_id = Column(String)
    catchment_boundary = Column(Geometry("POLYGON", srid=4326))
    current_risk_level = Column(String)
    current_risk_score = Column(Float)
    last_updated = Column(DateTime(timezone=True))


class Settlement(Base):
    __tablename__ = "settlements"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    boundary = Column(Geometry("POLYGON", srid=4326), nullable=False)
    pop_estimate = Column(Integer)
    pop_source = Column(String, default="worldpop_2020_constrained")
    pop_date = Column(String, default="2020")
    river = Column(String)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class FloodEvent(Base):
    __tablename__ = "flood_events"

    id = Column(Integer, primary_key=True)
    triggered_at = Column(DateTime(timezone=True), nullable=False)
    closed_at = Column(DateTime(timezone=True))
    river = Column(String, nullable=False)
    segment_id = Column(Integer)
    burst_risk_location = Column(Geometry("POINT", srid=4326))
    inundation_extent = Column(Geometry("MULTIPOLYGON", srid=4326))
    affected_settlement_ids = Column(ARRAY(Integer))
    estimated_population_in_path = Column(Integer)
    pop_estimate_basis = Column(String, default="worldpop_2020_100m_grid")
    time_window_low_h = Column(Float)
    time_window_high_h = Column(Float)
    time_window_basis = Column(String, default="mannings_equation_srtm_slope")
    wse_m = Column(Float)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BlockageCandidate(Base):
    __tablename__ = "blockage_candidates"

    id = Column(Integer, primary_key=True)
    location = Column(Geometry("POINT", srid=4326), nullable=False)
    waterway_ref = Column(String)
    segment_id = Column(Integer)
    detected_at = Column(DateTime(timezone=True), nullable=False)
    confidence_score = Column(Float, nullable=False)
    sentinel2_date = Column(Date)
    status = Column(String, default="unverified")
    verified_at = Column(DateTime(timezone=True))
    verified_by = Column(String)
    verification_notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class CrossingPoint(Base):
    __tablename__ = "crossing_points"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    location = Column(Geometry("POINT", srid=4326), nullable=False)
    river = Column(String, nullable=False)
    segment_id = Column(Integer)
    structure_type = Column(String, nullable=False)
    osm_id = Column(String)
    river_width_min_m = Column(Float)
    river_width_max_m = Column(Float)
    bank_elev_a_m = Column(Float)
    bank_elev_b_m = Column(Float)
    pop_500m_est = Column(Integer)
    pop_500m_basis = Column(String, default="worldpop_2020_100m_grid")
    dist_to_nearest_alt_m = Column(Float)
    nearest_alt_crossing_id = Column(Integer)
    mapped_destinations = Column(JSONB)
    priority_score = Column(Float)
    structure_recommendation = Column(String)
    current_status = Column(String)
    status_last_updated = Column(DateTime(timezone=True))
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CrossingStatusLog(Base):
    __tablename__ = "crossing_status_log"

    id = Column(Integer, primary_key=True)
    crossing_id = Column(Integer, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False)
    water_depth_est_m = Column(Float)
    data_basis = Column(String, nullable=False)
    river_risk_level = Column(String)
    bank_fill_ratio = Column(Float)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class CrossingIncident(Base):
    __tablename__ = "crossing_incidents"

    id = Column(Integer, primary_key=True)
    crossing_id = Column(Integer, nullable=False)
    incident_date = Column(Date, nullable=False)
    severity = Column(String, nullable=False)
    fatality_count = Column(Integer, default=0)
    source = Column(String, nullable=False)
    source_url = Column(String)
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AlertRegistration(Base):
    __tablename__ = "alert_registrations"

    id = Column(Integer, primary_key=True)
    phone_number = Column(String, nullable=False)
    channel = Column(String, default="sms")
    crossing_ids = Column(ARRAY(Integer), nullable=False)
    active = Column(Boolean, default=True)
    registered_at = Column(DateTime(timezone=True), server_default=func.now())
    last_alerted_at = Column(DateTime(timezone=True))


class DecisionLog(Base):
    __tablename__ = "decision_log"

    id = Column(Integer, primary_key=True)
    event_id = Column(Integer)
    action_taken = Column(String, nullable=False)
    action_type = Column(String)
    crossing_id = Column(Integer)
    taken_at = Column(DateTime(timezone=True), server_default=func.now())
    taken_by = Column(String)
    outcome = Column(Text)
    notes = Column(Text)
