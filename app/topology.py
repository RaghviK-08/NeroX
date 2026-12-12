"""Bellandur Low-Lying Ward topology: 4 substations, 24 drains, 12 pumps, 2 dry-zone vaults."""

from __future__ import annotations

from typing import Any


PERIMETER_VAULTS: list[dict[str, Any]] = [
    {"id": "V-ORR", "name": "ORR Flyover Dry Vault", "x": 180, "y": 48, "elevation_m": 918},
    {"id": "V-HSR", "name": "HSR Ridge Dry Vault", "x": 720, "y": 48, "elevation_m": 922},
]


def build_initial_substations() -> dict[str, dict[str, Any]]:
    """Create the 4 ring-main substations with coordinates and power budgets."""
    specs = [
        ("S01", "Bellandur Gate Sub", 190, 175, "V-ORR", "LOW"),
        ("S02", "Ecospace Bowl Sub", 415, 225, "V-ORR", "LOW"),
        ("S03", "Iblur Basin Sub", 615, 200, "V-HSR", "LOW"),
        ("S04", "Agara Ridge Sub", 770, 155, "V-HSR", "HIGH"),
    ]
    subs: dict[str, dict[str, Any]] = {}
    for sid, name, x, y, vault, elev in specs:
        subs[sid] = {
            "id": sid,
            "name": name,
            "x": x,
            "y": y,
            "vault_id": vault,
            "elevation": elev,
            "status": "ONLINE",  # ONLINE | UPS_AUTONOMOUS | DEAD | CRUSHED
            "battery_pct": 100.0,
            "mains_online": True,
            "max_kw": 100.0,
            "used_kw": 24.0,
            "streetlight_kw": 18.0,
            "streetlights_shed": False,
            "last_action": "Nominal mains supply",
        }
    return subs


def build_initial_drains_and_pumps() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Create 24 storm drains and 12 sump pumps linked to the 4 substations."""
    sub_ids = ["S01", "S02", "S03", "S04"]
    sub_centers = {
        "S01": (190, 290),
        "S02": (415, 340),
        "S03": (615, 315),
        "S04": (770, 275),
    }
    drains: dict[str, dict[str, Any]] = {}
    pumps: dict[str, dict[str, Any]] = {}

    pump_idx = 1
    for i in range(1, 25):
        did = f"D{i:02d}"
        sid = sub_ids[(i - 1) // 6]
        local_i = (i - 1) % 6
        cx, cy = sub_centers[sid]
        col = local_i % 3
        row = local_i // 3
        x = cx - 72 + col * 72
        y = cy + row * 72
        # Low-lying bowl drains flood faster in monsoon
        is_low_bowl = sid in ("S01", "S02", "S03") and row == 1
        base_water = 24.0 if is_low_bowl else 16.0

        pump_id = None
        if i % 2 == 1:
            pump_id = f"P{pump_idx:02d}"
            # Pair every two adjacent pumps as bypass partners
            partner_num = pump_idx + 1 if pump_idx % 2 == 1 else pump_idx - 1
            pumps[pump_id] = {
                "id": pump_id,
                "substation_id": sid,
                "drain_id": did,
                "bypass_pump_id": f"P{partner_num:02d}",
                "rated_kw": 12.0,
                "rated_amps": 18.0,
                "amps": 0.0,
                "runtime_sec": 0,
                "state": "IDLE",  # IDLE | RUNNING | STALLED_OVERCURRENT | DEAD
                "stall_ticks": 0,
                "inject_stall": False,
                "last_reason": "Standby",
            }
            pump_idx += 1

        drains[did] = {
            "id": did,
            "substation_id": sid,
            "pump_id": pump_id,
            "x": x,
            "y": y,
            "elevation": "LOW_BOWL" if is_low_bowl else "MID_SLOPE",
            "water_level_pct": base_water,
            "prev_water_pct": base_water,
            "rise_rate": 0.0,
            "urgency": 0.0,
            "voltage_v": 230.0,
            "feeder_state": "LIVE",  # LIVE | TRIPPED_FLOOD | DEAD
            "status": "ONLINE",  # ONLINE | DEAD | CRUSHED
            "battery_pct": 100.0,
            "raid_partner": f"D{((i % 24) + 1):02d}",
            "vault_id": "V-ORR" if sid in ("S01", "S02") else "V-HSR",
        }

    return drains, pumps
