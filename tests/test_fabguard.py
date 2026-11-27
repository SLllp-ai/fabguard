import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app


class FabGuardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_fabguard.db")
        self.app = create_app(db_path=self.db_path)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_index_and_dashboard_seeded(self) -> None:
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("FabGuard", res.get_data(as_text=True))

        dash = self.client.get("/api/dashboard").get_json()
        self.assertEqual(dash["summary"]["total"], 6)
        self.assertGreaterEqual(dash["summary"]["active_alerts"], 1)

    def test_inject_anomaly_creates_fault_and_updates_status(self) -> None:
        res = self.client.post(
            "/api/simulate/inject",
            json={"equipment_id": "LITHO-01", "fault_type": "vib", "severity": "嚴重"},
        )
        self.assertEqual(res.status_code, 201 if res.status_code == 201 else 200)
        data = res.get_json()
        self.assertEqual(data["result"]["status"], "嚴重故障")
        self.assertTrue(len(data["result"]["created_faults"]) >= 1)

        faults = self.client.get("/api/faults?equipment_id=LITHO-01&status=待處理").get_json()["faults"]
        self.assertEqual(len(faults), 1)
        self.assertEqual(faults[0]["anomaly_type"], "震動異常")

    def test_maintenance_lifecycle_resolves_fault_and_restores_equipment(self) -> None:
        # Inject warning on PVD-01
        self.client.post(
            "/api/simulate/inject",
            json={"equipment_id": "PVD-01", "fault_type": "press", "severity": "預警"},
        )
        faults = self.client.get("/api/faults?equipment_id=PVD-01&status=待處理").get_json()["faults"]
        self.assertEqual(len(faults), 1)
        fault_id = faults[0]["id"]

        # Create in-progress maintenance ticket
        create_res = self.client.post(
            "/api/maintenance",
            json={
                "equipment_id": "PVD-01",
                "fault_id": fault_id,
                "engineer": "測試工程師",
                "fault_cause": "MFC 漂移",
                "repair_action": "重新校正 MFC",
                "downtime_minutes": 45,
                "status": "進行中",
            },
        )
        self.assertEqual(create_res.status_code, 201)
        log_id = create_res.get_json()["maintenance"]["id"]

        eq_list = self.client.get("/api/equipment").get_json()["equipment"]
        pvd = next(e for e in eq_list if e["id"] == "PVD-01")
        self.assertEqual(pvd["status"], "維修中")

        # Complete maintenance
        patch_res = self.client.patch(
            f"/api/maintenance/{log_id}",
            json={"status": "已完成", "downtime_minutes": 50, "notes": "測試完成"},
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.get_json()["maintenance"]["status"], "已完成")

        eq_list_after = self.client.get("/api/equipment").get_json()["equipment"]
        pvd_after = next(e for e in eq_list_after if e["id"] == "PVD-01")
        self.assertEqual(pvd_after["status"], "正常運作")

        fault_after = self.client.get("/api/faults?equipment_id=PVD-01&status=已解決").get_json()["faults"]
        self.assertTrue(any(f["id"] == fault_id for f in fault_after))

    def test_thresholds_update_and_validation(self) -> None:
        bad = self.client.put(
            "/api/equipment/CVD-01/thresholds",
            json={
                "temp_warn": 430,
                "temp_crit": 420,
                "vib_warn": 1.5,
                "vib_crit": 2.8,
                "press_warn_delta": 0.7,
                "press_crit_delta": 1.4,
            },
        )
        self.assertEqual(bad.status_code, 400)

        good = self.client.put(
            "/api/equipment/CVD-01/thresholds",
            json={
                "temp_warn": 398,
                "temp_crit": 418,
                "vib_warn": 1.4,
                "vib_crit": 2.6,
                "press_warn_delta": 0.6,
                "press_crit_delta": 1.3,
            },
        )
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.get_json()["equipment"]["temp_warn"], 398.0)

    def test_simulation_tick_and_analytics(self) -> None:
        tick = self.client.post("/api/simulate/tick")
        self.assertEqual(tick.status_code, 200)
        self.assertEqual(len(tick.get_json()["results"]), 6)

        analytics = self.client.get("/api/analytics")
        self.assertEqual(analytics.status_code, 200)
        ana = analytics.get_json()
        self.assertIn("kpis", ana)
        self.assertGreaterEqual(ana["kpis"]["total_faults"], 1)
        self.assertGreaterEqual(len(ana["by_equipment"]), 6)


if __name__ == "__main__":
    unittest.main()
