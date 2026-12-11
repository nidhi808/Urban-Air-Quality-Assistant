"""SQLite/PostgreSQL persistence for profiles, action logs, community observations, and IoT readings."""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, event, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import CITIES, ROOT_DIR, get_settings
from app.data_providers.validator import haversine_km
from app.schemas import (
    EXPOSURE_ONLY_ACTION_IDS,
    NO_IDLING_ACTION_ID,
    SUPPORTED_ACTION_IDS,
    TRANSPORT_ACTION_IDS,
    VALID_IDLING_MODES,
    VALID_TRANSPORT_MODES,
    ActionLogInput,
    CommunityReportInput,
    HouseholdProfile,
)

IST = timezone(timedelta(hours=5, minutes=30))
Base = declarative_base()
logger = logging.getLogger(__name__)
IOT_PM25_MAX_UG_M3 = 2000.0


class UserRow(Base):
    __tablename__ = "users"
    id = Column(String(64), primary_key=True)
    email = Column(String(254), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    display_name = Column(String(120), nullable=False, default="")
    auth_provider = Column(String(32), nullable=False, default="local")
    google_sub = Column(String(128), unique=True, index=True, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class SessionRow(Base):
    __tablename__ = "sessions"
    id = Column(String(64), primary_key=True)
    user_id = Column(String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)
    csrf_token = Column(String(128), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime, index=True, nullable=False)
    revoked_at = Column(DateTime, nullable=True, default=None)


class AuthRateLimitRow(Base):
    __tablename__ = "auth_rate_limits"
    bucket_key = Column(String(128), primary_key=True)
    window_started_at = Column(DateTime, nullable=False)
    attempt_count = Column(Integer, nullable=False, default=0)
    blocked_until = Column(DateTime, nullable=True, default=None)


class ProfileRow(Base):
    __tablename__ = "household_profiles"
    profile_id = Column(String(64), primary_key=True)
    owner_user_id = Column(String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    payload_json = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(IST))


class ActionLogRow(Base):
    __tablename__ = "action_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    profile_id = Column(String(64), index=True, nullable=False)
    action_id = Column(String(64), nullable=False)
    occurrences = Column(Integer, default=1)
    distance_km = Column(Float, nullable=True, default=None)
    replaced_mode = Column(String(32), nullable=True, default=None)
    chosen_mode = Column(String(32), nullable=True, default=None)
    duration_minutes = Column(Float, nullable=True, default=None)
    created_at = Column(DateTime, default=lambda: datetime.now(IST))


class CommunityReportRow(Base):
    __tablename__ = "community_reports"
    id = Column(Integer, primary_key=True, autoincrement=True)
    city_id = Column(String(32), index=True, nullable=False)
    author_user_id = Column(String(64), index=True, nullable=True)
    neighborhood = Column(String(120), nullable=False)
    observation_type = Column(String(64), nullable=False)
    severity = Column(String(32), default="moderate")
    note = Column(Text, default="")
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    location_name = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(IST))


class IoTIndoorRow(Base):
    __tablename__ = "iot_indoor_readings"
    id = Column(Integer, primary_key=True, autoincrement=True)
    profile_id = Column(String(64), index=True, nullable=False)
    pm25 = Column(Float, nullable=False)
    co2_ppm = Column(Float, nullable=True)
    temperature_c = Column(Float, nullable=True)
    humidity_pct = Column(Float, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(IST))


class HistoricalObservationRow(Base):
    __tablename__ = "historical_observations"
    id = Column(Integer, primary_key=True, autoincrement=True)
    station_name = Column(String(160), index=True, nullable=False)
    city_name = Column(String(80), index=True, nullable=False)
    provider = Column(String(64), nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    pm25 = Column(Float, nullable=True)
    naqi = Column(Integer, nullable=True)
    temperature_c = Column(Float, nullable=True)
    humidity_pct = Column(Float, nullable=True)
    wind_speed_kmh = Column(Float, nullable=True)
    observed_hour_ist = Column(String(32), index=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(IST))


_ENGINE = None
_SessionLocal = None


def init_db() -> None:
    global _ENGINE, _SessionLocal
    if _ENGINE is not None:
        return
    settings = get_settings()
    is_sqlite = settings.database_url.startswith("sqlite")
    if is_sqlite:
        db_path = Path(settings.database_url.replace("sqlite:///", ""))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        _ENGINE = create_engine(settings.database_url, connect_args={"check_same_thread": False})

        @event.listens_for(_ENGINE, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()
    else:
        _ENGINE = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
        )
    _SessionLocal = sessionmaker(bind=_ENGINE, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=_ENGINE)
    # Safe additive migrations for pre-existing databases
    inspector = inspect(_ENGINE)
    table_names = set(inspector.get_table_names())
    if "users" in table_names:
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        with _ENGINE.begin() as conn:
            if "auth_provider" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN auth_provider VARCHAR(32) NOT NULL DEFAULT 'local'"))
            if "google_sub" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN google_sub VARCHAR(128)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub)"))
    if "household_profiles" in table_names:
        prof_cols = {col["name"] for col in inspector.get_columns("household_profiles")}
        if "owner_user_id" not in prof_cols:
            with _ENGINE.begin() as conn:
                conn.execute(text("ALTER TABLE household_profiles ADD COLUMN owner_user_id VARCHAR(64)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_household_profiles_owner_user_id ON household_profiles (owner_user_id)"))
    if "community_reports" in table_names:
        cols = {col["name"] for col in inspector.get_columns("community_reports")}
        with _ENGINE.begin() as conn:
            if "author_user_id" not in cols:
                conn.execute(text("ALTER TABLE community_reports ADD COLUMN author_user_id VARCHAR(64)"))
            if "latitude" not in cols:
                conn.execute(text("ALTER TABLE community_reports ADD COLUMN latitude FLOAT"))
            if "longitude" not in cols:
                conn.execute(text("ALTER TABLE community_reports ADD COLUMN longitude FLOAT"))
            if "location_name" not in cols:
                conn.execute(text("ALTER TABLE community_reports ADD COLUMN location_name VARCHAR(120)"))
    if "action_logs" in table_names:
        action_cols = {col["name"] for col in inspector.get_columns("action_logs")}
        if "duration_minutes" not in action_cols:
            with _ENGINE.begin() as conn:
                conn.execute(text("ALTER TABLE action_logs ADD COLUMN duration_minutes FLOAT"))


def _session():
    init_db()
    return _SessionLocal()


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def save_profile(profile: HouseholdProfile, owner_user_id: Optional[str] = None) -> None:
    with _session() as db:
        row = db.get(ProfileRow, profile.profile_id)
        if row:
            if owner_user_id is not None and row.owner_user_id != owner_user_id:
                raise PermissionError("Cannot modify a profile owned by another user or unclaimed legacy record.")
            row.payload_json = profile.model_dump_json()
            row.updated_at = datetime.now(IST)
        else:
            db.add(
                ProfileRow(
                    profile_id=profile.profile_id,
                    owner_user_id=owner_user_id,
                    payload_json=profile.model_dump_json(),
                )
            )
        db.commit()


def load_profile(profile_id: str, owner_user_id: Optional[str] = None) -> Optional[HouseholdProfile]:
    with _session() as db:
        row = db.get(ProfileRow, profile_id)
        if not row:
            return None
        if owner_user_id is not None and row.owner_user_id != owner_user_id:
            return None
        return HouseholdProfile.model_validate_json(row.payload_json)


def add_action_log(entry: ActionLogInput) -> None:
    with _session() as db:
        db.add(
            ActionLogRow(
                profile_id=entry.profile_id,
                action_id=entry.action_id,
                occurrences=entry.trips_or_occurrences,
                distance_km=entry.distance_km,
                replaced_mode=entry.replaced_mode,
                chosen_mode=entry.chosen_mode,
                duration_minutes=entry.duration_minutes,
            )
        )
        db.commit()


def list_action_logs(profile_id: str) -> List[ActionLogInput]:
    with _session() as db:
        rows = db.query(ActionLogRow).filter(ActionLogRow.profile_id == profile_id).all()
        items: List[ActionLogInput] = []
        for r in rows:
            if r.action_id not in SUPPORTED_ACTION_IDS:
                continue
            dist = r.distance_km if r.action_id in TRANSPORT_ACTION_IDS else None
            rep = r.replaced_mode
            cho = r.chosen_mode
            if r.action_id in EXPOSURE_ONLY_ACTION_IDS:
                rep = None
                cho = None
            elif r.action_id == NO_IDLING_ACTION_ID:
                cho = None
                if rep not in VALID_IDLING_MODES:
                    rep = None
            else:
                if rep not in VALID_TRANSPORT_MODES:
                    rep = None
                if cho not in VALID_TRANSPORT_MODES:
                    cho = None
            items.append(
                ActionLogInput(
                    profile_id=r.profile_id,
                    action_id=r.action_id,
                    trips_or_occurrences=max(1, int(r.occurrences or 1)),
                    distance_km=dist,
                    replaced_mode=rep,
                    chosen_mode=cho,
                    duration_minutes=getattr(r, "duration_minutes", None),
                )
            )
        return items


def clear_action_logs(profile_id: str) -> None:
    with _session() as db:
        db.query(ActionLogRow).filter(ActionLogRow.profile_id == profile_id).delete()
        db.commit()


def add_community_report(report: CommunityReportInput, author_user_id: Optional[str] = None) -> dict:
    with _session() as db:
        row = CommunityReportRow(
            city_id=report.city_id.lower(),
            author_user_id=author_user_id,
            neighborhood=report.neighborhood,
            observation_type=report.observation_type,
            severity=report.severity,
            note=report.note,
            latitude=report.lat,
            longitude=report.lon,
            location_name=report.location_name,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return {
            "id": row.id,
            "city_id": row.city_id,
            "neighborhood": row.neighborhood,
            "observation_type": row.observation_type,
            "severity": row.severity,
            "note": row.note,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "location_name": row.location_name,
            "author_verified": bool(row.author_user_id),
            "source_badge": "Community Observation (Unverified Crowdsourced)",
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }


def list_community_reports(
    city_id: str,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius_km: float = 35.0,
) -> List[Dict]:
    with _session() as db:
        if lat is not None and lon is not None:
            # Query recent reports across locations and keep records within radius_km of target coords
            candidates = db.query(CommunityReportRow).order_by(CommunityReportRow.id.desc()).limit(200).all()
            out: List[Dict] = []
            for r in candidates:
                r_lat = r.latitude
                r_lon = r.longitude
                if r_lat is not None and r_lon is not None:
                    dist = haversine_km(lat, lon, r_lat, r_lon)
                else:
                    # Legacy coordinate-less report: check preset city center distance if available
                    preset = CITIES.get((r.city_id or "").lower())
                    if not preset:
                        continue
                    dist = haversine_km(lat, lon, preset.latitude, preset.longitude)
                if dist > radius_km:
                    continue
                out.append(
                    {
                        "id": r.id,
                        "city_id": r.city_id,
                        "neighborhood": r.neighborhood,
                        "observation_type": r.observation_type,
                        "severity": r.severity,
                        "note": r.note,
                        "latitude": r.latitude,
                        "longitude": r.longitude,
                        "location_name": r.location_name,
                        "distance_km": dist,
                        "author_verified": bool(r.author_user_id),
                        "source_badge": "Community Observation (Unverified Crowdsourced)",
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                    }
                )
                if len(out) >= 25:
                    break
            return out

        rows = (
            db.query(CommunityReportRow)
            .filter(CommunityReportRow.city_id == city_id.lower())
            .order_by(CommunityReportRow.id.desc())
            .limit(25)
            .all()
        )
        return [
            {
                "id": r.id,
                "city_id": r.city_id,
                "neighborhood": r.neighborhood,
                "observation_type": r.observation_type,
                "severity": r.severity,
                "note": r.note,
                "latitude": getattr(r, "latitude", None),
                "longitude": getattr(r, "longitude", None),
                "location_name": getattr(r, "location_name", None),
                "author_verified": bool(r.author_user_id),
                "source_badge": "Community Observation (Unverified Crowdsourced)",
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


def save_iot_reading(profile_id: str, pm25: float, co2_ppm: Optional[float] = None, temp_c: Optional[float] = None, rh: Optional[float] = None) -> None:
    if not math.isfinite(pm25) or pm25 < 0.0 or pm25 > IOT_PM25_MAX_UG_M3:
        raise ValueError("Invalid indoor PM2.5 reading.")
    with _session() as db:
        db.add(IoTIndoorRow(profile_id=profile_id, pm25=pm25, co2_ppm=co2_ppm, temperature_c=temp_c, humidity_pct=rh))
        db.commit()


def get_latest_iot_pm25(profile_id: str) -> Optional[float]:
    with _session() as db:
        row = (
            db.query(IoTIndoorRow)
            .filter(IoTIndoorRow.profile_id == profile_id)
            .order_by(IoTIndoorRow.id.desc())
            .first()
        )
        if not row or row.pm25 is None:
            return None
        try:
            val = float(row.pm25)
        except (TypeError, ValueError):
            logger.warning("Ignoring non-numeric stored IoT PM2.5 reading id=%s for profile_id=%s", row.id, profile_id)
            return None
        if not math.isfinite(val) or val < 0.0 or val > IOT_PM25_MAX_UG_M3:
            logger.warning("Ignoring invalid stored IoT PM2.5 reading id=%s for profile_id=%s", row.id, profile_id)
            return None
        return val


def save_station_observations(rows_data: List[Dict]) -> None:
    """Persist live multi-station readings for continuous ML training corpus."""
    if not rows_data:
        return
    hour_key = datetime.now(IST).strftime("%Y-%m-%d %H:00 IST")
    with _session() as db:
        for item in rows_data:
            if item.get("pm25") is None:
                continue
            exists = (
                db.query(HistoricalObservationRow.id)
                .filter(
                    HistoricalObservationRow.station_name == item["station_name"],
                    HistoricalObservationRow.observed_hour_ist == hour_key,
                )
                .first()
            )
            if not exists:
                db.add(
                    HistoricalObservationRow(
                        station_name=item["station_name"],
                        city_name=item.get("city_name", "India"),
                        provider=item.get("provider", "Unknown"),
                        latitude=item.get("latitude"),
                        longitude=item.get("longitude"),
                        pm25=item.get("pm25"),
                        naqi=item.get("naqi"),
                        temperature_c=item.get("temperature_c"),
                        humidity_pct=item.get("humidity_pct"),
                        wind_speed_kmh=item.get("wind_speed_kmh"),
                        observed_hour_ist=hour_key,
                    )
                )
        db.commit()


def count_historical_observations() -> int:
    with _session() as db:
        return int(db.query(HistoricalObservationRow).count())
