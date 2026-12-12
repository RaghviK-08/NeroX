"""Cross-utility edge reflex & Contract Net kW load negotiation."""

from __future__ import annotations

from typing import Any


FLOOD_TRIP_LEVEL_PCT = 75.0
RAPID_RISE_TRIP_LEVEL_PCT = 65.0
RAPID_RISE_RATE_PCT = 3.0
MAX_PUMP_STARTS_PER_SUB_PER_TICK = 2


def compute_urgency(water_level_pct: float, rise_rate: float) -> float:
    """Weighted flood urgency score (0..100) for Contract Net bidding."""
    rate_score = min(100.0, max(0.0, rise_rate) * 18.0)
    return round(min(100.0, 0.6 * water_level_pct + 0.4 * rate_score), 1)


def run_edge_negotiation(
    subs: dict[str, dict[str, Any]],
    drains: dict[str, dict[str, Any]],
    pumps: dict[str, dict[str, Any]],
    naive_relay_mode: bool = False,
) -> list[dict[str, Any]]:
    """Run one autonomous LoRa edge reflex & Contract Net kW auction tick.

    When naive_relay_mode=True, reproduces the rejected baseline from PPT Slide 03:
    every pump snaps ON at >=70% water simultaneously without talking to the substation,
    causing an inrush current transformer brownout and leaving street feeders energized.
    """
    actions: list[dict[str, Any]] = []

    if naive_relay_mode:
        for sub in subs.values():
            if sub["status"] in ("DEAD", "CRUSHED"):
                continue
            simultaneous = 0
            for d in drains.values():
                if d["substation_id"] != sub["id"] or d["status"] != "ONLINE":
                    continue
                d["urgency"] = compute_urgency(d["water_level_pct"], d["rise_rate"])
                if d["pump_id"] and d["water_level_pct"] >= 70.0:
                    p = pumps[d["pump_id"]]
                    if p["state"] != "RUNNING":
                        simultaneous += 1
                    p["state"] = "RUNNING"
                    p["amps"] = round(p["rated_amps"] * 3.2, 1)  # 3.2x inrush spike
                    p["last_reason"] = "Naive 70% threshold relay (no grid check)"
            running_cnt = sum(
                1 for p in pumps.values() if p["substation_id"] == sub["id"] and p["state"] == "RUNNING"
            )
            inrush_kw = running_cnt * 12.0 * (2.2 if simultaneous >= 2 else 1.0)
            sub["used_kw"] = round(24.0 + inrush_kw, 1)
            if sub["used_kw"] > sub["max_kw"]:
                sub["last_action"] = f"INRUSH BROWNOUT! {sub['used_kw']}>{sub['max_kw']} kW"
                actions.append(
                    {
                        "substation_id": sub["id"],
                        "node_id": sub["id"],
                        "event_type": "INRUSH_BROWNOUT_FAULT",
                        "payload": {
                            "used_kw": sub["used_kw"],
                            "ups_cap_kw": sub["max_kw"],
                            "simultaneous_pumps": running_cnt,
                            "reason": "Naive 70% relays overloaded transformer",
                        },
                    }
                )
        return actions

    # 1. Hard safety reflex + pump stall overcurrent detection (runs independently per node)
    for drain in drains.values():
        if drain["status"] != "ONLINE":
            drain["voltage_v"] = 0.0
            continue
        sub = subs[drain["substation_id"]]
        if sub["status"] in ("DEAD", "CRUSHED"):
            drain["voltage_v"] = 0.0
            continue

        drain["urgency"] = compute_urgency(drain["water_level_pct"], drain["rise_rate"])
        drain["voltage_v"] = 230.0 if drain["feeder_state"] == "LIVE" else 0.0

        # Electrocution prevention: trip street feeder BEFORE water crests live lines
        should_trip = (
            drain["water_level_pct"] >= FLOOD_TRIP_LEVEL_PCT
            or (
                drain["water_level_pct"] >= RAPID_RISE_TRIP_LEVEL_PCT
                and drain["rise_rate"] >= RAPID_RISE_RATE_PCT
            )
        )
        if should_trip and drain["feeder_state"] == "LIVE":
            drain["feeder_state"] = "TRIPPED_FLOOD"
            drain["voltage_v"] = 0.0
            actions.append(
                {
                    "substation_id": sub["id"],
                    "node_id": drain["id"],
                    "event_type": "FEEDER_TRIP_SAFETY",
                    "payload": {
                        "reason": "Electrocution prevention before flood crest",
                        "water_pct": round(drain["water_level_pct"], 1),
                        "rise_rate": round(drain["rise_rate"], 2),
                        "voltage_v": 0.0,
                        "feeder_state": "TRIPPED_FLOOD",
                    },
                }
            )

    # Check running pumps for motor stall (high amps with zero drainage progress)
    for pump in pumps.values():
        if pump["state"] != "RUNNING":
            continue
        sub = subs[pump["substation_id"]]
        drain = drains[pump["drain_id"]]
        if sub["status"] in ("DEAD", "CRUSHED") or drain["status"] != "ONLINE":
            pump["state"] = "DEAD"
            pump["amps"] = 0.0
            continue

        if pump["inject_stall"]:
            pump["amps"] = round(pump["rated_amps"] * 1.65, 1)
            pump["stall_ticks"] += 1
        else:
            pump["amps"] = pump["rated_amps"]
            pump["stall_ticks"] = 0

        if pump["stall_ticks"] >= 2:
            pump["state"] = "STALLED_OVERCURRENT"
            pump["amps"] = 0.0
            pump["inject_stall"] = False
            pump["last_reason"] = "Cut on overcurrent stall; kW freed for bypass"
            actions.append(
                {
                    "substation_id": sub["id"],
                    "node_id": pump["id"],
                    "event_type": "PUMP_STALL_FAILOVER",
                    "payload": {
                        "drain_id": drain["id"],
                        "bypass_pump_id": pump["bypass_pump_id"],
                        "freed_kw": pump["rated_kw"],
                        "reason": "High amp draw without water drop",
                    },
                }
            )
            bypass = pumps.get(pump["bypass_pump_id"])
            if bypass and bypass["state"] == "IDLE":
                bypass["state"] = "RUNNING"
                bypass["amps"] = bypass["rated_amps"]
                bypass["last_reason"] = f"Bypass takeover from {pump['id']}"

    # 2. Contract Net kW Auction per Substation
    for sub in subs.values():
        if sub["status"] in ("DEAD", "CRUSHED"):
            sub["used_kw"] = 0.0
            continue

        sub_drains = [
            d for d in drains.values()
            if d["substation_id"] == sub["id"] and d["status"] == "ONLINE"
        ]
        # Candidate pumps for this substation (including idle bypasses if primary stalled)
        bids: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
        for d in sub_drains:
            if d["water_level_pct"] < 35.0:
                continue
            pid = d["pump_id"]
            if not pid:
                continue
            pump = pumps[pid]
            if pump["state"] == "STALLED_OVERCURRENT":
                bypass = pumps.get(pump["bypass_pump_id"])
                if bypass and bypass["state"] in ("IDLE", "RUNNING"):
                    bids.append((d["urgency"], d, bypass))
            elif pump["state"] in ("IDLE", "RUNNING"):
                bids.append((d["urgency"], d, pump))

        # Sort highest urgency first (dedup by pump id)
        bids.sort(key=lambda item: item[0], reverse=True)
        unique_bids: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
        seen_pumps: set[str] = set()
        for urg, d, p in bids:
            if p["id"] not in seen_pumps:
                unique_bids.append((urg, d, p))
                seen_pumps.add(p["id"])

        # Shed non-critical streetlights when on UPS blackout budget and high-urgency pump needs power
        max_urg = unique_bids[0][0] if unique_bids else 0.0
        if not sub["mains_online"] and max_urg >= 45.0 and not sub["streetlights_shed"]:
            sub["streetlights_shed"] = True
            sub["streetlight_kw"] = 0.0
            sub["last_action"] = "Shed streetlights (+18 kW) for flood pumps"
            actions.append(
                {
                    "substation_id": sub["id"],
                    "node_id": f"LIGHT-{sub['id']}",
                    "event_type": "STREETLIGHT_SHED",
                    "payload": {
                        "freed_kw": 18.0,
                        "top_urgency": max_urg,
                        "reason": "Contract Net load shed during blackout",
                    },
                }
            )
        elif sub["mains_online"] and sub["streetlights_shed"] and max_urg < 30.0:
            sub["streetlights_shed"] = False
            sub["streetlight_kw"] = 18.0

        base_load = 6.0 + (0.0 if sub["streetlights_shed"] else 18.0)
        available_kw = sub["max_kw"] - base_load
        allocated_kw = 0.0
        new_starts = 0
        awarded_ids: set[str] = set()

        for urg, drain, pump in unique_bids:
            if allocated_kw + pump["rated_kw"] > available_kw:
                continue
            was_running = pump["state"] == "RUNNING"
            if not was_running:
                if new_starts >= MAX_PUMP_STARTS_PER_SUB_PER_TICK:
                    # Stagger pump startups to prevent transformer inrush brownout
                    continue
                new_starts += 1
                pump["state"] = "RUNNING"
                pump["amps"] = pump["rated_amps"]
                pump["last_reason"] = f"Won Contract Net bid (urgency {urg})"
                actions.append(
                    {
                        "substation_id": sub["id"],
                        "node_id": pump["id"],
                        "event_type": "KW_TOKEN_AWARD",
                        "payload": {
                            "drain_id": drain["id"],
                            "urgency": urg,
                            "kw": pump["rated_kw"],
                            "staggered_start": new_starts,
                        },
                    }
                )
            allocated_kw += pump["rated_kw"]
            awarded_ids.add(pump["id"])

        # Stop pumps no longer needed (water < 25%) or bumped by budget
        for p in pumps.values():
            if p["substation_id"] != sub["id"]:
                continue
            if p["state"] == "RUNNING" and p["id"] not in awarded_ids:
                p["state"] = "IDLE"
                p["amps"] = 0.0
                p["last_reason"] = "Released kW token"

        sub["used_kw"] = round(base_load + allocated_kw, 1)

    return actions
