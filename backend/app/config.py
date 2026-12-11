"""Application configuration and city metadata."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Literal, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"


@dataclass(frozen=True)
class CityConfig:
    id: str
    name: str
    state: str
    latitude: float
    longitude: float
    winter_smog_profile: str
    local_transit_options: tuple[str, ...]


CITIES: Dict[str, CityConfig] = {
    "delhi": CityConfig(
        id="delhi",
        name="Delhi",
        state="Delhi-NCR",
        latitude=28.6139,
        longitude=77.2090,
        winter_smog_profile="Severe winter temperature inversions, biomass burning, vehicular NOx, and stagnant wind dispersion.",
        local_transit_options=("Delhi Metro", "DTC Electric Bus", "Carpool", "Walking (low-PM windows)"),
    ),
    "mumbai": CityConfig(
        id="mumbai",
        name="Mumbai",
        state="Maharashtra",
        latitude=19.0760,
        longitude=72.8777,
        winter_smog_profile="Coastal humidity + calm winter winds trapping construction dust, traffic emissions, and localized smog.",
        local_transit_options=("Mumbai Metro", "Local Train", "BEST Electric Bus", "Carpool"),
    ),
    "pune": CityConfig(
        id="pune",
        name="Pune",
        state="Maharashtra",
        latitude=18.5204,
        longitude=73.8567,
        winter_smog_profile="Valley-basin morning cooling inversions, two-wheeler traffic corridors, and road dust resuspension.",
        local_transit_options=("Pune Metro", "PMPML Bus", "Carpool", "Cycling (off-peak corridors)"),
    ),
    "bengaluru": CityConfig(
        id="bengaluru",
        name="Bengaluru",
        state="Karnataka",
        latitude=12.9716,
        longitude=77.5946,
        winter_smog_profile="Traffic corridor hotspots (PM2.5/NO2), urban construction dust, and cool winter morning stagnation.",
        local_transit_options=("Namma Metro", "BMTC Electric Bus", "Carpool", "Walking"),
    ),
    "nashik": CityConfig(
        id="nashik",
        name="Nashik",
        state="Maharashtra",
        latitude=19.9975,
        longitude=73.7898,
        winter_smog_profile="Cool winter nights, localized traffic corridors, agricultural periphery smoke, and road dust.",
        local_transit_options=("Citilinc Bus", "Shared Auto / Carpool", "Walking (off-peak windows)"),
    ),
    "thane": CityConfig(
        id="thane",
        name="Thane",
        state="Maharashtra",
        latitude=19.2183,
        longitude=72.9781,
        winter_smog_profile="Highway corridor traffic (Eastern Express / Ghodbunder), construction dust, and creek-basin winter stagnation.",
        local_transit_options=("TMT Bus", "Central Railway Suburban Train", "Carpool", "Metro Line 4 corridor"),
    ),
    "vasind": CityConfig(
        id="vasind",
        name="Vasind",
        state="Maharashtra",
        latitude=19.4063,
        longitude=73.2610,
        winter_smog_profile="NH-160 corridor traffic, industrial periphery emissions, and cool winter valley-night inversions.",
        local_transit_options=("Central Railway Local (Vasind)", "Shared Bus / Carpool", "Walking (midday clean windows)"),
    ),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openaq_api_key: str = ""
    data_gov_in_api_key: str = ""
    waqi_api_key: str = ""
    map_tile_provider: str = "google-roadmap"
    # Optional road-network routing configuration (no fake provider or key assumed)
    routing_provider: str = ""
    openrouteservice_api_key: str = ""
    osrm_base_url: str = ""

    database_url: str = f"sqlite:///{(ROOT_DIR / 'data' / 'urban_aq.db').as_posix()}"
    redis_url: str = ""

    app_env: str = "development"
    default_timezone: str = "Asia/Kolkata"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    frontend_origin: str = "http://localhost:5173"
    allowed_frontend_origins: str = ""
    session_cookie_name: str = "vayumitra_session"
    session_lifetime_days: int = 7
    session_cookie_secure: Optional[bool] = None
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_login_rate_limit_per_15m: int = 10
    auth_register_rate_limit_per_15m: int = 10
    google_client_id: str = ""
    enable_iot_ingestion: bool = False
    iot_device_token: str = ""

    rate_limit_per_min: int = 120
    chat_rate_limit_per_min: int = 15
    refresh_rate_limit_per_min: int = 10
    trusted_proxy_hosts: str = "*"
    allowed_hosts: str = "*"
    serve_spa_static: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
