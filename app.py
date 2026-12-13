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
                ("ridhima", "1234", "admin", "Ridhima (City Ops Admin)", "All Wards"),
                ("pritika", "5678", "admin", "Pritika (City Ops Admin)", "All Wards"),
                ("raghvi", "9012", "admin", "Raghvi (City Ops Admin)", "All Wards"),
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
                    }
                )

            self._seed_initial_history(clear_wal=clear_wal)
            self._recompute_mesh_routes()

    def _seed_initial_history(self, clear_wal: bool) -> None:
        if clear_wal:
            with _db_lock:
                conn = get_db()
                try:
                    conn.execute("DELETE FROM wal_events")
                    conn.commit()
                finally:
                    conn.close()

        for i in range(1, 5):
            did = f"D{i * 2:02d}"
            ev = self._make_event(did, "LIVE INTERNET", "Drain sensor + RCC FRAM heartbeat verified", "CLOUD")
            self.cloud_logs.insert(0, ev)
            self.local_logs.insert(0, {**ev, "layer": "SAVED"})

        self.xor_pairs = [
            {
                "pair_id": 1,
                "vault": "V-ORR",
                "formula": "S01#4 ^ V-ORR#5 (248 bytes)",
                "status": "READY",
            },
            {
                "pair_id": 2,
                "vault": "V-HSR",
                "formula": "S03#8 ^ V-HSR#9 (252 bytes)",
                "status": "READY",
            },
        ]

        self.threat_alerts = [
            {
                "id": "ALT-1001",
                "type": "SYSTEM",
                "severity": "ADVISORY",
                "title": "Bellandur Monsoon Telemetry Active",
                "message": "Automated sump pumps, self-healing mesh radios, and seismic gauges are online across Bellandur, Ecospace, Iblur, and Agara.",
                "ward": "All Wards",
                "timestamp": _now_iso(),
                "active": True,
            }
        ]
        self.flood_news = [
            {
                "id": "NEWS-101",
                "tag": "LIVE UPDATE",
                "ward": "Bellandur Bowl",
                "title": "Storm Drains Clear • Automated Safety Cutoff Armed",
                "body": "Average bowl drain level is below 35%. Sump pumps are configured to engage automatically at 55% water level, with 230V street wires cutting to 0V at 75% flood surge.",
                "timestamp": _now_iso(),
            },
            {
                "id": "NEWS-102",
                "tag": "INFRASTRUCTURE",
                "ward": "Outer Ring Road & HSR",
                "title": "Dry-Zone Vaults & High-Elevation Solar Repeaters Ready",
                "body": "High-ground vaults V-ORR and V-HSR alongside solar nodes H01/H02 maintain continuous mesh connectivity even during utility blackouts.",
                "timestamp": _now_iso(),
            },
        ]

    def _make_event(self, node_id: str, badge: str, summary: str, target: str) -> Dict[str, Any]:
        self.seq_counter += 1
        seq = self.seq_counter
        ts = _now_iso()
        payload = json.dumps({"seq": seq, "node": node_id, "summary": summary, "step": self.step_num})
        digest = _sha256_short(payload)
        ev = {
            "seq": seq,
            "node_id": node_id,
            "badge": badge,
            "summary": summary,
            "step": self.step_num,
            "sha256": digest,
            "timestamp": ts,
            "target": target,
        }
        with _db_lock:
            conn = get_db()
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO wal_events (seq_id, node_id, event_type, summary, payload_json, sha256, layer, step_num, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (seq, node_id, badge, summary, payload, digest, target, self.step_num, ts),
                )
                conn.commit()
            finally:
                conn.close()
        return ev

    def _push_threat_alert(self, alert_type: str, severity: str, title: str, message: str, ward: str) -> None:
        alert_id = f"ALT-{1000 + len(self.threat_alerts) + 1}"
        if self.threat_alerts and self.threat_alerts[0]["title"] == title and self.threat_alerts[0]["active"]:
            self.threat_alerts[0]["message"] = message
            self.threat_alerts[0]["timestamp"] = _now_iso()
            return
        self.threat_alerts.insert(
            0,
            {
                "id": alert_id,
                "type": alert_type,
                "severity": severity,
                "title": title,
                "message": message,
                "ward": ward,
                "timestamp": _now_iso(),
                "active": True,
            },
        )
        self.threat_alerts = self.threat_alerts[:20]
        self.flood_news.insert(
            0,
            {
                "id": f"NEWS-{100 + len(self.flood_news) + 1}",
                "tag": "EMERGENCY ALERT" if severity == "CRITICAL" else "WARNING",
                "ward": ward,
                "title": title,
                "body": message,
                "timestamp": _now_iso(),
            },
        )
        self.flood_news = self.flood_news[:25]

    def _mark_node_down(self, node: Dict[str, Any], method_hint: str) -> None:
        if node.get("down_started_at") is None:
            node["down_started_at"] = time.time()
            node["recovery_started_at"] = None
            node["recovered_at"] = None
            node["recovery_time_sec"] = None
            node["recovery_progress"] = 0.0
            node["recovery_method"] = method_hint

    def _advance_recovery_node(self, node: Dict[str, Any], can_recover: bool, step_delta_pct: float, method: str) -> None:
        if not can_recover:
            return
        if node.get("down_started_at") is not None and node["status"] in ("DEAD", "FRAM_LAST_RESORT", "RECOVERING"):
            if node["recovery_started_at"] is None:
                node["recovery_started_at"] = time.time()
            node["status"] = "RECOVERING"
            node["recovery_method"] = method
            node["recovery_progress"] = min(100.0, round(node["recovery_progress"] + step_delta_pct, 1))
            if node["recovery_progress"] >= 100.0:
                now = time.time()
                node["recovered_at"] = now
                node["recovery_time_sec"] = round(max(0.4, now - node["down_started_at"]), 1)
                node["status"] = "RECOVERED"
                node["polymer_health"] = max(node.get("polymer_health", 100.0), 92.0)
                if node.get("polymer_state") in ("DAMAGED", "AUTO_HEALING"):
                    node["polymer_state"] = "HEALED"

    def _recompute_mesh_routes(self) -> None:
        reroutes = 0
        for sid, sub in self.substations.items():
            if sub["status"] == "DEAD":
                sub["mesh_status"] = "OFFLINE"
                sub["mesh_route"] = []
            else:
                solar_hop = "H01" if sid in ("S01", "S02") else "H02"
                vault_hop = "V-ORR" if sid in ("S01", "S02") else "V-HSR"
                if self.solar_nodes[solar_hop]["status"] != "DEAD":
                    sub["mesh_route"] = [sid, solar_hop, vault_hop]
                    sub["mesh_status"] = "SOLAR_MESH" if not self.cloud_online else "DIRECT"
                else:
                    sub["mesh_route"] = [sid, vault_hop]
                    sub["mesh_status"] = "VAULT_MESH"

        for did, drain in self.drains.items():
            if drain["status"] == "DEAD":
                drain["mesh_status"] = "FRAM_ISOLATED" if drain["fram_ok"] and not drain["fram_crushed"] else "LOST"
                drain["mesh_route"] = []
                continue

            sid = drain["substation"]
            sub = self.substations[sid]
            if sub["status"] not in ("DEAD",):
                drain["mesh_route"] = [did, sid] + sub["mesh_route"][1:]
                drain["mesh_status"] = "DIRECT" if self.cloud_online else "MESH_EDGE"
            else:
                neighbor = self._find_alive_mesh_hop(did)
                solar_hop = "H01" if sid in ("S01", "S02") else "H02"
                vault_hop = "V-ORR" if sid in ("S01", "S02") else "V-HSR"
                if neighbor:
                    n_sub = self.drains[neighbor]["substation"]
                    drain["mesh_route"] = [did, neighbor, n_sub, vault_hop]
                elif self.solar_nodes[solar_hop]["status"] != "DEAD":
                    drain["mesh_route"] = [did, solar_hop, vault_hop]
                else:
                    drain["mesh_route"] = [did, vault_hop]
                drain["mesh_status"] = "REROUTED"
                if drain["status"] not in ("PUMPING", "RECOVERING", "RECOVERED"):
                    drain["status"] = "MESH_REROUTED"
                reroutes += 1

        if reroutes > 0:
            self.mesh_reroutes_total = max(self.mesh_reroutes_total, reroutes)

    def _find_alive_mesh_hop(self, source_did: str) -> Optional[str]:
        src = self.drains[source_did]
        best_id: Optional[str] = None
        best_dist = 999999.0
        for did, cand in self.drains.items():
            if did == source_did or cand["status"] == "DEAD":
                continue
            if self.substations[cand["substation"]]["status"] == "DEAD":
                continue
            dist = math.hypot(cand["x"] - src["x"], cand["y"] - src["y"])
            if dist < best_dist:
                best_dist = dist
                best_id = did
        return best_id

    def _run_polymer_self_healing(self) -> None:
        all_nodes: List[Dict[str, Any]] = (
            list(self.substations.values()) + list(self.drains.values()) + list(self.solar_nodes.values())
        )
        for node in all_nodes:
            if node["polymer_health"] < 100.0:
                if node["polymer_state"] in ("DAMAGED", "AUTO_HEALING"):
                    node["polymer_state"] = "AUTO_HEALING"
                    heal_rate = 14.0 if node["status"] != "DEAD" else 8.5
                    node["polymer_health"] = min(100.0, round(node["polymer_health"] + heal_rate, 1))
                    if node["polymer_health"] >= 100.0:
                        node["polymer_state"] = "HEALED"
                        self.polymer_auto_heals_total += 1
                        if node["status"] == "POLYMER_HEALING":
                            node["status"] = "RECOVERED" if node.get("down_started_at") else "ONLINE"
                            if node.get("down_started_at") and node.get("recovered_at") is None:
                                now = time.time()
                                node["recovered_at"] = now
                                node["recovery_time_sec"] = round(max(0.5, now - node["down_started_at"]), 1)
                                node["recovery_progress"] = 100.0

    def _update_power_and_pumps(self) -> None:
        for hnode in self.solar_nodes.values():
            if hnode["status"] != "DEAD":
                hnode["solar_kw"] = round(10.5 + random.uniform(0.5, 2.5), 1)
                hnode["battery_pct"] = min(100.0, round(hnode["battery_pct"] + 0.4, 1))
                self.solar_energy_kwh = round(self.solar_energy_kwh + hnode["solar_kw"] * (15 / 3600), 3)

        for drain in self.drains.values():
            if drain["status"] == "DEAD":
                if drain["fram_ok"] and not drain["fram_crushed"]:
                    drain["fram_records"] += 1
                    drain["water_level"] = min(98.0, round(drain["water_level"] + self.rain_mm_hr * 0.04, 1))
                continue

            inflow = (self.rain_mm_hr / 100.0) * random.uniform(1.1, 2.2)
            drain["water_level"] = min(99.0, round(drain["water_level"] + inflow, 1))

            if drain["water_level"] >= 40.0:
                hyd_kw = round((drain["water_level"] - 35.0) * 0.085, 2)
                drain["hydraulic_kw"] = hyd_kw
                self.hydraulic_energy_kwh = round(self.hydraulic_energy_kwh + hyd_kw * (15 / 3600), 3)
                if not self.power_grid_online or self.substations[drain["substation"]]["status"] == "DEAD":
                    drain["power_source"] = f"Hydraulic Pressure ({hyd_kw} kW)"
                else:
                    drain["power_source"] = f"Grid + Hydraulic ({hyd_kw} kW)"
            else:
                drain["hydraulic_kw"] = 0.0
                drain["power_source"] = "Grid + Battery" if self.power_grid_online else "Mesh Battery"

            if drain["water_level"] >= CRITICAL_WATER_THRESHOLD:
                if drain["street_wire_volts"] != 0:
                    drain["street_wire_volts"] = 0
                    self.electrocutions_stopped += 1
                    self.power_freed_kw += 3
                    ev = self._make_event(
                        drain["id"],
                        "0V CUTOFF",
                        f"Water {drain['water_level']}% >= 75%: street wire cut to 0V, +3 kW routed to pump",
                        "SAVED" if not self.cloud_online else "CLOUD",
                    )
                    self._record_event(ev)
            else:
                if self.power_grid_online and self.substations[drain["substation"]]["status"] != "DEAD":
                    drain["street_wire_volts"] = 230
                else:
                    drain["street_wire_volts"] = 0

        active_per_sub: Dict[str, int] = {"S01": 0, "S02": 0, "S03": 0, "S04": 0}
        pump_map = {p["id"]: p for p in self.pumps}

        for pump in self.pumps:
            drain = self.drains[pump["drain"]]
            sub = self.substations[pump["substation"]]
            partner = pump_map[pump["backup_partner"]]

            if drain["status"] == "DEAD" and sub["status"] == "DEAD":
                pump["running"] = False
                pump["motor_amps"] = 0.0
                pump["decision"] = "DEAD Standby"
                continue

            if pump["jammed"]:
                pump["running"] = False
                pump["motor_amps"] = 24.5
                pump["decision"] = f"JAMMED (>18A) -> Shifted to {partner['id']}"
                continue

            partner_drain = self.drains[partner["drain"]]
            needs_pump = drain["water_level"] >= SAFETY_WATER_THRESHOLD or (
                partner["jammed"] and partner_drain["water_level"] >= SAFETY_WATER_THRESHOLD
            )

            if needs_pump and (sub["status"] != "DEAD" or drain["hydraulic_kw"] >= 1.2):
                if active_per_sub[pump["substation"]] < 2 or drain["water_level"] >= CRITICAL_WATER_THRESHOLD:
                    active_per_sub[pump["substation"]] += 1
                    pump["running"] = True
                    pump["motor_amps"] = round(random.uniform(13.5, 16.8), 1)
                    pump["runtime_sec"] += 15
                    if sub["status"] == "DEAD" and drain["hydraulic_kw"] >= 1.2:
                        pump["power_source"] = "Hydraulic Pressure"
                    elif not self.power_grid_online:
                        pump["power_source"] = "Battery + Streetlight kW"
                    else:
                        pump["power_source"] = "Grid + Hydraulic Assist"
                    pump["decision"] = (
                        f"AUTO-PUMPING ({pump['power_source']})"
                        if not partner["jammed"]
                        else f"BYPASS ACTIVE (Covering {partner['id']})"
                    )
                    drain["water_level"] = max(18.0, round(drain["water_level"] - random.uniform(4.5, 7.2), 1))
                    if drain["status"] not in ("RECOVERING", "RECOVERED"):
                        drain["status"] = "PUMPING"
                else:
                    pump["running"] = False
                    pump["motor_amps"] = 0.0
                    pump["decision"] = "Staggered Queue (Transformer Safe)"
            else:
                pump["running"] = False
                pump["motor_amps"] = 0.0
                if drain["status"] == "PUMPING" and drain["water_level"] < SAFETY_WATER_THRESHOLD:
                    drain["status"] = "ONLINE"
                pump["decision"] = "Standby"

        for sid, sub in self.substations.items():
            sub_drains = [d for d in self.drains.values() if d["substation"] == sid]
            sub["hydraulic_kw"] = round(sum(d["hydraulic_kw"] for d in sub_drains), 2)
            if sub["status"] == "DEAD":
                sub["power_kw"] = 0
                sub["battery_pct"] = 0.0
                if sub["fram_ok"]:
                    sub["fram_records"] += 1
            elif not self.power_grid_online:
                sub["battery_pct"] = max(12.0, round(sub["battery_pct"] - 1.2 + sub["hydraulic_kw"] * 0.25, 1))
                sub["power_kw"] = round(38 + sub["hydraulic_kw"] * 2.5, 1)
                sub["power_source"] = "Battery + Streetlight + Hydraulic"
                if sub["status"] not in ("RECOVERING", "RECOVERED"):
                    sub["status"] = "BATTERY_MESH"
            else:
                sub["battery_pct"] = min(100.0, round(sub["battery_pct"] + 1.0, 1))
                sub["power_kw"] = 100
                sub["power_source"] = "11kV Grid + Solar + Hydraulic"
                if sub["status"] == "BATTERY_MESH":
                    sub["status"] = "ONLINE"

        max_water = max(d["water_level"] for d in self.drains.values())
        flooded_count = sum(1 for d in self.drains.values() if d["water_level"] >= CRITICAL_WATER_THRESHOLD)
        if flooded_count >= 2:
            self._push_threat_alert(
                "FLOOD",
                "CRITICAL",
                f"Critical Flood Surge ({max_water:.0f}% Drain Capacity)",
                f"{flooded_count} storm drains exceeded 75% safety limit. Sump pumps auto-engaged, 230V street wires cut to 0V, and hydraulic pressure micro-turbines are powering edge mesh nodes.",
                "Bellandur & Ecospace Low-Lying Bowl",
            )
        elif max_water >= SAFETY_WATER_THRESHOLD and self.step_num % 4 == 0:
            self._push_threat_alert(
                "FLOOD",
                "HIGH",
                f"Water Level Above Safety Threshold ({max_water:.0f}%)",
                "Automated drainage pumps have activated across elevated water zones. Residents advised to avoid underpasses.",
                "Bellandur Ward",
            )

    def _record_event(self, ev: Dict[str, Any]) -> None:
        self.local_logs.insert(0, ev)
        self.local_logs = self.local_logs[:40]
        if self.cloud_online:
            self.cloud_logs.insert(0, {**ev, "badge": "LIVE INTERNET"})
            self.cloud_logs = self.cloud_logs[:40]
            self.verified_in_cloud += 1
        else:
            self.saved_locally_waiting += 1
            self.bmtc_bus_buffer += 1
            vault = "V-ORR" if len(self.xor_pairs) % 2 == 0 else "V-HSR"
            self.xor_pairs.insert(
                0,
                {
                    "pair_id": len(self.xor_pairs) + 1,
                    "vault": vault,
                    "formula": f"{ev['node_id']}#{ev['seq']} ^ {vault}#{ev['seq']+1} ({random.randint(232,268)} bytes)",
                    "status": "READY",
                },
            )
            self.xor_pairs = self.xor_pairs[:30]

    def step(self) -> None:
        with self.lock:
            self.step_num += 1
            self.bmtc_bus_pos = (self.bmtc_bus_pos + 11.5) % 100.0
            if self.bmtc_bus_pos < 12.0 and self.bmtc_bus_buffer > 0:
                delivered = self.bmtc_bus_buffer
                self.bmtc_bus_buffer = 0
                self.bmtc_bus_deliveries += delivered
                self.verified_in_cloud += delivered
                self.saved_locally_waiting = max(0, self.saved_locally_waiting - delivered)

            self._update_power_and_pumps()
            self._run_polymer_self_healing()

            if self.system_mode == "RECOVERING":
                for sub in self.substations.values():
                    self._advance_recovery_node(
                        sub,
                        can_recover=self.power_grid_online,
                        step_delta_pct=34.0,
                        method="Grid Restore + XOR Vault Sync",
                    )
                for drain in self.drains.values():
                    sub_alive = self.substations[drain["substation"]]["status"] != "DEAD"
                    self._advance_recovery_node(
                        drain,
                        can_recover=sub_alive or drain["polymer_health"] >= 70.0,
                        step_delta_pct=38.0,
                        method="Polymer Self-Heal + RCC FRAM Reclaim",
                    )
                all_recovered = all(
                    n["status"] in ("ONLINE", "PUMPING", "RECOVERED", "MESH_REROUTED")
                    for n in list(self.substations.values()) + list(self.drains.values())
                )
                if all_recovered:
                    self.system_mode = "NORMAL"
                    self.last_event_banner = (
                        "Recovery Stage Complete: All substations & drains restored with 0 lost bytes via RCC FRAM, "
                        "Dry Vault XOR, BMTC Bus & Nanomaterial self-healing."
                    )

            self._recompute_mesh_routes()

            if self.step_num % 2 == 0:
                alive_drains = [d for d in self.drains.values() if d["status"] != "DEAD"]
                if alive_drains:
                    sample = random.choice(alive_drains)
                    ev = self._make_event(
                        sample["id"],
                        "LIVE INTERNET" if self.cloud_online else "SAVED OFFLINE",
                        f"Drain sensor ({sample['water_level']}%) • Hyd {sample['hydraulic_kw']}kW • FRAM OK",
                        "CLOUD" if self.cloud_online else "SAVED",
                    )
                    self._record_event(ev)

    def trigger_action(self, action: str) -> str:
        with self.lock:
            self.naive_comparison_note = None

            if action == "cut_power_internet":
                self.power_grid_online = False
                self.cloud_online = False
                self.scada_link = "OFFLINE (SELF-HEALING MESH)"
                self.system_mode = "ALERT"
                self.power_freed_kw += 18
                for sub in self.substations.values():
                    if sub["status"] != "DEAD":
                        sub["status"] = "BATTERY_MESH"
                self.last_event_banner = (
                    "Utility Grid & Cloud SCADA Cut! High-elevation Solar nodes (H01/H02), low-elevation Hydraulic "
                    "turbines, and Self-Healing RF Mesh took over autonomously."
                )
                self._push_threat_alert(
                    "FLOOD",
                    "HIGH",
                    "City Grid Outage Detected • Autonomous Flood Mesh Active",
                    "Utility power and internet are offline in Bellandur. Flood pumps continue on battery, streetlight kW redirection, solar repeaters, and hydraulic pressure.",
                    "All Wards",
                )
                self._recompute_mesh_routes()

            elif action == "heavy_flood_surge":
                self.rain_mm_hr = 68.0
                self.water_inflow_kl_min = 94.6
                self.system_mode = "EMERGENCY"
                for drain in self.drains.values():
                    if drain["status"] != "DEAD":
                        drain["water_level"] = round(random.uniform(76.0, 91.0), 1)
                self._update_power_and_pumps()
                self.last_event_banner = (
                    "Heavy Flood Surge (75%+)! Street wires cut to 0V (stopping electrocutions), sump pumps auto-engaged, "
                    "and low-elevation hydraulic micro-turbines harvesting floodwater pressure."
                )
                self._push_threat_alert(
                    "FLOOD",
                    "CRITICAL",
                    "CRITICAL FLOOD SURGE: Water Level > 75% in Bellandur Bowl",
                    "Storm drains hit critical surge. Automatic pumping is running at full capacity and street power lines are cut to 0V for public safety. Move to higher ground.",
                    "Bellandur, Ecospace, Iblur & Agara",
                )

            elif action == "jam_pump":
                candidates = [p for p in self.pumps if not p["jammed"]]
                if candidates:
                    target = candidates[0]
                    target["jammed"] = True
                    target["motor_amps"] = 24.8
                    self.jammed_switches += 1
                    drain = self.drains[target["drain"]]
                    drain["water_level"] = max(drain["water_level"], 68.0)
                    self._update_power_and_pumps()
                    self.last_event_banner = (
                        f"Pump {target['id']} jammed (24.8A stall)! Instant smart bypass switched load to backup partner {target['backup_partner']}."
                    )

            elif action == "kill_s02":
                sub = self.substations["S02"]
                sub["status"] = "DEAD"
                sub["power_kw"] = 0
                sub["battery_pct"] = 0.0
                sub["polymer_health"] = 48.0
                sub["polymer_state"] = "DAMAGED"
                self._mark_node_down(sub, "Mesh Reroute + Polymer Heal + XOR Vault")
                for d_num in range(7, 13):
                    did = f"D{d_num:02d}"
                    d = self.drains[did]
                    d["status"] = "FRAM_LAST_RESORT"
                    d["polymer_health"] = 52.0
                    d["polymer_state"] = "AUTO_HEALING"
                    d["fram_temp_c"] = 68.0
                    self._mark_node_down(d, "Underground RCC FRAM + Self-Healing Polymer")
                    ev = self._make_event(
                        did,
                        "FLASH WIPED -> FRAM",
                        "Above-ground flash lost; underground RCC FRAM + XOR vault V-ORR retained 100% data",
                        "SAVED",
                    )
                    self._record_event(ev)
                self.rebuilt_from_dead += 1
                self.system_mode = "EMERGENCY"
                self._recompute_mesh_routes()
                self.last_event_banner = (
                    "Substation S02 & 6 Drains Destroyed! Self-healing mesh rerouted surviving neighbors via H01/S01, "
                    "nanomaterial polymers started auto-healing, and underground RCC FRAM preserved all logs."
                )

            elif action == "wipe_all":
                self.power_grid_online = False
                self.cloud_online = False
                self.scada_link = "TOTAL BLACKOUT"
                self.system_mode = "WIPEOUT"
                for sid, sub in self.substations.items():
                    sub["status"] = "DEAD"
                    sub["power_kw"] = 0
                    sub["battery_pct"] = 0.0
                    sub["polymer_health"] = 35.0
                    sub["polymer_state"] = "AUTO_HEALING"
                    self._mark_node_down(sub, "Mayday + XOR + Polymer Auto-Heal")
                    ev = self._make_event(
                        sid,
                        "FLASH WIPED",
                        "Cataclysm Mayday burst escaped to dry vault; RCC FRAM last node recording",
                        "SAVED",
                    )
                    self._record_event(ev)
                    self.mayday_alerts.insert(0, {"substation": sid, "vault": "V-ORR" if sid in ("S01", "S02") else "V-HSR", "step": self.step_num})
                for d in self.drains.values():
                    d["status"] = "DEAD"
                    d["polymer_health"] = 40.0
                    d["polymer_state"] = "AUTO_HEALING"
                    d["fram_temp_c"] = 142.0
                    self._mark_node_down(d, "RCC Heat-Resistant FRAM + Drone Scan")
                self._recompute_mesh_routes()
                self.last_event_banner = (
                    "TOTAL WIPEOUT: All low-elevation nodes down! Underground RCC heat-resistant FRAM chips act as the last "
                    "surviving nodes collecting data while dry-zone vaults V-ORR & V-HSR hold XOR Mayday backups."
                )
                self._push_threat_alert(
                    "FLOOD",
                    "CRITICAL",
                    "TOTAL LOW-ZONE INFRASTRUCTURE BLACKOUT",
                    "Severe flooding submerged Bellandur substations. Underground FRAM vaults and high-ground dry towers remain operational. Evacuate low-lying roads immediately.",
                    "All Bellandur Basin Wards",
                )

            elif action == "earthquake":
                self.seismic_mag = 5.4
                self.seismic_pga_g = 0.24
                self.system_mode = "EMERGENCY"
                crushed = 0
                for sid in ("S03", "S04"):
                    sub = self.substations[sid]
                    sub["polymer_health"] = 44.0
                    sub["polymer_state"] = "AUTO_HEALING"
                    sub["status"] = "DEAD"
                    self._mark_node_down(sub, "Seismic Polymer Auto-Heal + Physics")
                for idx, d in enumerate(self.drains.values()):
                    if idx % 3 == 0:
                        d["polymer_health"] = 38.0
                        d["polymer_state"] = "AUTO_HEALING"
                        d["status"] = "POLYMER_HEALING"
                        d["fram_temp_c"] = 84.0
                        if idx % 6 == 0:
                            d["fram_crushed"] = True
                            d["fram_ok"] = False
                            crushed += 1
                self._recompute_mesh_routes()
                self.last_event_banner = (
                    f"Earthquake M5.4 (0.24g PGA)! {crushed} FRAM chips crushed; RCC thermal shields saved remaining nodes. "
                    "Nanomaterial & self-healing polymers automatically repairing fractured casings without replacement!"
                )
                self._push_threat_alert(
                    "EARTHQUAKE",
                    "CRITICAL",
                    "EARTHQUAKE ALERT: M5.4 Tremor Detected (0.24g PGA)",
                    "Seismic sensors detected strong shaking across Agara & Iblur. Automated flood gates locked, street power cut, and self-healing mesh rerouted. Follow earthquake drop-cover-hold protocols.",
                    "Iblur, Agara & Bellandur",
                )

            elif action == "compare_naive":
                self.naive_comparison_note = (
                    "Old System (Naive 70% Relays): All 12 pumps fired simultaneously -> 216A surge tripped 11kV transformers "
                    "into total brownout, leaving 230V street wires live in floodwater and losing 100% of local logs."
                )
                self.last_event_banner = self.naive_comparison_note

            elif action == "rebuild_math":
                solved = max(1, len(self.xor_pairs) // 2)
                self.rebuilt_from_dead += solved
                for pair in self.xor_pairs:
                    pair["status"] = "REBUILT"
                self.last_event_banner = (
                    f"Outside Math Complete: Solved {solved} XOR RAID + Mayday shards at dry-zone vaults V-ORR & V-HSR!"
                )

            elif action == "deliver_bmtc_bus":
                delivered = max(1, self.bmtc_bus_buffer)
                self.bmtc_bus_buffer = 0
                self.bmtc_bus_deliveries += delivered
                self.verified_in_cloud += delivered
                self.saved_locally_waiting = max(0, self.saved_locally_waiting - delivered)
                self.last_event_banner = (
                    f"BMTC Bus Data Mule exited blackout zone and uploaded {delivered} trapped telemetry bundles to City Cloud."
                )

            elif action == "scan_drone":
                scanned = sum(1 for d in self.drains.values() if d["fram_ok"] and not d["fram_crushed"])
                self.verified_in_cloud += scanned
                for d in self.drains.values():
                    if d["fram_ok"] and not d["fram_crushed"] and d["status"] == "DEAD":
                        d["status"] = "FRAM_LAST_RESORT"
                self.last_event_banner = (
                    f"Drone RF Scan Complete: Harvested zero-power logs from {scanned} underground RCC heat-resistant FRAM chips!"
                )

            elif action == "fill_physics":
                repaired = 0
                for d in self.drains.values():
                    if d["fram_crushed"]:
                        d["fram_crushed"] = False
                        d["fram_ok"] = True
                        repaired += 1
                self.rebuilt_from_dead += max(1, repaired)
                self.last_event_banner = (
                    "Physics Interpolation Complete: Reconstructed silent crushed-FRAM intervals using outer water & 11kV gauges."
                )

            elif action == "restore_all":
                self.power_grid_online = True
                self.cloud_online = True
                self.scada_link = "NORMAL"
                self.rain_mm_hr = 16.0
                self.water_inflow_kl_min = 28.0
                self.seismic_mag = 0.0
                self.seismic_pga_g = 0.01
                self.system_mode = "RECOVERING"

                for p in self.pumps:
                    p["jammed"] = False
                uploaded = self.saved_locally_waiting
                self.saved_locally_waiting = 0
                self.verified_in_cloud += max(1, uploaded)

                now = time.time()
                for node in list(self.substations.values()) + list(self.drains.values()):
                    node["fram_crushed"] = False
                    node["fram_ok"] = True
                    node["fram_temp_c"] = 26.0
                    if "water_level" in node:
                        node["water_level"] = min(node["water_level"], 38.0)
                    if node.get("down_started_at") is not None and node["status"] in ("DEAD", "FRAM_LAST_RESORT", "POLYMER_HEALING", "RECOVERING"):
                        if node["recovery_started_at"] is None:
                            node["recovery_started_at"] = now
                        node["status"] = "RECOVERING"
                        node["recovery_progress"] = max(node["recovery_progress"], 45.0)
                    else:
                        node["status"] = "ONLINE"
                        node["polymer_health"] = 100.0
                        node["polymer_state"] = "INTACT"

                self._recompute_mesh_routes()
                self.last_event_banner = (
                    "Power & Internet Restored! Entering Recovery Stage: syncing SQLite WAL + FRAM logs, "
                    "finishing polymer self-healing, and recording exact per-node recovery times."
                )
                self._push_threat_alert(
                    "SYSTEM",
                    "ADVISORY",
                    "Recovery Stage Underway • Water Levels Receding",
                    "Utility power and cloud links are restored. All Bellandur drainage nodes are synchronizing and self-healing polymers are completing autonomous repairs.",
                    "All Wards",
                )

            elif action == "judge_demo":
                self.reset(clear_wal=False)
                self.trigger_action("cut_power_internet")
                self.trigger_action("heavy_flood_surge")
                self.trigger_action("kill_s02")
                self.trigger_action("earthquake")
                self.trigger_action("rebuild_math")
                self.trigger_action("scan_drone")
                self.last_event_banner = (
                    "1-Click Demo Executed: Grid Cut + 75% Flood Surge + S02 Destroyed + M5.4 Quake -> "
                    "Auto-Pumping, Solar/Hydraulic Power, Self-Healing Mesh, Polymer Auto-Repair & RCC FRAM Active!"
                )

            elif action == "reset":
                self.reset(clear_wal=True)

            else:
                raise HTTPException(status_code=400, detail=f"Unknown action: {action}")

            return self.last_event_banner

    def get_admin_snapshot(self) -> Dict[str, Any]:
        with self.lock:
            now = time.time()
            recovery_rows = []
            all_nodes = (
                list(self.dry_vaults.values())
                + list(self.solar_nodes.values())
                + list(self.substations.values())
                + list(self.drains.values())
            )
            for n in all_nodes:
                elapsed = None
                if n.get("recovery_time_sec") is not None:
                    elapsed = n["recovery_time_sec"]
                elif n.get("down_started_at") is not None:
                    elapsed = round(now - n["down_started_at"], 1)
                recovery_rows.append(
                    {
                        "id": n["id"],
                        "zone": n["zone"],
                        "elevation_m": n["elevation_m"],
                        "status": n["status"],
                        "power_source": n["power_source"],
                        "polymer_health": n["polymer_health"],
                        "polymer_state": n["polymer_state"],
                        "fram_ok": n.get("fram_ok", True),
                        "recovery_progress": n["recovery_progress"],
                        "recovery_time_sec": elapsed,
                        "recovery_method": n["recovery_method"],
                    }
                )

            fram_ok_count = sum(1 for d in self.drains.values() if d["fram_ok"] and not d["fram_crushed"])
            fram_crushed_count = sum(1 for d in self.drains.values() if d["fram_crushed"])
            wiped_nodes = sum(
                1 for n in list(self.substations.values()) + list(self.drains.values())
                if n["status"] in ("DEAD", "FRAM_LAST_RESORT")
            )
            healing_nodes = sum(1 for n in all_nodes if n["polymer_state"] == "AUTO_HEALING")
            recovered_nodes = sum(1 for n in all_nodes if n["status"] == "RECOVERED")

            return {
                "step_num": self.step_num,
                "auto_sim": self.auto_sim,
                "system_mode": self.system_mode,
                "scada_link": self.scada_link,
                "cloud_online": self.cloud_online,
                "power_grid_online": self.power_grid_online,
                "rain_mm_hr": self.rain_mm_hr,
                "water_inflow_kl_min": self.water_inflow_kl_min,
                "seismic_mag": self.seismic_mag,
                "seismic_pga_g": self.seismic_pga_g,
                "bmtc_bus_pos": round(self.bmtc_bus_pos, 1),
                "bmtc_bus_buffer": self.bmtc_bus_buffer,
                "bmtc_bus_deliveries": self.bmtc_bus_deliveries,
                "last_event_banner": self.last_event_banner,
                "naive_comparison_note": self.naive_comparison_note,
                "kpis": {
                    "electrocutions_stopped": self.electrocutions_stopped,
                    "power_freed_kw": self.power_freed_kw,
                    "jammed_switches": self.jammed_switches,
                    "saved_locally_waiting": self.saved_locally_waiting,
                    "rebuilt_from_dead": self.rebuilt_from_dead,
                    "verified_in_cloud": self.verified_in_cloud,
                    "mesh_reroutes_total": self.mesh_reroutes_total,
                    "polymer_auto_heals_total": self.polymer_auto_heals_total,
                    "healing_nodes": healing_nodes,
                    "recovered_nodes": recovered_nodes,
                    "hydraulic_energy_kwh": self.hydraulic_energy_kwh,
                    "solar_energy_kwh": self.solar_energy_kwh,
                    "fram_ok_count": fram_ok_count,
                    "fram_crushed_count": fram_crushed_count,
                    "wiped_nodes": wiped_nodes,
                },
                "dry_vaults": list(self.dry_vaults.values()),
                "solar_nodes": list(self.solar_nodes.values()),
                "substations": list(self.substations.values()),
                "drains": list(self.drains.values()),
                "pumps": self.pumps,
                "recovery_tracker": recovery_rows,
                "local_logs": self.local_logs[:20],
                "xor_pairs": self.xor_pairs[:16],
                "mayday_alerts": self.mayday_alerts[:8],
                "cloud_logs": self.cloud_logs[:20],
                "threat_alerts": self.threat_alerts[:10],
                "flood_news": self.flood_news[:12],
            }

    def get_user_snapshot(self, user_ward: str = "Bellandur") -> Dict[str, Any]:
        with self.lock:
            avg_water = round(sum(d["water_level"] for d in self.drains.values()) / len(self.drains), 1)
            max_water = round(max(d["water_level"] for d in self.drains.values()), 1)
            ward_status = []
            for sid, wname in WARD_NAMES.items():
                w_drains = [d for d in self.drains.values() if d["substation"] == sid]
                w_max = round(max(d["water_level"] for d in w_drains), 1)
                if w_max >= CRITICAL_WATER_THRESHOLD:
                    level = "CRITICAL FLOOD"
                elif w_max >= SAFETY_WATER_THRESHOLD:
                    level = "RISING WATER"
                else:
                    level = "SAFE"
                ward_status.append({"ward": wname, "water_pct": w_max, "safety_level": level})

            return {
                "citizen_ward": user_ward,
                "overall_risk": self.system_mode,
                "rain_mm_hr": self.rain_mm_hr,
                "avg_water_pct": avg_water,
                "max_water_pct": max_water,
                "seismic_mag": self.seismic_mag,
                "seismic_pga_g": self.seismic_pga_g,
                "ward_advisories": ward_status,
                "threat_alerts": self.threat_alerts,
                "flood_news": self.flood_news,
                "safe_shelters": [
                    {"name": "Outer Ring Road High-Ground Relief Center (V-ORR Zone)", "status": "OPEN & DRY", "elevation": "924m"},
                    {"name": "HSR Layout High-Elevation Community Hub (V-HSR Zone)", "status": "OPEN & DRY", "elevation": "921m"},
                ],
                "updated_at": _now_iso(),
            }


init_db()
sim = GridPulseSimulation()
_sim_thread_stop = threading.Event()


def _background_sim_loop() -> None:
    while not _sim_thread_stop.is_set():
        time.sleep(2.5)
        if sim.auto_sim:
            sim.step()


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    t = threading.Thread(target=_background_sim_loop, daemon=True)
    t.start()


@app.on_event("shutdown")
def on_shutdown() -> None:
    _sim_thread_stop.set()


# ---------------------------------------------------------------------------
# Routes: Auth, Citizen Portal, Admin Command Center, GPS & AI Co-Pilot
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/gps", response_class=HTMLResponse)
def gps_page() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "gps.html"))


@app.post("/api/auth/login")
def login(req: LoginRequest) -> Dict[str, Any]:
    with _db_lock:
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT username, password_hash, salt, role, display_name, ward FROM users WHERE username = ?",
                (req.username.strip().lower(),),
            ).fetchone()
            if not row or not hmac.compare_digest(_hash_password(req.password, row["salt"]), row["password_hash"]):
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

            token = secrets.token_urlsafe(24)
            conn.execute(
                "INSERT INTO sessions (token, username, role, display_name, created_at) VALUES (?, ?, ?, ?, ?)",
                (token, row["username"], row["role"], row["display_name"], _now_iso()),
            )
            conn.commit()
            return {
                "token": token,
                "username": row["username"],
                "role": row["role"],
                "display_name": row["display_name"],
                "ward": row["ward"],
            }
        finally:
            conn.close()


@app.post("/api/auth/register")
def register_citizen(req: RegisterCitizenRequest) -> Dict[str, Any]:
    uname = req.username.strip().lower()
    with _db_lock:
        conn = get_db()
        try:
            exists = conn.execute("SELECT username FROM users WHERE username = ?", (uname,)).fetchone()
            if exists:
                raise HTTPException(status_code=409, detail="Username already exists")
            salt = secrets.token_hex(8)
            phash = _hash_password(req.password, salt)
            conn.execute(
                "INSERT INTO users (username, password_hash, salt, role, display_name, ward) VALUES (?, ?, ?, 'user', ?, ?)",
                (uname, phash, salt, req.display_name.strip(), req.ward.strip()),
            )
            conn.commit()
            return {"status": "created", "username": uname, "role": "user"}
        finally:
            conn.close()


@app.post("/api/auth/logout")
def logout(user: Dict[str, Any] = Depends(_get_session)) -> Dict[str, str]:
    with _db_lock:
        conn = get_db()
        try:
            conn.execute("DELETE FROM sessions WHERE token = ?", (user["token"],))
            conn.commit()
            return {"status": "logged_out"}
        finally:
            conn.close()


@app.get("/api/auth/me")
def get_me(user: Dict[str, Any] = Depends(_get_session)) -> Dict[str, Any]:
    return {"username": user["username"], "role": user["role"], "display_name": user["display_name"]}


@app.get("/api/user/feed")
def user_feed(user: Dict[str, Any] = Depends(_get_session)) -> Dict[str, Any]:
    return sim.get_user_snapshot()


@app.get("/api/admin/state")
def admin_state(_: Dict[str, Any] = Depends(_require_admin)) -> Dict[str, Any]:
    return sim.get_admin_snapshot()


@app.post("/api/admin/step")
def admin_step(_: Dict[str, Any] = Depends(_require_admin)) -> Dict[str, Any]:
    sim.step()
    return sim.get_admin_snapshot()


@app.post("/api/admin/toggle-auto")
def admin_toggle_auto(_: Dict[str, Any] = Depends(_require_admin)) -> Dict[str, Any]:
    sim.auto_sim = not sim.auto_sim
    return {"auto_sim": sim.auto_sim}


@app.post("/api/admin/action")
def admin_action(req: TriggerActionRequest, _: Dict[str, Any] = Depends(_require_admin)) -> Dict[str, Any]:
    msg = sim.trigger_action(req.action)
    return {"message": msg, "state": sim.get_admin_snapshot()}


@app.post("/api/admin/broadcast")
def admin_broadcast(req: BroadcastNewsRequest, _: Dict[str, Any] = Depends(_require_admin)) -> Dict[str, Any]:
    with sim.lock:
        sim._push_threat_alert("FLOOD", req.severity.upper(), req.title, req.message, req.ward)
        return {"status": "broadcast_sent", "state": sim.get_admin_snapshot()}


@app.post("/api/city-brain", response_model=UnifiedCityBrainResponse)
def run_city_brain(req: CityBrainRequest) -> UnifiedCityBrainResponse:
    with sim.lock:
        max_water = round(max((d["water_level"] for d in sim.drains.values()), default=32.0), 1)
        avg_water = round(sum(d["water_level"] for d in sim.drains.values()) / max(1, len(sim.drains)), 1)
        jammed_pumps = [p for p in sim.pumps if p["jammed"]]
        running_pumps = [p for p in sim.pumps if p["running"]]
        dead_subs = [s["id"] for s in sim.substations.values() if s["status"] == "DEAD"]
        flooded_drains = [d["id"] for d in sim.drains.values() if d["water_level"] >= CRITICAL_WATER_THRESHOLD]
        high_drains = [d["id"] for d in sim.drains.values() if SAFETY_WATER_THRESHOLD <= d["water_level"] < CRITICAL_WATER_THRESHOLD]
        min_battery = round(min((s["battery_pct"] for s in sim.substations.values() if s["status"] != "DEAD"), default=0.0), 1)
        total_hyd_kw = round(sum(d["hydraulic_kw"] for d in sim.drains.values()), 2)
        total_solar_kw = round(sum(h["solar_kw"] for h in sim.solar_nodes.values() if h["status"] != "DEAD"), 1)

        live_snap = {
            "step_num": sim.step_num,
            "system_mode": sim.system_mode,
            "scada_link": sim.scada_link,
            "power_grid_online": sim.power_grid_online,
            "cloud_online": sim.cloud_online,
            "rain_mm_hr": sim.rain_mm_hr,
            "avg_water_pct": avg_water,
            "peak_water_pct": max_water,
            "seismic_mag": sim.seismic_mag,
            "seismic_pga_g": sim.seismic_pga_g,
            "running_pumps": len(running_pumps),
            "jammed_pumps": len(jammed_pumps),
            "dead_substations": dead_subs,
            "flooded_drains": flooded_drains,
            "bmtc_bus_buffer": sim.bmtc_bus_buffer,
            "bmtc_bus_deliveries": sim.bmtc_bus_deliveries,
            "power_freed_kw": sim.power_freed_kw,
            "saved_locally_waiting": sim.saved_locally_waiting,
            "last_event_banner": sim.last_event_banner,
            "client_hint": req.telemetry,
        }

    rain = float(live_snap["rain_mm_hr"])
    water = float(live_snap["peak_water_pct"])
    seismic_g = float(live_snap["seismic_pga_g"])
    prompt_lc = req.user_prompt.lower()
    is_offline = not live_snap["cloud_online"] or "offline" in prompt_lc

    if flooded_drains:
        cascade_msg = (
            f"[LOCAL EDGE BRAIN • Step #{live_snap['step_num']}] CRITICAL SURGE: {len(flooded_drains)} drains "
            f"({', '.join(flooded_drains[:5])}) >=75% (peak {water}%). Local relays tripped 230V street wires to 0V, "
            f"redirecting +{live_snap['power_freed_kw']} kW to {len(running_pumps)} active pumps without cloud commands."
        )
    elif high_drains:
        cascade_msg = (
            f"[LOCAL EDGE BRAIN • Step #{live_snap['step_num']}] RISING WATER: {len(high_drains)} drains >=55% "
            f"(peak {water}%, rain {rain} mm/hr). Edge controllers autonomously engaged {len(running_pumps)} sump pumps "
            f"and harvested {total_hyd_kw} kW hydraulic + {total_solar_kw} kW solar power."
        )
    else:
        cascade_msg = (
            f"[LOCAL EDGE BRAIN • Step #{live_snap['step_num']}] NOMINAL WATCH: Basin avg {avg_water}% (peak {water}%), "
            f"rain {rain} mm/hr, min substation battery {min_battery}%. Edge rules armed for >=55% pump start & >=75% 0V cutoff."
        )

    ops_actions = [
        f"Edge Autonomy: {len(running_pumps)}/12 pumps running; "
        + (
            f"bypass active for jammed {', '.join(p['id'] + '->' + p['backup_partner'] for p in jammed_pumps)}."
            if jammed_pumps
            else "all 12 pumps healthy (<18A nominal)."
        ),
        (
            f"Microgrid Islanding: Running on {total_solar_kw} kW ridge solar (H01/H02) + {total_hyd_kw} kW drain hydraulics "
            f"(min substation battery {min_battery}%)."
            if not live_snap["power_grid_online"]
            else f"Grid + Hybrid Assist: 11kV online alongside {total_solar_kw} kW solar & {total_hyd_kw} kW hydraulic backup."
        ),
    ]
    if dead_subs:
        ops_actions.append(f"Mesh Reroute Active: Substations {', '.join(dead_subs)} offline; neighbor drains hopped via H01/H02 to dry vaults.")

    if "forensic" in prompt_lc or "reconstruct" in prompt_lc or "fram" in prompt_lc:
        forensic_text = (
            f"Offline Forensic Buffer (Step #{live_snap['step_num']}): {live_snap['saved_locally_waiting']} events locked in SQLite WAL + "
            f"underground RCC FRAM chips, mirrored via XOR shards at V-ORR/V-HSR and queued ({live_snap['bmtc_bus_buffer']} packets) "
            "on the BMTC bus data mule for SHA-256 cloud reconciliation."
        )
    else:
        forensic_text = (
            f"Zero-Loss Local Ledger: SQLite WAL + RCC FRAM recording every state transition offline; {live_snap['bmtc_bus_buffer']} "
            f"bundles staged for BMTC bus mule ({live_snap['bmtc_bus_deliveries']} already delivered) + Dry-Vault XOR parity."
        )

    local_response = UnifiedCityBrainResponse(
        source="local-edge-brain (OFFLINE AUTONOMOUS)" if is_offline else "local-edge-brain (fallback)",
        cascade_forecast=cascade_msg,
        simulated_triggers=SimulatedTriggers(
            rain_mm_hr=max(rain, 65.0) if "cloudburst" in prompt_lc or "flood" in prompt_lc else rain,
            water_level_pct=max(water, 78.0) if "cloudburst" in prompt_lc or "flood" in prompt_lc else water,
            seismic_g=max(seismic_g, 0.24) if "quake" in prompt_lc or "seismic" in prompt_lc or "5.4" in prompt_lc else seismic_g,
            jam_pump=bool(jammed_pumps or "pump" in prompt_lc),
            cut_power=bool(not live_snap["power_grid_online"] or "blackout" in prompt_lc or "power" in prompt_lc),
        ),
        city_ops_actions=ops_actions,
        citizen_advisory=(
            f"Alert ({live_snap['system_mode']}): Peak drain water is {water}%. Stay clear of flooded underpasses and poles; "
            "proceed to dry-zone high-ground shelters V-ORR (924m) or V-HSR (921m) if water rises."
        ),
        forensic_recovery_plan=forensic_text,
        red_team_bottleneck=(
            f"Substation battery floor ({min_battery}%) and multi-node loss in {', '.join(dead_subs) if dead_subs else 'low-lying Bellandur/Ecospace'} "
            "if rainfall sustains >60 mm/hr before BMTC bus mule pickup."
        ),
        red_team_upgrade=(
            "Pre-charge substation LiFePO4 banks from ridge solar H01/H02 at >40 mm/hr rain and stagger pump pairs at 14A cap."
        ),
    )

    if is_offline:
        return local_response

    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        local_response.source = "local-edge-brain (no-api-key)"
        return local_response

    prompt = (
        f"Operator Request: {req.user_prompt}\n"
        f"Live NeroX Telemetry: {json.dumps(live_snap)}\n\n"
        "Return structured JSON covering: cascade_forecast, simulated_triggers, "
        "city_ops_actions, citizen_advisory, forensic_recovery_plan, red_team_bottleneck, and red_team_upgrade. "
        "Make the section directly matching the Operator Request especially detailed and specific to the live telemetry."
    )

    try:
        client = genai.Client(api_key=api_key)
        res = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are NeroX City Brain's resilience co-pilot for Bellandur, Ecospace, Iblur, and Agara. "
                    "Ground every statement in the provided live telemetry and NeroX thresholds (>=55% pump ON, >=75% 0V cutoff, V-ORR/V-HSR shelters)."
                ),
                response_mime_type="application/json",
                response_schema=UnifiedCityBrainResponse,
                temperature=0.35,
            ),
        )
        parsed = UnifiedCityBrainResponse.model_validate_json(res.text)
        parsed.source = "gemini-3.5-flash-lite (CLOUD SYNCED)"
        return parsed
    except Exception as exc:
        print("GEMINI_ERR:", repr(exc), flush=True)
        local_response.source = "local-edge-brain (cloud-unreachable)"
        return local_response


@app.post("/api/demo/session")
def create_demo_session(mode: str = "judge") -> Dict[str, Any]:
    """One-click judge/citizen live demo session endpoint for direct URLs (?demo=judge or ?demo=citizen)."""
    if os.environ.get("NEROX_ALLOW_DEMO_LINK", "1") != "1":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo links disabled")
    target_username = "citizen" if mode == "citizen" else "ridhima"
    with _db_lock:
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT username, role, display_name, ward FROM users WHERE username = ?",
                (target_username,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Demo account not found")
            token = secrets.token_urlsafe(24)
            conn.execute(
                "INSERT INTO sessions (token, username, role, display_name, created_at) VALUES (?, ?, ?, ?, ?)",
                (token, row["username"], row["role"], row["display_name"], _now_iso()),
            )
            conn.commit()
        finally:
            conn.close()
    if mode == "judge":
        sim.trigger_action("judge_demo")
    return {
        "token": token,
        "username": row["username"],
        "role": row["role"],
        "display_name": row["display_name"],
        "ward": row["ward"],
        "mode": mode,
    }
