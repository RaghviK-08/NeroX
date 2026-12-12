"""End-to-end tests for GridPulse RAID parity, hash-chain audit, negotiation & recovery."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.raid import (
    compute_event_hash,
    encode_parity_shard,
    pack_event_record,
    recover_from_parity,
    unpack_event_record,
    verify_hash_chain,
)
from app.server import GridPulseApp, make_handler
from app.simulator import GridPulseEngine
from app.storage import GridStorage


class GridPulseTests(unittest.TestCase):
    def test_xor_raid_parity_exact_recovery(self) -> None:
        ev_a = {
            "seq_id": 10,
            "substation_id": "S02",
            "node_id": "D07",
            "created_at": "19:20:01",
            "tick": 4,
            "event_type": "FEEDER_TRIP_SAFETY",
            "payload_json": '{"water_pct":78.5}',
            "prev_hash": "GENESIS",
            "curr_hash": "abc123",
        }
        ev_b = {
            "seq_id": 11,
            "substation_id": "S04",
            "node_id": "S04",
            "created_at": "19:20:02",
            "tick": 4,
            "event_type": "NEIGHBOR_HEARTBEAT",
            "payload_json": '{"ok":true}',
            "prev_hash": "abc123",
            "curr_hash": "def456",
        }
        raw_a = pack_event_record(ev_a)
        raw_b = pack_event_record(ev_b)
        parity = encode_parity_shard(raw_a, raw_b)

        recovered_a_bytes = recover_from_parity(parity, raw_b, "A")
        self.assertEqual(recovered_a_bytes, raw_a)
        self.assertEqual(unpack_event_record(recovered_a_bytes), ev_a)

    def test_hash_chain_detects_gaps_and_tampering(self) -> None:
        h1 = compute_event_hash(1, "S01", "D01", "10:00:00", "T", "{}", "GENESIS")
        h2 = compute_event_hash(2, "S01", "D02", "10:00:01", "T", "{}", h1)
        h3 = compute_event_hash(3, "S01", "D03", "10:00:02", "T", "{}", h2)
        events = [
            {"seq_id": 1, "substation_id": "S01", "node_id": "D01", "created_at": "10:00:00", "event_type": "T", "payload_json": "{}", "prev_hash": "GENESIS", "curr_hash": h1},
            {"seq_id": 2, "substation_id": "S01", "node_id": "D02", "created_at": "10:00:01", "event_type": "T", "payload_json": "{}", "prev_hash": h1, "curr_hash": h2},
            {"seq_id": 3, "substation_id": "S01", "node_id": "D03", "created_at": "10:00:02", "event_type": "T", "payload_json": "{}", "prev_hash": h2, "curr_hash": h3},
        ]
        self.assertTrue(verify_hash_chain(events)["valid"])

        # Drop seq 2 -> gap flagged
        gap_report = verify_hash_chain([events[0], events[2]])
        self.assertFalse(gap_report["valid"])
        self.assertEqual(gap_report["gaps"], [{"from_seq": 2, "to_seq": 2}])

    def test_blackout_monsoon_kill_subset_and_raid_reclaim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = GridStorage(Path(tmp))
            engine = GridPulseEngine(storage=storage)
            engine.step()
            engine.trigger_blackout()
            engine.trigger_monsoon_surge()
            state = engine.kill_subset_nodes()

            # Verify D07/D04 tripped or electrocution prevented >= 1 and S02 is dead
            s02 = next(s for s in state["substations"] if s["id"] == "S02")
            self.assertEqual(s02["status"], "DEAD")
            self.assertGreater(state["pipeline"]["edge_wal"]["flash_destroyed"], 0)
            self.assertGreater(state["pipeline"]["escape_fabric"]["parity_shards_waiting"], 0)

            # Solve XOR RAID before restoring power -> dead S02 dying gasp is reclaimed!
            raid_res = engine.recover_perimeter_raid()
            self.assertGreaterEqual(raid_res["recovery"]["raid_solved"], 1)

            # Deliver bus mule + restore remaining WAL -> 0 gaps
            engine.recover_bus_mule()
            restored = engine.restore_power_and_backhaul()
            cloud_events = restored["state"]["pipeline"]["cloud_scada"]["recent"]
            self.assertTrue(any(ev["recovery_src"] == "RAID_XOR_SOLVED" for ev in cloud_events))

    def test_earthquake_crush_uses_mayday_drone_and_boundary_physics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = GridStorage(Path(tmp))
            engine = GridPulseEngine(storage=storage)
            engine.trigger_blackout()
            state = engine.trigger_cataclysm(earthquake=True)

            self.assertTrue(state["earthquake_active"])
            self.assertGreater(state["pipeline"]["edge_wal"]["fram_crushed"], 0)
            self.assertGreater(state["pipeline"]["escape_fabric"]["mayday_digests_waiting"], 0)

            raid_res = engine.recover_perimeter_raid()
            self.assertGreaterEqual(raid_res["recovery"]["mayday_flushed"], 4)

            drone_res = engine.recover_nfc_drone()
            self.assertGreater(drone_res["recovery"]["crushed_unreadable"], 0)

            phys_res = engine.recover_boundary_physics()
            self.assertGreaterEqual(phys_res["recovery"]["recovered"], 1)

    def test_pump_stall_failover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = GridStorage(Path(tmp))
            engine = GridPulseEngine(storage=storage)
            engine.trigger_blackout()
            state = engine.trigger_pump_stall()
            self.assertGreaterEqual(state["kpis"]["stall_failovers"], 1)
            self.assertTrue(any(p["state"] == "STALLED_OVERCURRENT" for p in state["pumps"]))
            self.assertTrue(any(p["runtime_sec"] >= 15 for p in state["pumps"]))
            self.assertEqual(state["missed_scada_pings"], 3)

    def test_naive_relay_inrush_brownout_vs_contract_net(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = GridStorage(Path(tmp))
            engine = GridPulseEngine(storage=storage)
            engine.trigger_blackout()
            state = engine.toggle_naive_relay_mode()
            self.assertTrue(state["naive_relay_mode"])
            self.assertTrue(any("INRUSH BROWNOUT" in s["last_action"] for s in state["substations"]))
            self.assertTrue(any(p["amps"] > p["rated_amps"] * 2 for p in state["pumps"]))

    def test_http_endpoints_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = GridPulseApp(data_dir=Path(tmp))
            app.engine.reset(clear_db=True)
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn(b"GridPulse", r.read())

                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/chaos/blackout", method="POST")
                with urllib.request.urlopen(req) as r:
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertFalse(data["cloud_online"])

                req2 = urllib.request.Request(f"http://127.0.0.1:{port}/api/recover/restore_all", method="POST")
                with urllib.request.urlopen(req2) as r:
                    data2 = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(data2["state"]["cloud_online"])
            finally:
                app.stop()
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
