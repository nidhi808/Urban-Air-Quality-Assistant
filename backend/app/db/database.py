"""SQLite/PostgreSQL persistence for profiles, action logs, community observations, and IoT readings."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import ROOT_DIR, get_settings
from app.schemas import ActionLogInput, CommunityReportInput, HouseholdProfile

IST = timezone(timedelta(hours=5, minutes=30))
Base = declarative_base()


class ProfileRow(Base):
    __tablename__ = "household_profiles"
    profile_id = Column(String(64), primary_key=True)
    payload_json = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(IST))


class ActionLogRow(Base):
    __tablename__ = "action_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    profile_id = Column(String(64), index=True, nullable=False)
    action_id = Column(String(64), nullable=False)
    occurrences = Column(Integer, default=1)
    distance_km = Column(Float, default=10.0)
    replaced_mode = Column(String(32), default="petrol_car")
    chosen_mode = Column(String(32), default="metro")
    created_at = Column(DateTime, default=lambda: datetime.now(IST))


class CommunityReportRow(Base):
    __tablename__ = "community_reports"
    id = Column(Integer, primary_key=True, autoincrement=True)
    city_id = Column(String(32), index=True, nullable=False)
    neighborhood = Column(String(120), nullable=False)
    observation_type = Column(String(64), nullable=False)
    severity = Column(String(32), default="moderate")
    note = Column(Text, default="")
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


def _session():
    init_db()
    return _SessionLocal()


def save_profile(profile: HouseholdProfile) -> None:
    with _session() as db:
        row = db.get(ProfileRow, profile.profile_id)
        if row:
            row.payload_json = profile.model_dump_json()
            row.updated_at = datetime.now(IST)
        else:
            db.add(ProfileRow(profile_id=profile.profile_id, payload_json=profile.model_dump_json()))
        db.commit()


def load_profile(profile_id: str) -> Optional[HouseholdProfile]:
    with _session() as db:
        row = db.get(ProfileRow, profile_id)
        if not row:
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
            )
        )
        db.commit()


def list_action_logs(profile_id: str) -> List[ActionLogInput]:
    with _session() as db:
        rows = db.query(ActionLogRow).filter(ActionLogRow.profile_id == profile_id).all()
        return [
            ActionLogInput(
                profile_id=r.profile_id,
                action_id=r.action_id,
                trips_or_occurrences=r.occurrences,
                distance_km=r.distance_km,
                replaced_mode=r.replaced_mode,
                chosen_mode=r.chosen_mode,
            )
            for r in rows
        ]


def clear_action_logs(profile_id: str) -> None:
    with _session() as db:
        db.query(ActionLogRow).filter(ActionLogRow.profile_id == profile_id).delete()
        db.commit()


def add_community_report(report: CommunityReportInput) -> dict:
    with _session() as db:
        row = CommunityReportRow(
            city_id=report.city_id.lower(),
            neighborhood=report.neighborhood,
            observation_type=report.observation_type,
            severity=report.severity,
            note=report.note,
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
            "source_badge": "Community Observation (Unverified Crowdsourced)",
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }


def list_community_reports(city_id: str) -> List[Dict]:
    with _session() as db:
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
                "source_badge": "Community Observation (Unverified Crowdsourced)",
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


def save_iot_reading(profile_id: str, pm25: float, co2_ppm: Optional[float] = None, temp_c: Optional[float] = None, rh: Optional[float] = None) -> None:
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
        return row.pm25 if row else None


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
