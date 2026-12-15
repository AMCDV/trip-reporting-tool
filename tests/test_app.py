"""Run with: python -m unittest discover tests"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import db
from app import create_app

LEADER = {"step": "leader", "email": "pat@example.org", "title": "Ridge hike", "start_date": "11/14/2026",
          "leader_name": "Pat Rivera", "co_leaders": "", "canceled": "No"}
DETAILS = {"step": "details", "committee": "[Committee A]", "duration_days": "1", "participants": "6",
           "region": "[Region A]", "region_other": "", "pace": "[Pace A]", "terrain": "[Terrain A]",
           "paddling_class": "", "distance": "5.5", "distance_choice": "", "report": "Good day.",
           "action": "next"}


class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = create_app({
            "TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test",
            "LEADER_ACCESS_CODE": "trail", "STAFF_PASSWORD": "staff-password",
            "DATABASE": str(Path(folder.name) / "test.db"),
        })
        # Tests use fixed lists, so edits to options.toml do not break them.
        self.app.config["OPTIONS"] = {
            "committees": ["Paddling", "[Committee A]"], "regions": ["[Region A]", "Other"],
            "paces": ["[Pace A]"], "terrains": ["[Terrain A]"], "paddling_classes": ["[Class A]"],
            "distance_choices": ["[Distance A]"], "paddling_default_distance": "",
        }
        self.client = self.app.test_client()

    def sign_in(self):
        self.client.post("/sign-in", data={"code": "trail"})

    def reports(self):
        with self.app.app_context():
            return db.submitted_reports()

    def test_code_is_required(self):
        self.assertIn("/sign-in", self.client.get("/").location)
        self.client.post("/sign-in", data={"code": "wrong"})
        self.assertIn("/sign-in", self.client.get("/").location)

    def test_full_report(self):
        self.sign_in()
        self.assertIn("/details", self.client.post("/", data=LEADER).location)
        self.assertIn("/review", self.client.post("/details", data=DETAILS).location)
        self.assertIn("/done", self.client.post("/review").location)
        self.client.post("/review")  # a double click must not make a second report
        [report] = self.reports()
        self.assertEqual(report["data"]["participants"], "6")
        self.assertNotIn("paddling_class", report["data"])

    def test_paddling_report(self):
        self.sign_in()
        self.client.post("/", data=LEADER)
        paddling = DETAILS | {"committee": "Paddling", "paddling_class": "[Class A]", "pace": "", "terrain": ""}
        self.client.post("/details", data=paddling)
        self.client.post("/review")
        self.assertNotIn("pace", self.reports()[0]["data"])

    def test_canceled_activity_skips_details(self):
        self.sign_in()
        self.assertIn("/review", self.client.post("/", data=LEADER | {"canceled": "Yes"}).location)
        self.assertIn("/done", self.client.post("/review").location)
        self.assertNotIn("report", self.reports()[0]["data"])

    def test_bad_answers_show_errors(self):
        self.sign_in()
        page = self.client.post("/", data=LEADER | {"start_date": "2026-11-14"}).get_data(as_text=True)
        self.assertIn("Enter the date as MM/DD/YYYY.", page)
        self.client.post("/", data=LEADER)
        bad = DETAILS | {"participants": "1", "region": "Other", "distance": "2.45"}
        page = self.client.post("/details", data=bad).get_data(as_text=True)
        self.assertIn("2 or more", page)
        self.assertIn("Enter the correct region.", page)
        self.assertIn("one decimal", page)

    def test_review_cannot_skip_details(self):
        self.sign_in()
        self.client.post("/", data=LEADER)
        self.assertIn("/details", self.client.post("/review").location)
        self.assertEqual(self.reports(), [])

    def test_staff_pages(self):
        self.assertIn("/staff/sign-in", self.client.get("/staff/reports.csv").location)
        self.sign_in()
        self.client.post("/", data=LEADER | {"title": "=1+1", "canceled": "Yes"})
        self.client.post("/review")
        self.client.post("/staff/sign-in", data={"password": "staff-password"})
        self.assertIn("P. Rivera", self.client.get("/staff/").get_data(as_text=True))
        self.assertIn("'=1+1", self.client.get("/staff/reports.csv").get_data(as_text=True))
        self.assertEqual(self.client.get("/staff/report/1").status_code, 200)


if __name__ == "__main__":
    unittest.main()
