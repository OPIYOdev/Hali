from enum import Enum


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class CrossingStatus(str, Enum):
    SAFE = "safe"
    CAUTION = "caution"
    DO_NOT_CROSS = "do_not_cross"
    DESTROYED = "destroyed"


class StructureType(str, Enum):
    BRIDGE = "bridge"
    FOOTBRIDGE = "footbridge"
    FORD = "ford"
    INFORMAL = "informal"
    NONE = "none"


class StructureRecommendation(str, Enum):
    CULVERT = "culvert"
    FOOTBRIDGE_SINGLE_SPAN = "footbridge_single_span"
    VEHICULAR_LIGHT = "vehicular_light"
    VEHICULAR_SINGLE_SPAN = "vehicular_single_span"
    VEHICULAR_MULTI_SPAN = "vehicular_multi_span"
    REFER_TO_ENGINEER = "refer_to_engineer"


class IncidentSeverity(str, Enum):
    FATALITY = "fatality"
    INJURY = "injury"
    NEAR_MISS = "near_miss"


# ── Risk threshold constants (derived from WRA/GRDC historical data) ──────────
BANK_FILL_THRESHOLDS = {
    RiskLevel.LOW: (0.0, 0.70),
    RiskLevel.MEDIUM: (0.70, 0.85),
    RiskLevel.HIGH: (0.85, 0.95),
    RiskLevel.CRITICAL: (0.95, float("inf")),
}

# Manning's roughness coefficient for natural channels in Nairobi
# Source: Open channel hydraulics literature for tropical urban streams
MANNINGS_N_NATURAL = 0.035

# Soil moisture runoff multiplier range
# Source: Infiltration research for clay-dominant East African soils
RUNOFF_MULTIPLIER_DRY = 1.0
RUNOFF_MULTIPLIER_SATURATED = 1.8

# Crossing status thresholds (fraction of bank height)
CROSSING_CAUTION_THRESHOLD = 0.30
CROSSING_DO_NOT_CROSS_THRESHOLD = 0.60

# NDVI path proxy threshold for informal crossing detection
NDVI_PATH_THRESHOLD = 0.10

# Blockage detection confidence threshold
BLOCKAGE_CONFIDENCE_THRESHOLD = 0.75

# Priority score weights (provisional — see docs/assumptions/priority_weights.md)
PRIORITY_WEIGHTS = {
    "demand": 0.35,
    "closure_frequency": 0.25,
    "incident_severity": 0.20,
    "structure_adequacy": 0.20,
}

INCIDENT_SEVERITY_WEIGHTS = {
    IncidentSeverity.FATALITY: 10,
    IncidentSeverity.INJURY: 5,
    IncidentSeverity.NEAR_MISS: 2,
}

STRUCTURE_ADEQUACY_SCORES = {
    StructureType.NONE: 100,
    StructureType.INFORMAL: 80,
    StructureType.FORD: 60,
    StructureType.FOOTBRIDGE: 30,
    StructureType.BRIDGE: 0,
}
