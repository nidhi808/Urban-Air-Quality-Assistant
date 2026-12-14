"""Pydantic schemas for air quality data, household profiles, action plans, and RAG."""

from __future__ import annotations

import math
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


TRANSPORT_ACTION_IDS = frozenset({"metro_transit_swap", "carpool_commute", "walk_short_trip"})
NO_IDLING_ACTION_ID = "no_vehicle_idling"
EXPOSURE_ONLY_ACTION_IDS = frozenset(
    {
        "shift_outdoor_window",
        "wet_cleaning_stop_incense",
        "n95_commute_mask",
        "diy_box_fan_filter",
        "induction_cooking_upgrade",
        "certified_hepa_monitor",
    }
)
SUPPORTED_ACTION_IDS = TRANSPORT_ACTION_IDS | {NO_IDLING_ACTION_ID} | EXPOSURE_ONLY_ACTION_IDS
VALID_TRANSPORT_MODES = frozenset(
    {"petrol_car", "diesel_car", "two_wheeler", "auto_rickshaw", "bus", "metro", "train", "walk", "cycle"}
)
VALID_IDLING_MODES = frozenset({"petrol_car", "diesel_car", "two_wheeler", "auto_rickshaw", "bus"})


class FreshnessStatus(str, Enum):
    LIVE = "live"
    DELAYED = "delayed"
    FORECAST = "forecast"
    UNAVAILABLE = "unavailable"


class DataSourceTier(str, Enum):
    GROUND_STATION = "ground_station"
    CAMS_MODEL = "cams_model"
    UNAVAILABLE = "unavailable"


class BudgetTier(str, Enum):
    FREE = "free"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FamilyRole(str, Enum):
    SCHOOL_CHILD = "school_child"
    COMMUTING_ADULT = "commuting_adult"
    WFH_ADULT = "wfh_adult"
    SENIOR = "senior"
    SENSITIVE_RESPIRATORY = "sensitive_respiratory"


class PollutantSet(BaseModel):
    pm25: Optional[float] = Field(None, description="PM2.5 in ug/m3")
    pm10: Optional[float] = Field(None, description="PM10 in ug/m3")
    no2: Optional[float] = Field(None, description="NO2 in ug/m3")
    so2: Optional[float] = Field(None, description="SO2 in ug/m3")
    co: Optional[float] = Field(None, description="CO in mg/m3")
    o3: Optional[float] = Field(None, description="O3 in ug/m3")
    nh3: Optional[float] = Field(None, description="NH3 in ug/m3")
    spot_pm25: Optional[float] = Field(None, description="Latest 15m/1h spot PM2.5 in ug/m3")
    spot_pm10: Optional[float] = Field(None, description="Latest 15m/1h spot PM10 in ug/m3")
    averaging_windows: Dict[str, str] = Field(
        default_factory=dict,
        description="Averaging window per pollutant ('24h_avg', '8h_avg', 'spot', 'insufficient_window', 'unverified_unit', '1h_model')",
    )
    pollutant_provenance: Dict[str, Dict[str, Any]] = Field(
        default_factory=dict,
        description="Raw/converted units, timestamps, sample counts, and data-quality status per pollutant",
    )


class WeatherSnapshot(BaseModel):
    temperature_c: Optional[float] = None
    relative_humidity_pct: Optional[float] = None
    wind_speed_kmh: Optional[float] = None
    wind_direction_deg: Optional[float] = None
    precipitation_mm: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    surface_pressure_hpa: Optional[float] = None
    inversion_risk: str = "moderate"
    timestamp_ist: Optional[str] = None


class StationMetadata(BaseModel):
    station_id: Optional[str] = None
    station_name: str
    provider: str
    distance_km: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class NearbyStationSummary(BaseModel):
    station_name: str
    provider: str
    distance_km: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    pm25: Optional[float] = None
    naqi: Optional[int] = None
    naqi_category: str = "Unavailable"
    freshness: FreshnessStatus = FreshnessStatus.UNAVAILABLE


class HourlyForecastPoint(BaseModel):
    timestamp_ist: str
    hour_label: str
    pm25: Optional[float] = None
    pm10: Optional[float] = None
    no2: Optional[float] = None
    naqi_estimate: Optional[int] = None
    naqi_category: Optional[str] = None
    temperature_c: Optional[float] = None
    relative_humidity_pct: Optional[float] = None
    wind_speed_kmh: Optional[float] = None
    surface_pressure_hpa: Optional[float] = None
    precipitation_mm: Optional[float] = None
    source: str = "open_meteo_cams"


class MLForecastSummary(BaseModel):
    horizon_1h_pm25: Optional[float] = None
    horizon_6h_pm25: Optional[float] = None
    horizon_24h_pm25: Optional[float] = None
    horizon_1h_category: Optional[str] = None
    horizon_6h_category: Optional[str] = None
    horizon_24h_category: Optional[str] = None
    cams_current_pm25: Optional[float] = Field(
        None,
        description="Current-hour Open-Meteo CAMS gridded baseline PM2.5 used as model anchor",
    )
    model_name: str = "xgboost_cams_v2"
    confidence_note: str = "Estimated from multi-year CAMS/ERA5 causal features and meteorology; not a ground measurement."
    forecast_timestamp_ist: Optional[str] = None
    data_provenance: Optional[str] = None
    validation_summary: Optional[Dict[str, object]] = None


class AirQualityOverview(BaseModel):
    city_id: str
    city_name: str
    state: str
    country: str = "India"
    latitude: Optional[float] = Field(None, description="Selected location latitude")
    longitude: Optional[float] = Field(None, description="Selected location longitude")
    district: Optional[str] = None
    taluka: Optional[str] = None
    area: Optional[str] = None
    pincode: Optional[str] = None
    source_tier: DataSourceTier
    freshness: FreshnessStatus
    is_ground_measured: bool
    last_measured_ist: Optional[str] = None
    age_minutes: Optional[int] = None
    station: StationMetadata
    nearby_stations: List[NearbyStationSummary] = Field(default_factory=list)
    naqi: Optional[int] = None
    naqi_category: str = "Unavailable"
    naqi_basis: str = Field(
        "official_cpcb",
        description="'official_cpcb', 'cams_model_estimate', 'partial_estimate', or 'unavailable'",
    )
    prominent_pollutant: Optional[str] = None
    indicative_naqi: Optional[int] = Field(
        None,
        description="Non-official indicative sub-index from available spot/partial readings when official CPCB NAQI is unavailable",
    )
    indicative_category: Optional[str] = None
    indicative_prominent: Optional[str] = None
    who_pm25_ratio: Optional[float] = None
    naqi_validity_note: str
    pollutants: PollutantSet
    weather: WeatherSnapshot
    hourly_forecast: List[HourlyForecastPoint] = Field(default_factory=list)
    ml_forecast: MLForecastSummary
    validation_flags: List[str] = Field(default_factory=list)
    alerts: List[str] = Field(default_factory=list)


class FamilyMemberInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field("Family Member", min_length=1, max_length=80)
    role: FamilyRole
    commute_mode: str = Field("none", min_length=1, max_length=32)  # car, two_wheeler, bus, metro, train, walk, none
    commute_minutes_one_way: int = Field(0, ge=0, le=360)
    preferred_outdoor_hour: int = Field(7, ge=0, le=23)  # 0-23
    outdoor_duration_minutes: int = Field(45, ge=0, le=600)
    outdoor_intensity: str = Field("moderate", min_length=1, max_length=32)  # rest, light, moderate, vigorous
    mask_type: str = Field("none", min_length=1, max_length=32)  # none, surgical, n95


class HouseholdProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str = Field("default_mumbai_family", min_length=1, max_length=64)
    city_id: str = Field("mumbai", min_length=1, max_length=64)
    household_size: int = Field(4, ge=1, le=20)
    cooking_fuel: Literal["lpg", "electric_induction", "biomass", "mixed"] = "lpg"
    has_kitchen_exhaust: bool = False
    burns_incense_or_coils: bool = True
    has_air_purifier: bool = False
    purifier_cadr_m3h: float = Field(0.0, ge=0.0, le=2000.0, allow_inf_nan=False)
    road_proximity: Literal["quiet_residential", "moderate_street", "main_road"] = "main_road"
    window_type: Literal["openable", "limited", "sealed_ac"] = "openable"
    budget_tier: BudgetTier = BudgetTier.LOW
    members: List[FamilyMemberInput] = Field(default_factory=list, max_length=20)


class IndoorAssessment(BaseModel):
    estimated_indoor_pm25: float = Field(
        ...,
        description=(
            "Legacy headline indoor PM2.5 (ug/m3): reflects measured_indoor_pm25_ug_m3 when a physical "
            "sensor is linked, otherwise predicted_indoor_pm25_ug_m3. Prefer predicted_indoor_pm25_ug_m3 "
            "as the authoritative modeled scenario forecast."
        ),
    )
    measured_indoor_pm25_ug_m3: Optional[float] = Field(
        None, description="Current physical indoor sensor observation in ug/m3 (None when unlinked)."
    )
    predicted_indoor_pm25_ug_m3: Optional[float] = Field(
        None, description="Authoritative modeled ODE concentration after scenario duration in ug/m3."
    )
    indoor_risk_category: str
    is_sensor_measured: bool = False
    sensor_note: str
    dominant_sources: List[str]
    window_guidance: str
    best_ventilation_windows: List[str]
    recommendations: List[Dict[str, str]]
    physics_breakdown: Optional[Dict[str, object]] = None


class ExposureSlot(BaseModel):
    time_label: str
    activity: str
    environment: str
    pm25_used: Optional[float] = None
    duration_hours: float
    relative_exposure: Optional[float] = None
    pm25_source: Optional[str] = None
    pm25_basis_note: Optional[str] = None


class MemberRoutinePlan(BaseModel):
    member_name: str
    role: str
    baseline_exposure: Optional[float] = None
    adjusted_exposure: Optional[float] = None
    estimated_reduction_pct: Optional[float] = None
    headline: str
    recommendations: List[str]
    schedule_slots: List[ExposureSlot]
    data_availability_note: Optional[str] = None


class SustainableActionItem(BaseModel):
    action_id: str
    title: str
    description: str
    budget_tier: BudgetTier
    goal_type: str  # exposure, emission, both
    estimated_co2e_kg_per_week: Optional[float] = None
    estimated_exposure_reduction_note: str
    how_calculated: str


class CleanAirActionPlan(BaseModel):
    city_id: str
    city_name: str
    naqi: Optional[int]
    naqi_category: str
    freshness: FreshnessStatus
    indoor_assessment: IndoorAssessment
    member_plans: List[MemberRoutinePlan]
    top_priority_actions: List[SustainableActionItem]
    sustainable_catalog: List[SustainableActionItem]
    scientific_note: str
    routine_methodology_note: Optional[str] = None


def _validate_finite_float(val: Optional[float], name: str) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, bool):
        raise ValueError(f"{name} must be a numeric float, not boolean.")
    v = float(val)
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite (got {val}).")
    return v


class RoutePollutionSampleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pm25: Optional[float] = Field(None, ge=0.0, le=2000.0, allow_inf_nan=False)
    duration_minutes: Optional[float] = Field(None, gt=0.0, le=1440.0, allow_inf_nan=False)
    distance_km: Optional[float] = Field(None, ge=0.0, le=500.0, allow_inf_nan=False)
    source: Optional[str] = Field(None, min_length=1, max_length=64)
    observation_type: Literal["measured", "modelled", "forecast", "estimated"] = "modelled"
    timestamp_ist: Optional[str] = Field(None, max_length=64)
    forecast_horizon: Optional[str] = Field(None, max_length=32)

    @field_validator("pm25", "duration_minutes", "distance_km", mode="before")
    @classmethod
    def _reject_bool_or_nonfinite(cls, value, info):
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be numeric, not boolean.")
        return value

    @field_validator("pm25", "duration_minutes", "distance_km")
    @classmethod
    def _ensure_finite(cls, value: Optional[float], info) -> Optional[float]:
        return _validate_finite_float(value, info.field_name)


class ProvidedRouteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route_name: str = Field(..., min_length=1, max_length=160)
    transport_mode: str = Field(..., min_length=1, max_length=32)
    distance_km: float = Field(..., gt=0.0, le=500.0, allow_inf_nan=False)
    duration_minutes: float = Field(..., gt=0.0, le=1440.0, allow_inf_nan=False)
    geometry_coordinates: List[Tuple[float, float]] = Field(..., min_length=2, max_length=5000)
    geometry_source: str = Field(..., min_length=1, max_length=64)
    distance_source: Literal["road_network", "routing_provider"] = "road_network"
    travel_time_source: Literal["routing_provider", "provided_road_network"] = "routing_provider"
    pollution_samples: Optional[List[RoutePollutionSampleInput]] = None

    @field_validator("distance_km", "duration_minutes", mode="before")
    @classmethod
    def _reject_bool_route_nums(cls, value, info):
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be numeric, not boolean.")
        return value

    @field_validator("geometry_coordinates")
    @classmethod
    def _validate_coordinates(cls, coords: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
        cleaned: List[Tuple[float, float]] = []
        for idx, pair in enumerate(coords):
            lat, lon = pair
            if isinstance(lat, bool) or isinstance(lon, bool):
                raise ValueError(f"Coordinate #{idx} must be numeric, not boolean.")
            lat_f, lon_f = float(lat), float(lon)
            if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
                raise ValueError(f"Coordinate #{idx} contains non-finite values.")
            if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
                raise ValueError(f"Coordinate #{idx} out of WGS84 bounds: ({lat_f}, {lon_f}).")
            cleaned.append((lat_f, lon_f))
        return cleaned

    @field_validator("geometry_source")
    @classmethod
    def _validate_geometry_source(cls, value: str) -> str:
        s = value.strip()
        if not s or s.lower() in {"synthetic", "fake", "triangle", "mock"}:
            raise ValueError("geometry_source must identify an actual routing provider or road dataset.")
        return s


class RouteOptionRequest(BaseModel):
    city_id: str = "mumbai"
    lat: Optional[float] = Field(None, ge=-90.0, le=90.0, allow_inf_nan=False)
    lon: Optional[float] = Field(None, ge=-180.0, le=180.0, allow_inf_nan=False)
    origin_lat: Optional[float] = Field(None, ge=-90.0, le=90.0, allow_inf_nan=False)
    origin_lon: Optional[float] = Field(None, ge=-180.0, le=180.0, allow_inf_nan=False)
    destination_lat: Optional[float] = Field(None, ge=-90.0, le=90.0, allow_inf_nan=False)
    destination_lon: Optional[float] = Field(None, ge=-180.0, le=180.0, allow_inf_nan=False)
    location_name: Optional[str] = None
    origin_label: str = "Home"
    destination_label: str = "College / Workplace"
    distance_km: Optional[float] = Field(10.0, ge=0.0, le=500.0, allow_inf_nan=False)
    mode: Literal["fastest", "lower_exposure", "balanced"] = "balanced"
    candidate_routes: Optional[List[ProvidedRouteInput]] = None

    @field_validator(
        "lat",
        "lon",
        "origin_lat",
        "origin_lon",
        "destination_lat",
        "destination_lon",
        "distance_km",
        mode="before",
    )
    @classmethod
    def _reject_bool_inputs(cls, value, info):
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be numeric, not boolean.")
        return value

    @model_validator(mode="after")
    def _validate_coordinate_pairs(self) -> "RouteOptionRequest":
        for lat_name, lon_name in (
            ("lat", "lon"),
            ("origin_lat", "origin_lon"),
            ("destination_lat", "destination_lon"),
        ):
            lat_v = getattr(self, lat_name)
            lon_v = getattr(self, lon_name)
            if (lat_v is None) != (lon_v is None):
                raise ValueError(f"{lat_name} and {lon_name} must both be supplied together.")
        return self


class RouteComparison(BaseModel):
    route_name: str
    transport_mode: Optional[str] = None
    duration_minutes: Optional[float] = None
    distance_km: Optional[float] = None
    avg_segment_pm25: Optional[float] = None
    relative_exposure_score: Optional[float] = None
    weighted_route_score: Optional[float] = None
    estimated_co2e_kg: Optional[float] = None
    explanation: str
    geometry_available: bool = False
    geometry_source: str = "none"
    geometry_coordinates: Optional[List[Tuple[float, float]]] = None
    distance_source: str = "unavailable"
    travel_time_source: str = "unavailable"
    pollution_source: str = "unavailable"
    pollution_timestamp_ist: Optional[str] = None
    pollution_horizon: Optional[str] = None
    exposure_method: str = "none"
    exposure_status: Literal["measured", "modelled", "estimated", "unavailable"] = "unavailable"
    comparison_supported: bool = False
    is_recommended: bool = False
    valid_sample_count: Optional[int] = None
    total_sample_count: Optional[int] = None
    missing_sample_count: Optional[int] = None
    limitations: List[str] = Field(default_factory=list)


class RouteComparisonResponse(BaseModel):
    comparison_supported: bool
    status: Literal["supported", "partial", "unavailable"]
    mode: Literal["fastest", "lower_exposure", "balanced"]
    geometry_available: bool
    geometry_source: str
    distance_source: str
    travel_time_source: str
    pollution_source: str
    pollution_timestamp_ist: Optional[str] = None
    pollution_horizon: Optional[str] = None
    reference_background_pm25: Optional[float] = None
    exposure_method: str
    exposure_status: Literal["measured", "modelled", "estimated", "unavailable"]
    recommended_route_name: Optional[str] = None
    required_configuration: Optional[str] = None
    limitations: List[str] = Field(default_factory=list)
    disclosure: str
    routes: List[RouteComparison] = Field(default_factory=list)


class ActionLogInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str = Field("default_mumbai_family", min_length=1, max_length=64)
    action_id: str = Field(..., min_length=1, max_length=64)
    trips_or_occurrences: int = Field(1, ge=1, le=1000)
    distance_km: Optional[float] = Field(None, ge=0.0, le=500.0, allow_inf_nan=False)
    replaced_mode: Optional[str] = Field(None, min_length=1, max_length=32)
    chosen_mode: Optional[str] = Field(None, min_length=1, max_length=32)
    duration_minutes: Optional[float] = Field(None, ge=0.0, le=1440.0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _validate_action_parameters(self) -> "ActionLogInput":
        if self.action_id not in SUPPORTED_ACTION_IDS:
            raise ValueError(f"Unsupported action_id: '{self.action_id}'.")

        if self.action_id in TRANSPORT_ACTION_IDS:
            if self.replaced_mode is not None and self.replaced_mode not in VALID_TRANSPORT_MODES:
                raise ValueError(f"Unsupported replaced_mode '{self.replaced_mode}' for {self.action_id}.")
            if self.chosen_mode is not None and self.chosen_mode not in VALID_TRANSPORT_MODES:
                raise ValueError(f"Unsupported chosen_mode '{self.chosen_mode}' for {self.action_id}.")
        elif self.action_id == NO_IDLING_ACTION_ID:
            if self.distance_km is not None or self.chosen_mode is not None:
                raise ValueError("no_vehicle_idling does not accept distance_km or chosen_mode.")
            if self.replaced_mode is not None and self.replaced_mode not in VALID_IDLING_MODES:
                raise ValueError(f"Unsupported vehicle mode '{self.replaced_mode}' for no_vehicle_idling.")
        else:
            if self.distance_km is not None or self.replaced_mode is not None or self.chosen_mode is not None:
                raise ValueError(f"{self.action_id} is a non-transport action and does not accept transport mode or distance_km inputs.")

        return self


class ImpactSummary(BaseModel):
    has_sufficient_data: bool
    actions_completed: int
    exposure_change_pct: Optional[float] = None
    high_pollution_hours_avoided: Optional[float] = None
    co2e_avoided_kg: Optional[float] = None
    calculation_breakdowns: List[str] = Field(default_factory=list)
    disclosure: str


class ChatRequest(BaseModel):
    city_id: str = "mumbai"
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_name: Optional[str] = None
    question: str
    profile: Optional[HouseholdProfile] = None


class CitationItem(BaseModel):
    document_id: str
    title: str
    source: str
    year: Optional[int] = None
    publication_date: Optional[str] = None
    url: Optional[str] = None
    document_type: Optional[str] = None
    evidence_level: str = "Reference"
    relevance_score: Optional[float] = None
    excerpt: str


class ChatResponse(BaseModel):
    answer: str
    situation_summary: str
    used_gemini: bool
    answer_source: Literal["llm", "deterministic", "limitation"] = "deterministic"
    retrieval_status: Literal["matched", "insufficient_evidence", "empty_query"] = "matched"
    data_freshness: str = "unavailable"
    limitations: List[str] = Field(default_factory=list)
    cache_status: str = "miss"
    confidence_level: str
    citations: List[CitationItem]
    disclaimer: str


class CommunityReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city_id: str = Field(..., min_length=2, max_length=32)
    neighborhood: str = Field(..., min_length=2, max_length=120)
    observation_type: Literal["garbage_burning", "construction_dust", "traffic_idling", "smoky_evening"]
    severity: Literal["mild", "moderate", "high"] = "moderate"
    note: str = Field("", max_length=500)
    lat: Optional[float] = Field(None, ge=-90.0, le=90.0, allow_inf_nan=False)
    lon: Optional[float] = Field(None, ge=-180.0, le=180.0, allow_inf_nan=False)
    location_name: Optional[str] = Field(None, max_length=120)

    @field_validator("lat", "lon", mode="before")
    @classmethod
    def _reject_bool_community_coords(cls, value, info):
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be numeric, not boolean.")
        return value

    @field_validator("city_id", "neighborhood")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("note")
    @classmethod
    def _strip_note(cls, value: str) -> str:
        return value.strip()

    @field_validator("location_name")
    @classmethod
    def _strip_location_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _validate_coord_pair(self) -> "CommunityReportInput":
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon must both be supplied together.")
        return self


class AuthRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=12, max_length=256)
    display_name: Optional[str] = Field(None, max_length=120)

    @field_validator("email")
    @classmethod
    def _normalize_validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if " " in cleaned or "@" not in cleaned:
            raise ValueError("Invalid email address format.")
        local, _, domain = cleaned.partition("@")
        if not local or not domain or "." not in domain or domain.startswith(".") or domain.endswith("."):
            raise ValueError("Invalid email address format.")
        return cleaned

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class AuthLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if " " in cleaned or "@" not in cleaned:
            raise ValueError("Invalid email address format.")
        return cleaned


class GoogleAuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential: str = Field(..., min_length=20, max_length=8192)


class GoogleAuthConfigResponse(BaseModel):
    enabled: bool
    client_id: str = ""


class AuthUserPublic(BaseModel):
    user_id: str
    email: str
    display_name: str
    is_active: bool
    created_at: Optional[str] = None


class AuthSessionResponse(BaseModel):
    authenticated: bool = True
    user: AuthUserPublic
    profile: HouseholdProfile
    csrf_token: str
