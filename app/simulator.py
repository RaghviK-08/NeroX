"""GridPulse Bellandur Ward physics simulator, Chaos controller & Recovery engine."""

from __future__ import annotations

import threading
from typing import Any

from .negotiator import run_edge_negotiation
from .storage import GridStorage
from .topology import (
    PERIMETER_VAULTS,
    build_initial_drains_and_pumps,
    build_initial_substations,
)


class GridPulseEngine:
    """Thread-safe simulation state, chaos injector, and multi-layer recovery controller."""

    def __init__(self, storage: GridStorage | None = None) -> None:
        self.storage = storage or GridStorage()
        self._lock = threading.RLock()
        self.reset(clear_db=False)

    def reset(self, clear_db: bool = True) -> dict[str, Any]:
        with self._lock:
            if clear_db:
                self.storage.reset_all()
            self.tick = 0
            self.auto_running = False
            self.cloud_online = True
            self.mains_online = True
            self.missed_scada_pings = 0
            self.naive_relay_mode = False
            self.rain_mm_hr = 18.0  # Normal light rain
            self.cataclysm_active = False
            self.earthquake_active = False
            self.blind_ticks: list[int] = []
            self.subs = build_initial_substations()
            self.drains, self.pumps = build_initial_drains_and_pumps()
            self.bus_mule = {
                "id": "BMTC-500D",
                "x": 90,
                "y": 115,
                "in_dead_zone": False,
                "status": "PATROL_ORR",
            }
            self.drone = {
                "id": "DRONE-01",
                "x": 720,
                "y": 48,
                "active": False,
                "status": "DOCKED_AT_HSR",
            }
            self.boundary = {
                "upstream_inflow_kl_min": 42.0,
                "downstream_outflow_kl_min": 40.0,
                "upstream_11kv_kw": 96.0,
                "fault_detected": False,
                "last_fault_tick": None,
            }
            self.lora_beams: list[dict[str, Any]] = []
            self.kpis = {
                "electrocutions_prevented": 0,
                "kw_shed_saved": 0.0,
                "stall_failovers": 0,
                "raid_reconstructed": 0,
            }
            return self.get_state()

    def step(self) -> dict[str, Any]:
        """Advance the Bellandur Ward simulation by 1 tick."""
        with self._lock:
            self.tick += 1
            self.lora_beams = []
            tick_events: list[dict[str, Any]] = []

            # Advance Bus Mule along Outer Ring Road -> Bellandur Bowl -> Exit
            self.bus_mule["x"] = 90 + ((self.tick * 95) % 760)
            self.bus_mule["in_dead_zone"] = 180 <= self.bus_mule["x"] <= 690
            self.bus_mule["status"] = (
                "HARVESTING_SHARDS" if self.bus_mule["in_dead_zone"] else "IN_4G_COVERAGE"
            )

            # Update boundary inflow/outflow gauges (outside the ward, always alive!)
            inflow = round(30.0 + self.rain_mm_hr * 1.45, 1)
            active_pump_count = sum(1 for p in self.pumps.values() if p["state"] == "RUNNING")
            outflow = round(26.0 + active_pump_count * 7.5, 1)
            self.boundary["upstream_inflow_kl_min"] = inflow
            self.boundary["downstream_outflow_kl_min"] = outflow

            # Track blind ticks if all ward nodes are dead
            all_dead = all(s["status"] in ("DEAD", "CRUSHED") for s in self.subs.values())
            if all_dead:
                self.blind_ticks.append(self.tick)
                self.boundary["upstream_11kv_kw"] = 0.0
                return self.get_state()

            # 1. Substation battery/mains update
            total_11kv = 0.0
            for sub in self.subs.values():
                if sub["status"] in ("DEAD", "CRUSHED"):
                    continue
                sub["mains_online"] = self.mains_online
                if self.mains_online:
                    sub["status"] = "ONLINE"
                    sub["max_kw"] = 100.0
                    sub["battery_pct"] = min(100.0, round(sub["battery_pct"] + 2.0, 1))
                    total_11kv += sub["used_kw"]
                else:
                    sub["status"] = "UPS_AUTONOMOUS"
                    sub["max_kw"] = 42.0  # Finite substation UPS battery cap
                    drain_pct = 0.4 + (sub["used_kw"] / 42.0) * 1.1
                    sub["battery_pct"] = max(0.0, round(sub["battery_pct"] - drain_pct, 1))
                    if sub["battery_pct"] <= 0.0:
                        sub["status"] = "DEAD"
                        sub["used_kw"] = 0.0
                        sub["last_action"] = "UPS depleted -> Dying Gasp sent"
            self.boundary["upstream_11kv_kw"] = round(total_11kv, 1)

            # 2. Drain water physics
            for drain in self.drains.values():
                if drain["status"] != "ONLINE":
                    continue
                drain["prev_water_pct"] = drain["water_level_pct"]
                bowl_mult = 1.45 if drain["elevation"] == "LOW_BOWL" else 0.95
                rain_delta = (self.rain_mm_hr / 28.0) * bowl_mult
                natural_drain = 0.65
                pump_drain = 0.0
                if drain["pump_id"]:
                    p = self.pumps[drain["pump_id"]]
                    if p["state"] == "RUNNING" and not p["inject_stall"]:
                        pump_drain = 4.6
                # Check if a bypass pump is actively draining adjacent flood
                for p in self.pumps.values():
                    if p["state"] == "RUNNING" and p["drain_id"] != drain["id"]:
                        primary = self.pumps.get(self.drains[p["drain_id"]].get("pump_id") or "")
                        if primary and primary["state"] == "STALLED_OVERCURRENT" and p["substation_id"] == drain["substation_id"]:
                            pump_drain = max(pump_drain, 2.2)

                new_level = max(5.0, min(100.0, drain["water_level_pct"] + rain_delta - natural_drain - pump_drain))
                drain["water_level_pct"] = round(new_level, 1)
                drain["rise_rate"] = round(drain["water_level_pct"] - drain["prev_water_pct"], 2)

            # 3. Run autonomous safety & Contract Net load bargaining
            actions = run_edge_negotiation(
                self.subs, self.drains, self.pumps, naive_relay_mode=self.naive_relay_mode
            )

            # Increment runtime_sec (15s per LoRa telemetry cycle) for running pumps
            for p in self.pumps.values():
                if p["state"] == "RUNNING":
                    p["runtime_sec"] += 15

            # Log key negotiation actions to Edge SQLite WAL + FRAM pill
            for act in actions:
                ev = self.storage.record_edge_event(
                    substation_id=act["substation_id"],
                    node_id=act["node_id"],
                    tick=self.tick,
                    event_type=act["event_type"],
                    payload=act["payload"],
                    save_fram_pill=True,
                    cloud_online=self.cloud_online,
                )
                tick_events.append(ev)
                if act["event_type"] == "FEEDER_TRIP_SAFETY":
                    self.kpis["electrocutions_prevented"] += 1
                elif act["event_type"] == "STREETLIGHT_SHED":
                    self.kpis["kw_shed_saved"] += float(act["payload"].get("freed_kw", 0.0))
                elif act["event_type"] == "PUMP_STALL_FAILOVER":
                    self.kpis["stall_failovers"] += 1

            # Also log periodic telemetry for highest-water drain so blackout gaps are visible
            online_drains = [d for d in self.drains.values() if d["status"] == "ONLINE"]
            if online_drains:
                top_drain = max(online_drains, key=lambda d: d["water_level_pct"])
                ev_tel = self.storage.record_edge_event(
                    substation_id=top_drain["substation_id"],
                    node_id=top_drain["id"],
                    tick=self.tick,
                    event_type="DRAIN_TELEMETRY",
                    payload={
                        "water_pct": top_drain["water_level_pct"],
                        "urgency": top_drain["urgency"],
                        "feeder": top_drain["feeder_state"],
                        "rain_mm_hr": self.rain_mm_hr,
                    },
                    save_fram_pill=True,
                    cloud_online=self.cloud_online,
                )
                tick_events.append(ev_tel)

            # 4. During blackout, scatter XOR RAID parity shards to Dry-Zone Vaults + Bus Mule
            if not self.cloud_online and tick_events:
                for idx in range(0, len(tick_events) - 1, 2):
                    ev_a = tick_events[idx]
                    ev_b = tick_events[idx + 1]
                    sub = self.subs.get(ev_a["substation_id"], {})
                    vault_id = sub.get("vault_id", "V-ORR")
                    self.storage.store_parity_pair(
                        ev_a,
                        ev_b,
                        vault_id=vault_id,
                        keep_a_at_vault=False,
                        keep_b_at_vault=True,
                    )
                    self.lora_beams.append({"from": ev_a["substation_id"], "to": vault_id, "kind": "RAID_PARITY"})

                if len(tick_events) % 2 == 1:
                    ev_tail = tick_events[-1]
                    sub = self.subs.get(ev_tail["substation_id"], {})
                    vault_id = sub.get("vault_id", "V-ORR")
                    ev_witness = self.storage.record_edge_event(
                        substation_id="S04",
                        node_id=vault_id,
                        tick=self.tick,
                        event_type="VAULT_WITNESS_ACK",
                        payload={"paired_seq": ev_tail["seq_id"], "vault": vault_id},
                        save_fram_pill=False,
                        cloud_online=False,
                    )
                    self.storage.store_parity_pair(
                        ev_tail,
                        ev_witness,
                        vault_id=vault_id,
                        keep_a_at_vault=False,
                        keep_b_at_vault=True,
                    )
                    self.lora_beams.append({"from": ev_tail["substation_id"], "to": vault_id, "kind": "RAID_PARITY"})

                if self.bus_mule["in_dead_zone"]:
                    for ev in tick_events:
                        self.storage.harvest_to_bus_mule(ev, bus_id=self.bus_mule["id"])
                elif not self.bus_mule["in_dead_zone"]:
                    # Bus exited dead zone -> auto deliver any buffered shards
                    res = self.storage.deliver_bus_mule_to_cloud()
                    if res["recovered"] > 0:
                        self.lora_beams.append({"from": "BMTC-500D", "to": "CLOUD", "kind": "MULE_DELIVERY"})

            return self.get_state()

    # ------------------------------------------------------------------
    # Chaos triggers
    # ------------------------------------------------------------------
    def trigger_blackout(self) -> dict[str, Any]:
        with self._lock:
            self.cloud_online = False
            self.mains_online = False
            self.missed_scada_pings = 3
            self.storage.record_edge_event(
                substation_id="S01",
                node_id="MESH-WATCHDOG",
                tick=self.tick,
                event_type="BLACKOUT_3_MISSED_PINGS",
                payload={"missed_pings": 3, "mains_v": 0, "mode": "UPS + LoRa 868MHz Auction"},
                save_fram_pill=True,
                cloud_online=False,
            )
            for sub in self.subs.values():
                if sub["status"] not in ("DEAD", "CRUSHED"):
                    sub["mains_online"] = False
                    sub["status"] = "UPS_AUTONOMOUS"
                    sub["max_kw"] = 42.0
                    sub["last_action"] = "3 missed pings -> UPS + LoRa Mesh"
            return self.step()

    def toggle_naive_relay_mode(self) -> dict[str, Any]:
        """Toggle rejected baseline (70% independent relays -> inrush brownout) vs GridPulse."""
        with self._lock:
            self.naive_relay_mode = not self.naive_relay_mode
            if self.naive_relay_mode:
                self.rain_mm_hr = 95.0
                for did in ("D01", "D03", "D05", "D07", "D09", "D11"):
                    if self.drains[did]["status"] == "ONLINE":
                        self.drains[did]["water_level_pct"] = max(self.drains[did]["water_level_pct"], 72.0)
            return self.step()

    def trigger_monsoon_surge(self) -> dict[str, Any]:
        with self._lock:
            self.rain_mm_hr = 95.0
            # Spike low-bowl drains toward flash flood threshold
            for did in ("D04", "D07", "D10", "D11", "D16"):
                d = self.drains[did]
                if d["status"] == "ONLINE":
                    d["water_level_pct"] = max(d["water_level_pct"], 71.0)
            return self.step()

    def trigger_pump_stall(self) -> dict[str, Any]:
        with self._lock:
            target = None
            for p in self.pumps.values():
                if p["state"] == "RUNNING":
                    target = p
                    break
            if target is None:
                # Start P04 on D07 if none running yet
                target = self.pumps["P04"]
                self.drains[target["drain_id"]]["water_level_pct"] = max(
                    self.drains[target["drain_id"]]["water_level_pct"], 68.0
                )
                target["state"] = "RUNNING"
                target["amps"] = target["rated_amps"]
            target["inject_stall"] = True
            self.step()
            return self.step()

    def kill_subset_nodes(self) -> dict[str, Any]:
        """Kill Substation S02 + Drains D07-D12 completely (0% power, flash wiped)."""
        with self._lock:
            self.cloud_online = False
            # Ensure S02 has at least one fresh event paired with S01/D01 before dying
            if self.subs["S02"]["status"] != "DEAD":
                ev_dead = self.storage.record_edge_event(
                    substation_id="S02",
                    node_id="S02",
                    tick=self.tick,
                    event_type="NODE_DYING_GASP",
                    payload={"reason": "S02 UPS shorted in floodwater", "battery_pct": 0.0},
                    save_fram_pill=True,
                    cloud_online=False,
                )
                ev_partner = self.storage.record_edge_event(
                    substation_id="S04",
                    node_id="S04",
                    tick=self.tick,
                    event_type="NEIGHBOR_HEARTBEAT",
                    payload={"witness_for": "S02", "vault": "V-ORR"},
                    save_fram_pill=True,
                    cloud_online=False,
                )
                self.storage.store_parity_pair(
                    ev_dead, ev_partner, vault_id="V-ORR", keep_a_at_vault=False, keep_b_at_vault=True
                )

            dead_ids = ["S02"] + [f"D{i:02d}" for i in range(7, 13)] + ["P04", "P05", "P06"]
            self.subs["S02"]["status"] = "DEAD"
            self.subs["S02"]["battery_pct"] = 0.0
            self.subs["S02"]["used_kw"] = 0.0
            self.subs["S02"]["last_action"] = "DEAD (0% power) - Escaped via RAID Parity!"
            for i in range(7, 13):
                did = f"D{i:02d}"
                self.drains[did]["status"] = "DEAD"
                self.drains[did]["battery_pct"] = 0.0
                self.drains[did]["feeder_state"] = "DEAD"
            for pid in ("P04", "P05", "P06"):
                self.pumps[pid]["state"] = "DEAD"
                self.pumps[pid]["amps"] = 0.0

            self.storage.destroy_node_storage(dead_ids, crush_fram=False)
            self.boundary["fault_detected"] = True
            self.boundary["last_fault_tick"] = self.tick
            return self.get_state()

    def trigger_cataclysm(self, earthquake: bool = False) -> dict[str, Any]:
        """Destroy ALL 24 drains + ALL 4 substations (with optional earthquake FRAM crush)."""
        with self._lock:
            self.cloud_online = False
            self.mains_online = False
            self.cataclysm_active = True
            self.earthquake_active = earthquake
            self.tick += 1

            # Fire P-Wave Mayday Burst outward to Dry-Zone Vaults before physical destruction!
            for sid, sub in self.subs.items():
                if sub["status"] in ("DEAD", "CRUSHED"):
                    continue
                ev = self.storage.record_edge_event(
                    substation_id=sid,
                    node_id=sid,
                    tick=self.tick,
                    event_type="PWAVE_MAYDAY_BURST" if earthquake else "CATACLYSM_DYING_GASP",
                    payload={
                        "trigger": "MEMS P-wave seismic alert" if earthquake else "Total ward flood surge",
                        "escaped_to": sub["vault_id"],
                        "used_kw_before_drop": sub["used_kw"],
                    },
                    save_fram_pill=True,
                    cloud_online=False,
                )
                self.storage.store_mayday_digest(ev, vault_id=sub["vault_id"])
                self.lora_beams.append({"from": sid, "to": sub["vault_id"], "kind": "PWAVE_MAYDAY"})

            new_state = "CRUSHED" if earthquake else "DEAD"
            all_ids: list[str] = []
            for sid, sub in self.subs.items():
                sub["status"] = new_state
                sub["battery_pct"] = 0.0
                sub["mains_online"] = False
                sub["used_kw"] = 0.0
                sub["last_action"] = (
                    "CRUSHED BY QUAKE (Mayday escaped)" if earthquake else "SUBMERGED / DEAD (FRAM + Vault intact)"
                )
                all_ids.append(sid)

            for did, d in self.drains.items():
                d["status"] = new_state
                d["battery_pct"] = 0.0
                d["feeder_state"] = "DEAD"
                all_ids.append(did)

            for pid, p in self.pumps.items():
                p["state"] = "DEAD"
                p["amps"] = 0.0
                all_ids.append(pid)

            # In earthquake mode, crush local flash AND half of FRAM pills
            crush_ids = all_ids[: len(all_ids) // 2 + 2] if earthquake else []
            self.storage.destroy_node_storage(all_ids, crush_fram=False)
            if crush_ids:
                self.storage.destroy_node_storage(crush_ids, crush_fram=True)

            self.boundary["fault_detected"] = True
            self.boundary["last_fault_tick"] = self.tick
            self.boundary["upstream_11kv_kw"] = 0.0
            self.blind_ticks.append(self.tick)
            return self.get_state()

    # ------------------------------------------------------------------
    # Multi-layer recovery actions
    # ------------------------------------------------------------------
    def recover_perimeter_raid(self) -> dict[str, Any]:
        with self._lock:
            res = self.storage.reclaim_from_perimeter_raid()
            self.kpis["raid_reconstructed"] += int(res.get("raid_solved", 0))
            return {"recovery": res, "state": self.get_state()}

    def recover_bus_mule(self) -> dict[str, Any]:
        with self._lock:
            self.bus_mule["x"] = 790
            self.bus_mule["in_dead_zone"] = False
            self.bus_mule["status"] = "DELIVERED_TO_CLOUD"
            res = self.storage.deliver_bus_mule_to_cloud()
            return {"recovery": res, "state": self.get_state()}

    def recover_nfc_drone(self) -> dict[str, Any]:
        with self._lock:
            self.drone["active"] = True
            self.drone["x"] = 415
            self.drone["y"] = 240
            self.drone["status"] = "NFC_SCANNING_DEAD_WARD"
            res = self.storage.harvest_fram_via_nfc_drone()
            return {"recovery": res, "state": self.get_state()}

    def recover_boundary_physics(self) -> dict[str, Any]:
        with self._lock:
            if not self.blind_ticks:
                ticks_to_fill = [self.tick]
            else:
                ticks_to_fill = sorted(set(self.blind_ticks))

            inferred_events: list[dict[str, Any]] = []
            for idx, t in enumerate(ticks_to_fill):
                net_inflow = round(
                    self.boundary["upstream_inflow_kl_min"] - self.boundary["downstream_outflow_kl_min"],
                    1,
                )
                synth_seq = 1_000_000 + t * 10 + idx
                inferred_events.append(
                    {
                        "seq_id": synth_seq,
                        "substation_id": "BOUNDARY",
                        "node_id": "HYDRO-ELEC-TWIN",
                        "created_at": "INFERRED",
                        "tick": t,
                        "event_type": "BOUNDARY_PHYSICS_FILL",
                        "payload_json": (
                            f'{{"net_accumulation_kl_min":{net_inflow},'
                            f'"upstream_11kv_kw":{self.boundary["upstream_11kv_kw"]},'
                            f'"confidence":"88%","method":"Mass+Energy Conservation"}}'
                        ),
                        "prev_hash": "BOUNDARY_EST",
                        "curr_hash": "BOUNDARY_EST",
                    }
                )
            res = self.storage.record_boundary_physics_fill(inferred_events)
            self.blind_ticks = []
            return {"recovery": res, "state": self.get_state()}

    def restore_power_and_backhaul(self) -> dict[str, Any]:
        with self._lock:
            self.cloud_online = True
            self.mains_online = True
            self.missed_scada_pings = 0
            self.naive_relay_mode = False
            self.rain_mm_hr = 18.0
            self.cataclysm_active = False
            self.earthquake_active = False
            self.drone["active"] = False
            self.drone["x"] = 720
            self.drone["y"] = 48
            self.drone["status"] = "DOCKED_AT_HSR"

            for sub in self.subs.values():
                sub["status"] = "ONLINE"
                sub["mains_online"] = True
                sub["max_kw"] = 100.0
                sub["battery_pct"] = max(sub["battery_pct"], 80.0)
                sub["streetlights_shed"] = False
                sub["streetlight_kw"] = 18.0
                sub["last_action"] = "Power & Backhaul restored"
            for d in self.drains.values():
                d["status"] = "ONLINE"
                d["battery_pct"] = max(d["battery_pct"], 80.0)
                if d["water_level_pct"] < 65.0:
                    d["feeder_state"] = "LIVE"
            for p in self.pumps.values():
                if p["state"] == "DEAD":
                    p["state"] = "IDLE"

            res_wal = self.storage.sync_pending_from_edge()
            res_raid = self.storage.reclaim_from_perimeter_raid()
            res_mule = self.storage.deliver_bus_mule_to_cloud()
            return {
                "recovery": {
                    "wal": res_wal,
                    "raid": res_raid,
                    "mule": res_mule,
                },
                "state": self.get_state(),
            }

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            pipeline = self.storage.get_pipeline_snapshot()
            return {
                "tick": self.tick,
                "auto_running": self.auto_running,
                "cloud_online": self.cloud_online,
                "mains_online": self.mains_online,
                "missed_scada_pings": self.missed_scada_pings,
                "naive_relay_mode": self.naive_relay_mode,
                "rain_mm_hr": self.rain_mm_hr,
                "cataclysm_active": self.cataclysm_active,
                "earthquake_active": self.earthquake_active,
                "blind_ticks": list(self.blind_ticks),
                "substations": list(self.subs.values()),
                "drains": list(self.drains.values()),
                "pumps": list(self.pumps.values()),
                "vaults": PERIMETER_VAULTS,
                "bus_mule": dict(self.bus_mule),
                "drone": dict(self.drone),
                "boundary": dict(self.boundary),
                "lora_beams": list(self.lora_beams),
                "kpis": dict(self.kpis),
                "pipeline": pipeline,
            }
