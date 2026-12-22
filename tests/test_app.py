"""Run with: make test   (or: python -m unittest discover tests)"""

import logging
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth
import db
from app import create_app

logging.getLogger("app").setLevel(logging.ERROR)  # hide the placeholder-list warning in test output

LEADER = {
    "step": "leader",
    "email": "pat@example.org",
    "title": "Ridge hike",
    "start_date": "11/14/2026",
    "leader_name": "Pat Rivera",
    "co_leaders": "",
    "canceled": "No",
}
DETAILS = {
    "step": "details",
    "committee": "[Committee A]",
    "duration_days": "1",
    "participants": "6",
    "region": "[Region A]",
    "region_other": "",
    "pace": "[Pace A]",
    "terrain": "[Terrain A]",
    "paddling_class": "",
    "distance_type": "Custom",
    "distance": "5.5",
    "distance_choice": "",
    "report": "Good day.",
    "action": "next",
}
PASSWORD_PATTERN = re.compile(r"[a-z0-9]{4}(?:-[a-z0-9]{4}){3}")


class AppTestCase(unittest.TestCase):
    """Makes a fresh app and database for each test, with one admin and two leaders."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Values from the real shell must not make extra accounts in the tests.
        env = mock.patch.dict("os.environ")
        env.start()
        self.addCleanup(env.stop)
        for name in ("ADMIN_EMAIL", "ADMIN_NAME", "ADMIN_PASSWORD"):
            os.environ.pop(name, None)
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SECRET_KEY": "test",
                "DATABASE": str(Path(folder.name) / "test.db"),
            }
        )
        # Tests use fixed lists, so edits to options.toml do not break them.
        self.app.config["OPTIONS"] = {
            "committees": ["Paddling", "[Committee A]"],
            "regions": ["[Region A]", "Other"],
            "paces": ["[Pace A]"],
            "terrains": ["[Terrain A]"],
            "paddling_classes": ["[Class A]"],
            "distance_choices": ["[Distance A]"],
            "paddling_default_distance": "",
        }
        auth._failures.clear()
        with self.app.app_context():
            self.admin_id = db.create_user("boss@example.org", "Boss Admin", "admin-password-1", "admin")
            self.pat_id = db.create_user("pat@example.org", "Pat Rivera", "leader-password-1")
            self.sam_id = db.create_user("sam@example.org", "Sam Lee", "leader-password-2")
        self.client = self.app.test_client()

    def sign_in(self, email="pat@example.org", password="leader-password-1", client=None):
        return (client or self.client).post("/sign-in", data={"email": email, "password": password})

    def sign_in_admin(self):
        return self.sign_in("boss@example.org", "admin-password-1")

    def reports(self):
        with self.app.app_context():
            return db.submitted_reports()

    def file_report(self, client=None):
        client = client or self.client
        client.post("/trip-report", data=LEADER)
        client.post("/trip-report/details", data=DETAILS)
        return client.post("/trip-report/review")


class SignInTests(AppTestCase):
    def test_pages_need_sign_in(self):
        for path in ("/", "/trip-report", "/trip-report/details", "/my-reports", "/users", "/account/password"):
            self.assertIn("/sign-in", self.client.get(path).location, path)

    def test_favicon_works_without_sign_in(self):
        page = self.client.get("/sign-in").get_data(as_text=True)
        for name in ("favicon.ico", "favicon-32.png", "apple-touch-icon.png"):
            self.assertIn(f"/static/{name}", page)
            reply = self.client.get(f"/static/{name}")
            self.assertEqual(reply.status_code, 200, name)
            reply.close()

    def test_wrong_password_and_unknown_email_look_the_same(self):
        wrong = self.sign_in(password="not-the-password").get_data(as_text=True)
        unknown = self.sign_in(email="nobody@example.org").get_data(as_text=True)
        self.assertIn("The email address or password is not correct.", wrong)
        self.assertIn("The email address or password is not correct.", unknown)
        self.assertIn("/sign-in", self.client.get("/").location)

    def test_email_ignores_upper_and_lower_case(self):
        self.assertIn("/", self.sign_in(email="PAT@Example.ORG").location)
        self.assertEqual(self.client.get("/my-reports").status_code, 200)

    def test_empty_fields(self):
        self.assertIn("Enter your email address and password.", self.sign_in("", "").get_data(as_text=True))

    def test_each_role_goes_to_its_own_page(self):
        self.assertTrue(self.sign_in().location.endswith("/my-reports"))
        other = self.app.test_client()
        self.assertTrue(self.sign_in("boss@example.org", "admin-password-1", other).location.endswith("/"))

    def test_sign_out(self):
        self.sign_in()
        self.assertEqual(self.client.get("/my-reports").status_code, 200)
        self.client.post("/sign-out")
        self.assertIn("/sign-in", self.client.get("/").location)

    def test_new_sign_in_clears_the_old_draft(self):
        self.sign_in()
        self.client.post("/trip-report", data=LEADER)
        self.sign_in("sam@example.org", "leader-password-2")
        with self.client.session_transaction() as session:
            self.assertNotIn("draft_id", session)

    def test_disabled_account_loses_access_at_once(self):
        self.sign_in()
        self.assertEqual(self.client.get("/my-reports").status_code, 200)
        with self.app.app_context():
            db.set_active(self.pat_id, False)
        self.assertIn("/sign-in", self.client.get("/").location)
        self.assertIn("not correct", self.sign_in().get_data(as_text=True))

    def test_too_many_wrong_passwords_block_the_address(self):
        for _ in range(auth.MAX_FAILURES):
            self.sign_in(password="wrong")
        page = self.sign_in().get_data(as_text=True)  # the right password, but blocked
        self.assertIn("Too many wrong passwords", page)
        self.assertIn("/sign-in", self.client.get("/").location)

    def test_old_failures_do_not_block(self):
        auth._failures["pat@example.org"] = [time.monotonic() - auth.WINDOW_SECONDS - 5] * auth.MAX_FAILURES
        self.assertTrue(self.sign_in().location.endswith("/my-reports"))

    def test_sign_in_needs_the_csrf_token_when_checks_are_on(self):
        app = create_app({"TESTING": True, "SECRET_KEY": "x", "DATABASE": self.app.config["DATABASE"]})
        reply = app.test_client().post("/sign-in", data={"email": "pat@example.org", "password": "x"})
        self.assertEqual(reply.status_code, 400)
        self.assertIn("This page expired", reply.get_data(as_text=True))


class ChangePasswordTests(AppTestCase):
    def change(self, current="leader-password-1", new="a-new-password-1", again=None):
        return self.client.post(
            "/account/password",
            data={
                "current_password": current,
                "new_password": new,
                "new_password_again": again or new,
            },
        ).get_data(as_text=True)

    def test_change_password(self):
        self.sign_in()
        self.assertIn("Password saved.", self.change())
        other = self.app.test_client()
        self.assertIn("not correct", self.sign_in(client=other).get_data(as_text=True))
        self.assertTrue(self.sign_in(password="a-new-password-1", client=other).location.endswith("/my-reports"))

    def test_mistakes_are_refused(self):
        self.sign_in()
        self.assertIn("current password is not correct", self.change(current="wrong"))
        self.assertIn("do not match", self.change(again="something-else-1"))
        self.assertIn("12 characters or more", self.change(new="short", again="short"))
        other = self.app.test_client()
        self.assertTrue(self.sign_in(client=other).location.endswith("/my-reports"))  # the old password still works

    def test_page_needs_sign_in(self):
        self.assertIn("/sign-in", self.client.post("/account/password", data={}).location)


class ReportTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_first_page_starts_with_the_account_details(self):
        page = self.client.get("/trip-report").get_data(as_text=True)
        self.assertIn('value="pat@example.org"', page)
        self.assertIn('value="Pat Rivera"', page)

    def test_full_report(self):
        self.assertIn("/trip-report/details", self.client.post("/trip-report", data=LEADER).location)
        self.assertIn("/trip-report/review", self.client.post("/trip-report/details", data=DETAILS).location)
        self.assertIn("/trip-report/done", self.client.post("/trip-report/review").location)
        self.client.post("/trip-report/review")  # a double click must not make a second report
        [report] = self.reports()
        self.assertEqual(report["data"]["participants"], "6")
        self.assertEqual(report["user_id"], self.pat_id)
        self.assertNotIn("paddling_class", report["data"])
        self.assertIn(report["record_id"], self.client.get("/trip-report/done").get_data(as_text=True))

    def test_review_groups_answers_in_sections(self):
        self.client.post("/trip-report", data=LEADER)
        self.client.post("/trip-report/details", data=DETAILS)
        page = self.client.get("/trip-report/review").get_data(as_text=True)
        leader, details = page.split('id="sec-details"')
        self.assertIn('href="/trip-report"', leader)  # Edit link for the leader section
        self.assertIn("Activity leader name", leader)
        self.assertNotIn("Number of participants", leader)
        self.assertIn('href="/trip-report/details"', details)
        self.assertIn("Number of participants", details)

    def test_canceled_review_has_no_details_section(self):
        self.client.post("/trip-report", data=LEADER | {"canceled": "Yes"})
        page = self.client.get("/trip-report/review").get_data(as_text=True)
        self.assertIn('id="sec-leader"', page)
        self.assertNotIn('id="sec-details"', page)

    def test_fixed_distance_keeps_only_the_guideline_choice(self):
        self.client.post("/trip-report", data=LEADER)
        page = self.client.post("/trip-report/details", data=DETAILS | {"distance_type": "Fixed"}).get_data(as_text=True)
        self.assertIn("Select a distance from the guidelines.", page)
        fixed = DETAILS | {"distance_type": "Fixed", "distance_choice": "[Distance A]"}
        self.assertIn("/trip-report/review", self.client.post("/trip-report/details", data=fixed).location)
        self.client.post("/trip-report/review")
        data = self.reports()[0]["data"]
        self.assertEqual((data["distance_type"], data["distance_choice"]), ("Fixed", "[Distance A]"))
        self.assertNotIn("distance", data)  # the typed miles are not kept

    def test_custom_distance_needs_the_miles(self):
        self.client.post("/trip-report", data=LEADER)
        page = self.client.post("/trip-report/details", data=DETAILS | {"distance": ""}).get_data(as_text=True)
        self.assertIn("Enter the distance in miles.", page)
        page = self.client.post("/trip-report/details", data=DETAILS | {"distance_type": ""}).get_data(as_text=True)
        self.assertIn("Select how you want to give the distance.", page)

    def test_save_draft_stays_on_the_page_without_errors(self):
        self.client.post("/trip-report", data=LEADER)
        reply = self.client.post("/trip-report/details", data=DETAILS | {"participants": "1", "action": "save"})
        self.assertIn("/trip-report/details?saved=1", reply.location)
        page = self.client.get(reply.location).get_data(as_text=True)
        self.assertIn("Draft saved", page)
        self.assertIn('value="1"', page)
        self.assertNotIn("error-summary", page)

    def test_clear_form_asks_first(self):
        self.client.post("/trip-report", data=LEADER)
        reply = self.client.post("/trip-report/details", data=DETAILS | {"action": "clear"})
        self.assertIn("/trip-report/clear?step=details", reply.location)
        page = self.client.get(reply.location).get_data(as_text=True)
        self.assertIn("Clear the Activity details page", page)
        self.assertIn("Delete draft", page)
        self.assertIn("deletes the draft “Ridge hike” and all its answers", page)
        self.assertIn("Good day.", self.client.get("/trip-report/details").get_data(as_text=True))  # nothing cleared yet

    def test_clear_one_page_keeps_the_other_answers(self):
        self.client.post("/trip-report", data=LEADER | {"email": "other@example.org"})
        self.client.post("/trip-report/details", data=DETAILS)
        self.client.post("/trip-report/clear", data={"step": "details", "choice": "page"})
        self.assertNotIn("Good day.", self.client.get("/trip-report/details").get_data(as_text=True))
        self.assertIn("Ridge hike", self.client.get("/trip-report").get_data(as_text=True))
        self.client.post("/trip-report/clear", data={"step": "leader", "choice": "page"})
        page = self.client.get("/trip-report").get_data(as_text=True)
        self.assertNotIn("Ridge hike", page)
        self.assertIn('value="pat@example.org"', page)  # the account email comes back

    def test_delete_draft_from_the_form(self):
        self.client.post("/trip-report", data=LEADER)
        self.client.post("/trip-report/details", data=DETAILS)
        reply = self.client.post("/trip-report/clear", data={"step": "details", "choice": "delete"})
        self.assertIn("/my-reports?deleted=1", reply.location)
        self.assertIn("Draft deleted.", self.client.get(reply.location).get_data(as_text=True))
        self.assertNotIn("Ridge hike", self.client.get("/trip-report").get_data(as_text=True))
        self.assertTrue(self.client.get("/trip-report/details").location.endswith("/trip-report"))  # no draft now

    def test_save_state_is_in_the_action_bar(self):
        page = self.client.get("/trip-report").get_data(as_text=True)
        header, rest = page.split("</header>")
        self.assertNotIn('id="save-state"', header)
        self.assertIn('id="save-state"', rest.split('class="action-bar"')[1])

    def test_header_shows_the_role(self):
        page = self.client.get("/trip-report").get_data(as_text=True)
        self.assertIn("Activity leader", page)
        self.assertNotIn("Admin tools", page)  # leaders do not see the admin navigation

    def test_admin_navigation_marks_the_current_area(self):
        self.client.post("/sign-out")
        self.sign_in_admin()
        form = self.client.get("/trip-report").get_data(as_text=True)
        self.assertIn("Admin tools", form)
        self.assertIn('href="/trip-report" aria-current="page"', form)
        mine = self.client.get("/my-reports").get_data(as_text=True)
        self.assertIn('href="/my-reports" aria-current="page"', mine)
        self.assertNotIn('href="/trip-report" aria-current="page"', mine)
        users = self.client.get("/users").get_data(as_text=True)
        self.assertIn('href="/users" aria-current="page"', users)
        self.assertNotIn('href="/trip-report" aria-current="page"', users)

    def test_paddling_report(self):
        self.client.post("/trip-report", data=LEADER)
        paddling = DETAILS | {"committee": "Paddling", "paddling_class": "[Class A]", "pace": "", "terrain": ""}
        self.client.post("/trip-report/details", data=paddling)
        self.client.post("/trip-report/review")
        self.assertNotIn("pace", self.reports()[0]["data"])

    def test_canceled_activity_skips_details(self):
        self.assertIn("/trip-report/review", self.client.post("/trip-report", data=LEADER | {"canceled": "Yes"}).location)
        self.assertIn("/trip-report/done", self.client.post("/trip-report/review").location)
        self.assertNotIn("report", self.reports()[0]["data"])

    def test_bad_answers_show_errors(self):
        page = self.client.post("/trip-report", data=LEADER | {"start_date": "2026-11-14"}).get_data(as_text=True)
        self.assertIn("Enter the date as MM/DD/YYYY.", page)
        self.client.post("/trip-report", data=LEADER)
        bad = DETAILS | {"participants": "1", "region": "Other", "distance": "2.45"}
        page = self.client.post("/trip-report/details", data=bad).get_data(as_text=True)
        self.assertIn("2 or more", page)
        self.assertIn("Enter the correct region.", page)
        self.assertIn("one decimal", page)

    def test_review_cannot_skip_details(self):
        self.client.post("/trip-report", data=LEADER)
        self.assertIn("/trip-report/details", self.client.post("/trip-report/review").location)
        self.assertEqual(self.reports(), [])

    def test_a_draft_belongs_to_one_account(self):
        self.client.post("/trip-report", data=LEADER)
        with self.client.session_transaction() as session:
            pat_draft = session["draft_id"]
        sam = self.app.test_client()
        self.sign_in("sam@example.org", "leader-password-2", sam)
        with sam.session_transaction() as session:  # Sam tries to use Pat's draft
            session["draft_id"] = pat_draft
        self.assertTrue(sam.get("/trip-report/details").location.endswith("/trip-report"))  # no draft for Sam: back to step 1
        self.assertNotIn("pat@example.org", sam.get("/trip-report").get_data(as_text=True))
        sam.post("/trip-report/review")
        self.assertEqual(self.reports(), [])
        with self.app.app_context():
            self.assertEqual(db.get(pat_draft)["status"], "draft")

    def test_a_finished_report_belongs_to_one_account(self):
        self.file_report()
        with self.client.session_transaction() as session:
            done_id = session["done_id"]
        sam = self.app.test_client()
        self.sign_in("sam@example.org", "leader-password-2", sam)
        with sam.session_transaction() as session:
            session["done_id"] = done_id
        self.assertNotIn("REC-", sam.get("/trip-report/done", follow_redirects=True).get_data(as_text=True))


class MyReportsTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def draft_ids(self):
        return [report["id"] for report in self.all_reports() if report["status"] == "draft"]

    def all_reports(self):
        with self.app.app_context():
            return db.reports_for_user(self.pat_id)

    def test_home_goes_to_my_reports(self):
        self.assertTrue(self.client.get("/").location.endswith("/my-reports"))
        page = self.client.get("/trip-report").get_data(as_text=True)
        self.assertIn('data-autosave="/trip-report/autosave"', page)
        self.assertIn('data-check="/trip-report/check"', page)

    def test_lists_drafts_and_submitted_reports(self):
        self.client.post("/trip-report", data=LEADER)
        self.client.post("/trip-report/details", data=DETAILS)
        self.client.post("/trip-report/review")
        self.client.post("/trip-report/new")
        self.client.post("/trip-report", data=LEADER | {"title": "River paddle"})
        page = self.client.get("/my-reports").get_data(as_text=True)
        drafts, submitted = page.split('id="sec-submitted"')
        self.assertIn("River paddle", drafts)
        self.assertIn("Open now", drafts)
        self.assertIn("Ridge hike", submitted)
        self.assertIn("REC-", submitted)

    def test_draft_comes_back_after_a_new_sign_in(self):
        self.client.post("/trip-report", data=LEADER)
        [draft_id] = self.draft_ids()
        self.client.post("/sign-out")
        self.sign_in()
        page = self.client.get("/trip-report").get_data(as_text=True)
        self.assertNotIn("Ridge hike", page)
        self.assertIn("You have saved drafts", page)
        self.assertTrue(self.client.post(f"/my-reports/{draft_id}/continue").location.endswith("/trip-report"))
        self.assertIn("Ridge hike", self.client.get("/trip-report").get_data(as_text=True))

    def test_delete_draft(self):
        self.client.post("/trip-report", data=LEADER)
        [draft_id] = self.draft_ids()
        reply = self.client.post(f"/my-reports/{draft_id}/delete")
        self.assertIn("deleted=1", reply.location)
        self.assertEqual(self.draft_ids(), [])
        self.assertIn("Draft deleted.", self.client.get(reply.location).get_data(as_text=True))
        self.assertNotIn("Ridge hike", self.client.get("/trip-report").get_data(as_text=True))  # the open draft is gone

    def test_submitted_report_cannot_be_deleted_or_continued(self):
        self.client.post("/trip-report", data=LEADER)
        self.client.post("/trip-report/details", data=DETAILS)
        self.client.post("/trip-report/review")
        [report] = self.all_reports()
        self.assertEqual(self.client.post(f"/my-reports/{report['id']}/delete").status_code, 404)
        self.assertEqual(self.client.post(f"/my-reports/{report['id']}/continue").status_code, 404)
        page = self.client.get(f"/my-reports/{report['id']}").get_data(as_text=True)
        self.assertIn("Back to my reports", page)
        self.assertIn("Good day.", page)

    def test_other_leaders_reports_are_private(self):
        self.client.post("/trip-report", data=LEADER)
        [draft_id] = self.draft_ids()
        sam = self.app.test_client()
        self.sign_in("sam@example.org", "leader-password-2", sam)
        self.assertNotIn("Ridge hike", sam.get("/my-reports").get_data(as_text=True))
        self.assertEqual(sam.post(f"/my-reports/{draft_id}/continue").status_code, 404)
        self.assertEqual(sam.post(f"/my-reports/{draft_id}/delete").status_code, 404)
        self.assertEqual(self.draft_ids(), [draft_id])

    def test_delete_from_the_form_removes_the_draft(self):
        self.client.post("/trip-report", data=LEADER)
        self.client.post("/trip-report/clear", data={"step": "leader", "choice": "delete"})
        self.assertEqual(self.all_reports(), [])

    def test_times_show_in_local_time(self):
        show = self.app.jinja_env.filters["local_time"]
        self.assertEqual(show("2026-12-22T01:30:00+00:00"), "12/21/2026 8:30 PM")
        self.assertEqual(show(None), "—")


class AdminTests(AppTestCase):
    def add_user(self, **changes):
        form = {"name": "New Leader", "email": "new@example.org", "role": "Leader"} | changes
        return self.client.post("/users", data=form)

    def test_leaders_cannot_open_admin_pages(self):
        self.sign_in()
        for path in ("/reports/", "/users", "/reports.csv", "/report/1"):
            self.assertEqual(self.client.get(path).status_code, 403, path)
        self.assertEqual(self.client.post(f"/users/{self.sam_id}/reset-password").status_code, 403)
        self.assertEqual(self.client.post(f"/users/{self.sam_id}/active", data={"active": "0"}).status_code, 403)
        self.assertEqual(self.add_user().status_code, 403)
        with self.app.app_context():
            self.assertEqual(db.count_users(), 3)

    def test_report_list_and_csv(self):
        self.sign_in()
        self.client.post("/trip-report", data=LEADER | {"title": "=1+1", "canceled": "Yes"})
        self.client.post("/trip-report/review")
        admin = self.app.test_client()
        self.sign_in_admin_on(admin)
        self.assertIn("P. Rivera", admin.get("/reports/").get_data(as_text=True))
        csv_text = admin.get("/reports.csv").get_data(as_text=True)
        self.assertIn("'=1+1", csv_text)
        self.assertIn("Account email", csv_text)
        self.assertIn("pat@example.org", csv_text)
        self.assertEqual(admin.get("/report/1").status_code, 200)

    def sign_in_admin_on(self, client):
        self.sign_in("boss@example.org", "admin-password-1", client)

    def test_admin_adds_a_leader(self):
        self.sign_in_admin()
        reply = self.add_user()
        page = reply.get_data(as_text=True)
        [password] = PASSWORD_PATTERN.findall(page)
        self.assertEqual(reply.headers["Cache-Control"], "no-store")
        with self.app.app_context():
            user = db.get_user_by_email("new@example.org")
        self.assertEqual((user["role"], user["active"]), ("leader", 1))
        self.assertNotIn(password, user["password_hash"])
        newcomer = self.app.test_client()
        self.assertTrue(self.sign_in("new@example.org", password, newcomer).location.endswith("/my-reports"))

    def test_admin_adds_an_admin(self):
        self.sign_in_admin()
        self.add_user(role="Admin")
        with self.app.app_context():
            self.assertEqual(db.get_user_by_email("new@example.org")["role"], "admin")

    def test_new_user_mistakes(self):
        self.sign_in_admin()
        self.assertIn("exists", self.add_user(email="PAT@example.org").get_data(as_text=True))
        self.assertIn("name@example.org", self.add_user(email="nope").get_data(as_text=True))
        self.assertIn("Enter the name.", self.add_user(name="").get_data(as_text=True))
        self.assertIn("Select a role.", self.add_user(role="Owner").get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.count_users(), 3)

    def test_admin_resets_a_password(self):
        self.sign_in_admin()
        page = self.client.post(f"/users/{self.pat_id}/reset-password").get_data(as_text=True)
        [password] = PASSWORD_PATTERN.findall(page)
        other = self.app.test_client()
        self.assertIn("not correct", self.sign_in(client=other).get_data(as_text=True))
        self.assertTrue(self.sign_in(password=password, client=other).location.endswith("/my-reports"))

    def test_admin_disables_and_enables(self):
        self.sign_in_admin()
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "0"})
        other = self.app.test_client()
        self.assertIn("not correct", self.sign_in(client=other).get_data(as_text=True))
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "1"})
        self.assertTrue(self.sign_in(client=other).location.endswith("/my-reports"))

    def test_admin_cannot_disable_self(self):
        self.sign_in_admin()
        self.client.post(f"/users/{self.admin_id}/active", data={"active": "0"})
        self.assertIn("cannot disable your own account", self.client.get("/users").get_data(as_text=True))
        self.assertEqual(self.client.get("/users").status_code, 200)

    def test_unknown_user_is_not_found(self):
        self.sign_in_admin()
        self.assertEqual(self.client.post("/users/999/reset-password").status_code, 404)


class SetupTests(AppTestCase):
    def new_app(self, **settings):
        folder = tempfile.mkdtemp()
        return create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": f"{folder}/new.db", **settings})

    def test_first_admin_comes_from_env(self):
        with mock.patch.dict("os.environ", {"ADMIN_EMAIL": "first@example.org", "ADMIN_PASSWORD": "first-password-12"}):
            app = self.new_app()
            with app.app_context():
                self.assertEqual(db.get_user_by_email("first@example.org")["role"], "admin")
                self.assertEqual(db.count_users(), 1)
            create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": app.config["DATABASE"]})  # start again
            with app.app_context():
                self.assertEqual(db.count_users(), 1)

    def test_env_admin_is_ignored_when_accounts_exist(self):
        with mock.patch.dict("os.environ", {"ADMIN_EMAIL": "late@example.org", "ADMIN_PASSWORD": "late-password-12"}):
            create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": self.app.config["DATABASE"]})
        with self.app.app_context():
            self.assertIsNone(db.get_user_by_email("late@example.org"))

    def test_no_env_admin_means_no_account(self):
        with mock.patch.dict("os.environ", clear=False) as env:
            env.pop("ADMIN_EMAIL", None)
            env.pop("ADMIN_PASSWORD", None)
            app = self.new_app()
        with app.app_context():
            self.assertEqual(db.count_users(), 0)

    def test_create_admin_command(self):
        run = self.app.test_cli_runner().invoke
        good = run(
            args=["create-admin", "--email", "two@example.org", "--name", "Two"],
            input="a-long-password-2\na-long-password-2\n",
        )
        self.assertIn("Admin two@example.org saved.", good.output)
        short = run(args=["create-admin", "--email", "three@example.org", "--name", "Three"], input="short\nshort\n")
        self.assertIn("12 characters or more", short.output)
        again = run(
            args=["create-admin", "--email", "TWO@example.org", "--name", "Two"],
            input="a-long-password-2\na-long-password-2\n",
        )
        self.assertNotEqual(again.exit_code, 0)

    def test_set_password_command(self):
        run = self.app.test_cli_runner().invoke
        run(args=["set-password", "--email", "pat@example.org"], input="brand-new-password\nbrand-new-password\n")
        self.assertTrue(self.sign_in(password="brand-new-password").location.endswith("/my-reports"))
        missing = run(
            args=["set-password", "--email", "who@example.org"], input="brand-new-password\nbrand-new-password\n"
        )
        self.assertIn("No account", missing.output)

    def test_secret_key_is_required(self):
        with self.assertRaises(RuntimeError):
            create_app({"SECRET_KEY": "", "DATABASE": self.app.config["DATABASE"]})


class DatabaseRuleTests(AppTestCase):
    """The database itself refuses bad data, even if the app code has a bug."""

    def insert(self, sql, values=()):
        with self.app.app_context(), db.closing(db._connect()) as connection, connection:
            connection.execute(sql, values)

    def test_status_must_be_draft_or_submitted(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(
                "INSERT INTO reports (user_id, status, created_at, updated_at) VALUES (?, 'approved', 't', 't')",
                (self.pat_id,),
            )

    def test_submitted_needs_a_submit_time(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(
                "INSERT INTO reports (user_id, status, created_at, updated_at) VALUES (?, 'submitted', 't', 't')",
                (self.pat_id,),
            )

    def test_report_needs_a_real_user(self):
        with self.app.app_context(), self.assertRaises(sqlite3.IntegrityError):
            db.create_draft(999, {})

    def test_user_with_reports_cannot_be_deleted(self):
        self.sign_in()
        self.file_report()
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert("DELETE FROM users WHERE id = ?", (self.pat_id,))

    def test_role_must_be_admin_or_leader(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(
                "INSERT INTO users (email, name, role, password_hash, created_at) VALUES ('x@y.org', 'X', 'owner', 'h', 't')"
            )


if __name__ == "__main__":
    unittest.main()
