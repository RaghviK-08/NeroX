import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as gridpulse_app  # noqa: E402


class GridPulseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        gridpulse_app.init_db()
        cls.client = TestClient(gridpulse_app.app)

    def setUp(self) -> None:
        gridpulse_app.sim.reset(clear_wal=True)

    def _login(self, username: str, password: str) -> dict:
        res = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_role_based_access_control(self) -> None:
        citizen = self._login("citizen", "floodwatch2026")
        self.assertEqual(citizen["role"], "user")
        user_headers = {"Authorization": f"Bearer {citizen['token']}"}

        # User can access threat alerts & flood news feed
        feed = self.client.get("/api/user/feed", headers=user_headers)
        self.assertEqual(feed.status_code, 200)
        body = feed.json()
        self.assertIn("threat_alerts", body)
        self.assertIn("flood_news", body)
        self.assertNotIn("pumps", body)

        # User is strictly forbidden from admin telemetry and actions
        admin_attempt = self.client.get("/api/admin/state", headers=user_headers)
        self.assertEqual(admin_attempt.status_code, 403)
        action_attempt = self.client.post(
            "/api/admin/action",
            json={"action": "heavy_flood_surge"},
            headers=user_headers,
        )
        self.assertEqual(action_attempt.status_code, 403)

    def test_auto_pumping_hydraulic_power_and_flood_alert(self) -> None:
        admin = self._login("admin", "nerox2026")
        headers = {"Authorization": f"Bearer {admin['token']}"}

        res = self.client.post("/api/admin/action", json={"action": "heavy_flood_surge"}, headers=headers)
        self.assertEqual(res.status_code, 200)
        state = res.json()["state"]

        # Auto-pumps engage and street wires cut to 0V
        running_pumps = [p for p in state["pumps"] if p["running"]]
        self.assertGreater(len(running_pumps), 0)
        self.assertGreater(state["kpis"]["electrocutions_stopped"], 0)

        # Low-elevation drains harvest hydraulic pressure from floodwaters
        hydraulic_drains = [d for d in state["drains"] if d["hydraulic_kw"] > 0]
        self.assertGreater(len(hydraulic_drains), 0)

        # High-elevation solar & dry-zone vaults remain online
        self.assertTrue(all(h["status"] == "ONLINE" for h in state["solar_nodes"]))
        self.assertTrue(all(v["status"] == "ONLINE" for v in state["dry_vaults"]))

        # Citizen receives flood threat alert
        citizen = self._login("citizen", "floodwatch2026")
        feed = self.client.get("/api/user/feed", headers={"Authorization": f"Bearer {citizen['token']}"}).json()
        self.assertTrue(any(a["type"] == "FLOOD" and a["severity"] == "CRITICAL" for a in feed["threat_alerts"]))

    def test_self_healing_mesh_fram_last_node_polymer_healing_and_recovery_time(self) -> None:
        admin = self._login("admin", "nerox2026")
        headers = {"Authorization": f"Bearer {admin['token']}"}

        # Kill S02 + 6 drains -> triggers self-healing mesh rerouting + polymer auto-healing + FRAM last node
        s02_res = self.client.post("/api/admin/action", json={"action": "kill_s02"}, headers=headers)
        self.assertEqual(s02_res.status_code, 200)
        s02_state = s02_res.json()["state"]
        self.assertGreater(s02_state["kpis"]["mesh_reroutes_total"], 0)
        self.assertEqual(s02_state["kpis"]["fram_ok_count"], 24)

        # Earthquake -> triggers seismic alert + polymer auto-healing
        eq_res = self.client.post("/api/admin/action", json={"action": "earthquake"}, headers=headers)
        self.assertEqual(eq_res.status_code, 200)
        eq_state = eq_res.json()["state"]
        self.assertTrue(any(a["type"] == "EARTHQUAKE" for a in eq_state["threat_alerts"]))
        self.assertGreater(eq_state["kpis"]["healing_nodes"], 0)

        # Restore all -> enters recovery stage, advance steps until recovered, verify recovery_time_sec recorded
        self.client.post("/api/admin/action", json={"action": "restore_all"}, headers=headers)
        for _ in range(5):
            step_res = self.client.post("/api/admin/step", headers=headers)
            self.assertEqual(step_res.status_code, 200)
        final_state = step_res.json()

        recovered = [r for r in final_state["recovery_tracker"] if r["status"] == "RECOVERED"]
        self.assertGreater(len(recovered), 0)
        for node in recovered:
            self.assertIsNotNone(node["recovery_time_sec"])
            self.assertGreater(node["recovery_time_sec"], 0.0)

    def test_one_click_demo_session_links(self) -> None:
        judge_res = self.client.post("/api/demo/session?mode=judge")
        self.assertEqual(judge_res.status_code, 200)
        judge = judge_res.json()
        self.assertEqual(judge["role"], "admin")
        state = self.client.get("/api/admin/state", headers={"Authorization": f"Bearer {judge['token']}"}).json()
        self.assertGreater(state["kpis"]["mesh_reroutes_total"], 0)
        self.assertTrue(any(a["type"] == "EARTHQUAKE" for a in state["threat_alerts"]))

        cit_res = self.client.post("/api/demo/session?mode=citizen")
        self.assertEqual(cit_res.status_code, 200)
        cit = cit_res.json()
        self.assertEqual(cit["role"], "user")
        forbidden = self.client.get("/api/admin/state", headers={"Authorization": f"Bearer {cit['token']}"})
        self.assertEqual(forbidden.status_code, 403)


if __name__ == "__main__":
    unittest.main()
