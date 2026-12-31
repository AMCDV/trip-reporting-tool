"""Tests for the statistics page. Run with: make test"""

import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_app import AppTestCase

import db
import fields
import stats


def report(**changes):
    """A submitted report, as the statistics functions receive it."""
    data = {
        "committee": "[Committee A]",
        "region": "[Region A]",
        "start_date": "11/14/2026",
        "participants": "6",
        "distance": "5.5",
        "canceled": "No",
    }
    return {"data": data | changes}


# Hand-checked numbers for 2026: 4 activities, 28 people, 21.7 miles (3 activities have miles), 1 canceled.
REPORTS = [
    report(committee="Paddling", start_date="11/14/2026", participants="8", distance="5"),
    report(committee="Paddling", start_date="06/02/2026", participants="6", distance="12.5"),
    report(committee="[Committee A]", start_date="11/20/2026", participants="10", distance="4.2"),
    report(committee="[Committee A]", start_date="03/09/2026", participants="4", distance="", region="Other"),
    report(committee="[Committee A]", start_date="03/09/2025", participants="9", distance="3"),
    report(committee="[Committee A]", start_date="11/21/2026", canceled="Yes", participants="", distance=""),
]


class ParticipantRowTests(unittest.TestCase):
    def rows(self, *reports):
        return {row["name"]: (row["activities"], round(row["miles"], 1)) for row in stats.participant_rows(reports)}

    def test_miles_add_up_for_each_person(self):
        rows = self.rows(
            report(participant_names="Rivera Pat\nLee Sam", distance="5.5"),
            report(participant_names="Rivera Pat, van Dorn Casper", distance="4.2"),
            report(participant_names="pat  RIVERA\nCasper van Dorn", distance="1"),
        )
        self.assertEqual(rows, {"Rivera Pat": (3, 10.7), "van Dorn Casper": (2, 5.2), "Lee Sam": (1, 5.5)})

    def test_recognition_distance_counts(self):
        rows = self.rows(report(participant_names="Lee Sam", distance="",
                                distance_choice="Trail Work (1/2 Day): 15 Miles"))
        self.assertEqual(rows, {"Lee Sam": (1, 15.0)})

    def test_name_two_times_in_one_report_counts_once(self):
        self.assertEqual(self.rows(report(participant_names="Lee Sam\nSam Lee", distance="2")), {"Sam Lee": (1, 2.0)})

    def test_unreadable_names_are_left_out(self):
        self.assertEqual(self.rows(report(participant_names="Illegible Illegible\nIllegible Steve")), {})

    def test_year_and_canceled_reports(self):
        reports = [
            report(participant_names="Lee Sam", distance="2"),
            report(participant_names="Lee Sam", distance="3", start_date="01/02/2025"),
            report(participant_names="Lee Sam", canceled="Yes"),
        ]
        person, = stats.participant_totals(reports, 2026)
        self.assertEqual((person["year"]["activities"], person["year"]["miles"]), (1, 2.0))
        self.assertEqual((person["lifetime"]["activities"], person["lifetime"]["miles"]), (2, 5.0))

    def test_people_without_activities_in_the_year_are_last(self):
        reports = [
            report(participant_names="Lee Sam", distance="90", start_date="01/02/2025"),
            report(participant_names="Rivera Pat\nNg Kim", distance="2"),
            report(participant_names="Kim Ng", distance="3", start_date="01/02/2025"),
        ]
        people = stats.participant_totals(reports, 2026)
        self.assertEqual([person["lifetime"]["miles"] for person in people], [5.0, 2.0, 90.0])
        self.assertIsNone(people[2]["year"])

    def test_real_distance_choices_have_miles(self):
        options = tomllib.loads((Path(stats.__file__).parent / "options.toml").read_text())
        for choice in options["distance_choices"]:
            self.assertIsNotNone(fields.activity_miles({"distance_choice": choice}), choice)


class SummarizeTests(unittest.TestCase):
    def setUp(self):
        self.summary = stats.summarize(REPORTS, 2026)

    def test_totals_leave_out_canceled_and_other_years(self):
        overall = self.summary["overall"]
        self.assertEqual((overall["activities"], overall["participants"]), (4, 28))
        self.assertAlmostEqual(overall["miles"], 21.7)
        self.assertEqual(overall["with_miles"], 3)
        self.assertEqual(self.summary["canceled"], 1)

    def test_by_committee(self):
        rows = {row["name"]: row for row in self.summary["committee"]}
        self.assertEqual((rows["Paddling"]["activities"], rows["Paddling"]["participants"]), (2, 14))
        self.assertAlmostEqual(rows["Paddling"]["miles"], 17.5)
        self.assertEqual((rows["[Committee A]"]["activities"], rows["[Committee A]"]["participants"]), (2, 14))
        self.assertAlmostEqual(rows["[Committee A]"]["miles"], 4.2)

    def test_committees_are_sorted_by_activities_then_name(self):
        names = [row["name"] for row in self.summary["committee"]]
        self.assertEqual(names, ["Paddling", "[Committee A]"])  # both have 2: sorted by name

    def test_by_region(self):
        rows = {row["name"]: row["activities"] for row in self.summary["region"]}
        self.assertEqual(rows, {"[Region A]": 3, "Other": 1})

    def test_by_month_has_all_twelve_months(self):
        months = self.summary["month"]
        self.assertEqual([row["name"] for row in months][:3], ["January", "February", "March"])
        self.assertEqual(len(months), 12)
        counts = {row["name"]: row["activities"] for row in months if row["activities"]}
        self.assertEqual(counts, {"March": 1, "June": 1, "November": 2})
        self.assertEqual(sum(row["activities"] for row in months), 4)

    def test_another_year(self):
        summary = stats.summarize(REPORTS, 2025)
        self.assertEqual((summary["overall"]["activities"], summary["overall"]["participants"]), (1, 9))
        self.assertEqual(summary["canceled"], 0)

    def test_years_newest_first(self):
        self.assertEqual(stats.years_with_reports(REPORTS), [2026, 2025])

    def test_bad_or_empty_values_do_not_crash(self):
        messy = [report(start_date="not a date"), report(participants="many", distance="far"), report(region="")]
        summary = stats.summarize(messy, 2026)
        self.assertEqual(summary["overall"]["activities"], 2)  # the report with no readable date is skipped
        self.assertEqual(summary["overall"]["participants"], 6)
        self.assertEqual([row["name"] for row in summary["region"]], ["Not given", "[Region A]"])

    def test_no_reports(self):
        self.assertEqual(stats.years_with_reports([]), [])
        self.assertEqual(stats.summarize([], 2026)["overall"]["activities"], 0)


class StatisticsPageTests(AppTestCase):
    def add(self, data):
        with self.app.app_context():
            report_id = db.create_draft(self.pat_id, {})
            db.submit(report_id, data)

    def add_all(self):
        for item in REPORTS:
            self.add(item["data"])

    def test_leaders_cannot_open_the_page(self):
        self.sign_in()
        self.assertEqual(self.client.get("/stats").status_code, 403)

    def test_page_needs_sign_in(self):
        self.assertIn("/sign-in", self.client.get("/stats").location)

    def test_empty_database(self):
        self.sign_in_admin()
        page = self.client.get("/stats").get_data(as_text=True)
        self.assertIn("There are no submitted reports.", page)

    def test_page_shows_the_newest_year_by_default(self):
        self.add_all()
        self.sign_in_admin()
        page = self.client.get("/stats").get_data(as_text=True)
        self.assertIn("Totals for 2026", page)
        self.assertIn("<dt>Activities</dt><dd>4</dd>", page)
        self.assertIn("<dt>Participants</dt><dd>28</dd>", page)
        self.assertIn("<dt>Miles</dt><dd>21.7</dd>", page)
        self.assertIn("<dt>Canceled activities</dt><dd>1</dd>", page)
        self.assertIn("3 of", page)

    def test_year_selector(self):
        self.add_all()
        self.sign_in_admin()
        page = self.client.get("/stats?year=2025").get_data(as_text=True)
        self.assertIn("Totals for 2025", page)
        self.assertIn("<dt>Activities</dt><dd>1</dd>", page)
        self.assertIn('<option value="2025" selected>', page)

    def test_unknown_year_falls_back(self):
        self.add_all()
        self.sign_in_admin()
        for bad in ("1999", "abc", "-1", ""):
            page = self.client.get(f"/stats?year={bad}").get_data(as_text=True)
            self.assertIn("Totals for 2026", page, bad)

    def test_tables_show_committee_region_and_month(self):
        self.add_all()
        self.sign_in_admin()
        page = self.client.get("/stats").get_data(as_text=True)
        for text in ("by committee, 2026", "by region, 2026", "by month, 2026", "Paddling", "November", "Other"):
            self.assertIn(text, page)

    def test_no_miles_shows_a_dash_not_zero(self):
        self.add(report(distance="", participants="4")["data"])
        self.sign_in_admin()
        page = self.client.get("/stats").get_data(as_text=True)
        self.assertIn("<dt>Miles</dt><dd>—</dd>", page)
        self.assertNotIn("0.0", page)

    def test_admin_link_in_header(self):
        self.sign_in_admin()
        self.assertIn("/stats", self.client.get("/my-reports").get_data(as_text=True))
        other = self.app.test_client()
        self.sign_in(client=other)
        self.assertNotIn("/stats", other.get("/my-reports").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
