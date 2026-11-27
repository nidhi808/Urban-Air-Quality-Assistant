"""Pydantic schemas for air quality data, household profiles, action plans, and RAG."""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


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
    prominent_pollutant: Optional[str] = None
    who_pm25_ratio: Optional[float] = None
    naqi_validity_note: str
    pollutants: PollutantSet
    weather: WeatherSnapshot
    hourly_forecast: List[HourlyForecastPoint] = Field(default_factory=list)
    ml_forecast: MLForecastSummary
    validation_flags: List[str] = Field(default_factory=list)
    alerts: List[str] = Field(default_factory=list)


class FamilyMemberInput(BaseModel):
    name: str = "Family Member"
    role: FamilyRole
    commute_mode: str = "none"  # car, two_wheeler, bus, metro, train, walk, none
    commute_minutes_one_way: int = 0
    preferred_outdoor_hour: int = 7  # 0-23
    outdoor_duration_minutes: int = 45
    outdoor_intensity: str = "moderate"  # rest, light, moderate, vigorous
    mask_type: str = "none"  # none, surgical, n95


class HouseholdProfile(BaseModel):
    profile_id: str = "default_mumbai_family"
    city_id: str = "mumbai"
    household_size: int = 4
    cooking_fuel: str = "lpg"  # lpg, electric_induction, biomass, mixed
    has_kitchen_exhaust: bool = False
    burns_incense_or_coils: bool = True
    has_air_purifier: bool = False
    purifier_cadr_m3h: float = 0.0
    road_proximity: str = "main_road"  # quiet_residential, moderate_street, main_road
    window_type: str = "openable"  # openable, limited, sealed_ac
    budget_tier: BudgetTier = BudgetTier.LOW
    members: List[FamilyMemberInput] = Field(default_factory=list)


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
    pm25_used: float
    duration_hours: float
    relative_exposure: float


class MemberRoutinePlan(BaseModel):
    member_name: str
    role: str
    baseline_exposure: float
    adjusted_exposure: float
    estimated_reduction_pct: Optional[float] = None
    headline: str
    recommendations: List[str]
    schedule_slots: List[ExposureSlot]


class SustainableActionItem(BaseModel):
    action_id: str
    title: str
    description: str
    budget_tier: BudgetTier
    goal_type: str  # exposure, emission, both
    estimated_co2e_kg_per_week: float = 0.0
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


class RouteOptionRequest(BaseModel):
    city_id: str = "mumbai"
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_name: Optional[str] = None
    origin_label: str = "Home"
    destination_label: str = "College / Workplace"
    distance_km: float = 10.0
    mode: str = "balanced"  # fastest, lower_exposure, balanced


class RouteComparison(BaseModel):
    route_name: str
    transport_mode: str
    duration_minutes: float
    distance_km: float
    avg_segment_pm25: float
    relative_exposure_score: float
    weighted_route_score: float
    estimated_co2e_kg: float
    explanation: str


class ActionLogInput(BaseModel):
    profile_id: str = "default_mumbai_family"
    action_id: str
    trips_or_occurrences: int = 1
    distance_km: float = 10.0
    replaced_mode: str = "petrol_car"
    chosen_mode: str = "metro"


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
    year: int
    evidence_level: str
    excerpt: str


class ChatResponse(BaseModel):
    answer: str
    situation_summary: str
    used_gemini: bool
    confidence_level: str
    citations: List[CitationItem]
    disclaimer: str


class CommunityReportInput(BaseModel):
    city_id: str
    neighborhood: str
    observation_type: str  # garbage_burning, construction_dust, traffic_idling, smoky_evening
    severity: str = "moderate"  # mild, moderate, high
    note: str = ""
