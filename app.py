"""
NeroX • Resilient Flood, Seismic & Self-Healing Mesh City Brain
FastAPI backend with SQLite WAL persistence, role-based auth (Admin/User),
self-healing mesh routing, solar/hydraulic/dry-zone power, RCC heat-resistant
FRAM last-node logging, nanomaterial polymer auto-healing, and per-node
recovery time tracking.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import random
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR / "nerox_wal.db"

APP_SECRET = os.environ.get("NEROX_SECRET", "nerox-bellandur-resilient-2026")

app = FastAPI(title="NeroX • Resilient City Brain", version="2.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# SQLite WAL Persistence Layer (Local Flash + Reclaimed Cloud Truth)
# ---------------------------------------------------------------------------
_db_lock = threading.Lock()


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 12000).hex()


def init_db() -> None:
    with _db_lock:
        conn = get_db()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin', 'user')),
                    display_name TEXT NOT NULL,
                    ward TEXT NOT NULL DEFAULT 'Bellandur'
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    role TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS wal_events (
                    seq_id INTEGER PRIMARY KEY,
                    node_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    layer TEXT NOT NULL,
                    step_num INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            defaults = [
                ("admin", "nerox2026", "admin", "Cmdr. Aarav Rao (City Ops Admin)", "All Wards"),
                ("citizen", "floodwatch2026", "user", "Meera Nair (Bellandur Resident)", "Bellandur"),
            ]
            for uname, pwd, role, dname, ward in defaults:
                existing = conn.execute("SELECT username FROM users WHERE username = ?", (uname,)).fetchone()
                if not existing:
                    salt = secrets.token_hex(8)
                    phash = _hash_password(pwd, salt)
                    conn.execute(
                        "INSERT INTO users (username, password_hash, salt, role, display_name, ward) VALUES (?, ?, ?, ?, ?, ?)",
                        (uname, phash, salt, role, dname, ward),
                    )
            conn.commit()
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Auth Helpers & Pydantic Models
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class RegisterCitizenRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=4, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=64)
    ward: str = Field(default="Bellandur", max_length=40)


class BroadcastNewsRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=120)
    message: str = Field(..., min_length=5, max_length=600)
    severity: str = Field(default="ADVISORY")
    ward: str = Field(default="Bellandur Bowl")


class TriggerActionRequest(BaseModel):
    action: str


class CityBrainRequest(BaseModel):
    user_prompt: str = (
        "Analyze current grid status, predict cascade risks, reconstruct recovery path, and red-team weak points."
    )
    telemetry: Dict[str, Any] = Field(default_factory=dict)


class SimulatedTriggers(BaseModel):
    rain_mm_hr: float = Field(description="Suggested rain rate in mm/hr.")
    water_level_pct: float = Field(description="Suggested peak drain water %.")
    seismic_g: float = Field(description="Suggested PGA tremor in g.")
    jam_pump: bool = Field(description="True if scenario implies a pump failure.")
    cut_power: bool = Field(description="True if scenario implies grid blackout.")


class UnifiedCityBrainResponse(BaseModel):
    source: str
    cascade_forecast: str
    simulated_triggers: SimulatedTriggers
    city_ops_actions: List[str]
    citizen_advisory: str
    forensic_recovery_plan: str
    red_team_bottleneck: str
    red_team_upgrade: str


def _get_session(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    token = authorization.split(" ", 1)[1].strip()
    with _db_lock:
        conn = get_db()
        try:
            row = conn.execute("SELECT username, role, display_name FROM sessions WHERE token = ?", (token,)).fetchone()
            if not row:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
            return {"username": row["username"], "role": row["role"], "display_name": row["display_name"], "token": token}
        finally:
            conn.close()


def _require_admin(user: Dict[str, Any] = Depends(_get_session)) -> Dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required for NeroX control & telemetry",
        )
    return user


# ---------------------------------------------------------------------------
# Simulation Engine: Resilient Flood, Seismic, Mesh, Solar/Hydraulic, FRAM
# ---------------------------------------------------------------------------
WARD_NAMES = {
    "S01": "Bellandur",
    "S02": "Ecospace",
    "S03": "Iblur",
    "S04": "Agara",
}

SAFETY_WATER_THRESHOLD = 55.0
CRITICAL_WATER_THRESHOLD = 75.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _sha256_short(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()[:12]


class GridPulseSimulation:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.auto_sim = True
        self.reset(clear_wal=True)

    def reset(self, clear_wal: bool = False) -> None:
        with self.lock:
            self.step_num = 1
            self.sim_clock = time.monotonic()
            self.system_mode = "NORMAL"
            self.scada_link = "NORMAL"
            self.cloud_online = True
            self.power_grid_online = True
            self.rain_mm_hr = 14.0
            self.water_inflow_kl_min = 24.5
            self.bmtc_bus_pos = 18.0
            self.bmtc_bus_buffer = 0
            self.bmtc_bus_deliveries = 0
            self.seismic_pga_g = 0.02
            self.seismic_mag = 0.0
            self.last_event_banner = (
                "All systems nominal. High-elevation solar nodes, low-elevation hydraulic turbines, "
                "self-healing mesh & underground RCC FRAM vaults armed."
            )
            self.naive_comparison_note: Optional[str] = None

            self.electrocutions_stopped = 0
            self.power_freed_kw = 0
            self.jammed_switches = 0
            self.saved_locally_waiting = 0
            self.rebuilt_from_dead = 0
            self.verified_in_cloud = 12
            self.mesh_reroutes_total = 0
            self.polymer_auto_heals_total = 0
            self.hydraulic_energy_kwh = 4.2
            self.solar_energy_kwh = 18.6

            self.seq_counter = 12
            self.local_logs: List[Dict[str, Any]] = []
            self.xor_pairs: List[Dict[str, Any]] = []
            self.mayday_alerts: List[Dict[str, Any]] = []
            self.cloud_logs: List[Dict[str, Any]] = []
            self.threat_alerts: List[Dict[str, Any]] = []
            self.flood_news: List[Dict[str, Any]] = []

            self.dry_vaults: Dict[str, Dict[str, Any]] = {
                "V-ORR": {
                    "id": "V-ORR",
                    "name": "V-ORR Backup Vault",
                    "zone": "DRY_ZONE",
                    "elevation_m": 924,
                    "power_source": "Grid + Solar + Diesel",
                    "status": "ONLINE",
                    "power_kw": 85.0,
                    "x": 145,
                    "y": 42,
                    "polymer_health": 100.0,
                    "polymer_state": "INTACT",
                    "fram_ok": True,
                    "down_started_at": None,
                    "recovery_started_at": None,
                    "recovered_at": None,
                    "recovery_time_sec": None,
                    "recovery_progress": 100.0,
                    "recovery_method": "Always-On Dry Vault",
                },
                "V-HSR": {
                    "id": "V-HSR",
                    "name": "V-HSR Backup Vault",
                    "zone": "DRY_ZONE",
                    "elevation_m": 921,
                    "power_source": "Grid + Solar + Battery",
                    "status": "ONLINE",
                    "power_kw": 82.0,
                    "x": 755,
                    "y": 42,
                    "polymer_health": 100.0,
                    "polymer_state": "INTACT",
                    "fram_ok": True,
                    "down_started_at": None,
                    "recovery_started_at": None,
                    "recovered_at": None,
                    "recovery_time_sec": None,
                    "recovery_progress": 100.0,
                    "recovery_method": "Always-On Dry Vault",
                },
            }

            self.solar_nodes: Dict[str, Dict[str, Any]] = {
                "H01": {
                    "id": "H01",
                    "name": "H01 Ridge Solar Node",
                    "zone": "HIGH_ELEVATION",
                    "elevation_m": 914,
                    "power_source": "Solar PV (12.4 kW) + LiFePO4",
                    "solar_kw": 12.4,
                    "battery_pct": 94.0,
                    "status": "ONLINE",
                    "x": 355,
                    "y": 44,
                    "polymer_health": 100.0,
                    "polymer_state": "INTACT",
                    "fram_ok": True,
                    "down_started_at": None,
                    "recovery_started_at": None,
                    "recovered_at": None,
                    "recovery_time_sec": None,
                    "recovery_progress": 100.0,
                    "recovery_method": "Solar Autonomous",
                },
                "H02": {
                    "id": "H02",
                    "name": "H02 Crest Solar Node",
                    "zone": "HIGH_ELEVATION",
                    "elevation_m": 911,
                    "power_source": "Solar PV (11.8 kW) + LiFePO4",
                    "solar_kw": 11.8,
                    "battery_pct": 91.0,
                    "status": "ONLINE",
                    "x": 545,
                    "y": 44,
                    "polymer_health": 100.0,
                    "polymer_state": "INTACT",
                    "fram_ok": True,
                    "down_started_at": None,
                    "recovery_started_at": None,
                    "recovered_at": None,
                    "recovery_time_sec": None,
                    "recovery_progress": 100.0,
                    "recovery_method": "Solar Autonomous",
                },
            }

            sub_coords = {
                "S01": (150, 150),
                "S02": (360, 175),
                "S03": (560, 165),
                "S04": (760, 145),
            }
            self.substations: Dict[str, Dict[str, Any]] = {}
            for sid, ward in WARD_NAMES.items():
                sx, sy = sub_coords[sid]
                self.substations[sid] = {
                    "id": sid,
                    "ward": ward,
                    "zone": "LOW_ELEVATION",
                    "elevation_m": 884,
                    "power_kw": 100,
                    "max_kw": 100,
                    "battery_pct": 96.0,
                    "hydraulic_kw": 0.0,
                    "power_source": "11kV Grid + Battery",
                    "status": "ONLINE",
                    "x": sx,
                    "y": sy,
                    "polymer_health": 100.0,
                    "polymer_state": "INTACT",
                    "fram_ok": True,
                    "fram_rcc_shield": "RCC-M40 + SiC Thermal Vault",
                    "fram_temp_c": 26.5,
                    "fram_records": 12,
                    "mesh_status": "DIRECT",
                    "mesh_route": [sid, "V-ORR" if sid in ("S01", "S02") else "V-HSR"],
                    "down_started_at": None,
                    "recovery_started_at": None,
                    "recovered_at": None,
                    "recovery_time_sec": None,
                    "recovery_progress": 100.0,
                    "recovery_method": "Primary Grid",
                }

            self.drains: Dict[str, Dict[str, Any]] = {}
            for s_idx, sid in enumerate(["S01", "S02", "S03", "S04"]):
                base_x = sub_coords[sid][0]
                base_y = sub_coords[sid][1]
                for j in range(6):
                    d_num = s_idx * 6 + j + 1
                    did = f"D{d_num:02d}"
                    row = j // 3
                    col = j % 3
                    dx = base_x + (col - 1) * 62
                    dy = base_y + 72 + row * 56
                    init_water = round(random.uniform(18.0, 34.0), 1)
                    self.drains[did] = {
                        "id": did,
                        "substation": sid,
                        "ward": WARD_NAMES[sid],
                        "zone": "LOW_ELEVATION",
                        "elevation_m": 878 - row * 2,
                        "water_level": init_water,
                        "street_wire_volts": 230,
                        "hydraulic_kw": 0.0,
                        "power_source": "Grid + Hydraulic Micro-Turbine",
                        "status": "ONLINE",
                        "x": dx,
                        "y": dy,
                        "polymer_health": 100.0,
                        "polymer_state": "INTACT",
                        "fram_ok": True,
                        "fram_crushed": False,
                        "fram_rcc_shield": "Underground RCC + Alumina Thermal Core",
                        "fram_temp_c": 24.0,
                        "fram_records": 4,
                        "mesh_status": "DIRECT",
                        "mesh_route": [did, sid],
                        "down_started_at": None,
                        "recovery_started_at": None,
                        "recovered_at": None,
                        "recovery_time_sec": None,
                        "recovery_progress": 100.0,
                        "recovery_method": "Substation Uplink",
                    }

            self.pumps: List[Dict[str, Any]] = []
            for idx in range(12):
                pid = f"P{idx + 1:02d}"
                did = f"D{idx * 2 + 1:02d}"
                sid = self.drains[did]["substation"]
                partner_num = idx + 2 if idx % 2 == 0 else idx
                partner_id = f"P{partner_num:02d}"
                self.pumps.append(
                    {
                        "id": pid,
                        "substation": sid,
                        "drain": did,
                        "backup_partner": partner_id,
                        "motor_amps": 0.0,
                        "rated_amps": 18,
                        "runtime_sec": 0,
                        "jammed": False,
                        "running": False,
                        "power_source": "Grid",
                        "decision": "Standby",
