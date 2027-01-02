"""Run with: make test   (or: python -m unittest discover tests)"""

import io
import logging
import os
import re
import smtplib
import sqlite3
import sys
import tempfile
import time
import unittest
from html import escape
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import admin
import auth
import db
import fields
import stats
from app import VERSION, create_app, has_placeholders, inactive_days

logging.getLogger("app").setLevel(logging.CRITICAL)  # hide the expected warnings and email errors in test output

LEADER = {
    "step": "leader",
    "email": "pat@example.org",
    "title": "Ridge hike",
    "activity_id": "act00021248",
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
    "participant_names": "Rivera Pat\nLee Sam",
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
LINK_PATTERN = re.compile(r"http://localhost(/choose-password/[\w.-]+)")


class AppTestCase(unittest.TestCase):
    """Make a fresh app and database for each test, with one admin and two leaders."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Values from the real shell must not make extra accounts in the tests.
        env = mock.patch.dict("os.environ")
        env.start()
        self.addCleanup(env.stop)
        for name in ("ADMIN_EMAIL", "ADMIN_NAME", "ADMIN_PASSWORD", "FEEDBACK_EMAIL"):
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
        self.assertIn("Your account is disabled.", self.sign_in().get_data(as_text=True))
        wrong = self.sign_in(password="wrong").get_data(as_text=True)  # only the owner learns that it is disabled
        self.assertIn("not correct", wrong)
        self.assertNotIn("disabled", wrong)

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

    def test_change_signs_out_other_browsers_only(self):
        other = self.app.test_client()
        self.sign_in()
        self.sign_in(client=other)
        self.change()
        self.assertEqual(self.client.get("/my-reports").status_code, 200)
        self.assertIn("/sign-in", other.get("/my-reports").location)

    def test_refused_change_signs_nobody_out(self):
        other = self.app.test_client()
        self.sign_in()
        self.sign_in(client=other)
        self.change(current="wrong")
        self.assertEqual(self.client.get("/my-reports").status_code, 200)
        self.assertEqual(other.get("/my-reports").status_code, 200)

    def test_session_without_a_password_mark_is_signed_out(self):
        self.sign_in()
        with self.client.session_transaction() as session:
            del session["password_mark"]
        self.assertIn("/sign-in", self.client.get("/my-reports").location)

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
        self.assertIn("Select how you want to enter the distance.", page)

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

    def choose(self, link, client, new="my-own-password", again=None):
        return client.post(link, data={"new_password": new, "new_password_again": new if again is None else again})

    def reset_link(self):
        page = self.client.post(f"/users/{self.pat_id}/reset-password").get_data(as_text=True)
        [link] = LINK_PATTERN.findall(page)
        return link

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

    def test_search_and_filters(self):
        def add(**answers):
            data = {"title": "Ridge hike", "leader_name": "Pat Rivera", "start_date": "11/14/2026", "canceled": "No",
                    "committee": "Hiking", "region": "Delaware", "report": "Good day."} | answers
            db.submit(db.create_draft(self.pat_id, data), data)

        with self.app.app_context():
            add()
            add(title="River <trip>", committee="Paddling", start_date="05/01/2025", participant_names="Sam Lee\nAnn Fox")
            add(title="Bog walk", activity_id="act00021248", committee="Hiking", region="Other", start_date="06/01/2025", canceled="Yes")
        self.sign_in_admin()
        titles = {"Ridge hike", "River <trip>", "Bog walk"}
        for query, expected in (
            ("", titles),
            ("?q=&year=&committee=", titles),
            ("?q=RIVERA+pat", titles),
            ("?q=fox+river", {"River <trip>"}),
            ("?q=fox+ridge", set()),
            ("?q=rec-2", titles),
            ("?q=ACT00021248", {"Bog walk"}),
            ("?year=2025", {"River <trip>", "Bog walk"}),
            ("?year=2025&committee=Hiking", {"Bog walk"}),
            ("?region=Delaware&canceled=No", {"Ridge hike", "River <trip>"}),
            ("?waiver=No+waiver", titles),
            ("?waiver=Sent", set()),
            ("?year=1999", set()),
        ):
            with self.subTest(query):
                page = self.client.get(f"/reports/{query}").get_data(as_text=True)
                csv_text = self.client.get(f"/reports.csv{query}").get_data(as_text=True)
                for title in titles:
                    self.assertEqual(f"<td>{escape(title)}</td>" in page, title in expected)
                    self.assertEqual(title in csv_text, title in expected)
                self.assertEqual("No reports match." in page, not expected)
        page = self.client.get("/reports/?q=fox&year=2025").get_data(as_text=True)
        self.assertIn('value="fox"', page)
        self.assertIn("<option selected>2025</option>", page)
        self.assertRegex(page, r"1 of 3 submitted reports")
        self.assertIn("/report/2?q=fox&amp;year=2025", page)
        report = self.client.get("/report/2?q=fox&year=2025").get_data(as_text=True)
        self.assertIn('href="/reports/?q=fox&amp;year=2025"', report)
        self.assertIn("Back to all reports", self.client.get("/report/2").get_data(as_text=True))

    def test_sort_by_start_date(self):
        with self.app.app_context():
            # The text order of these dates is different from their real order.
            for title, date in (("May", "05/01/2026"), ("No date", ""), ("Dec", "12/30/2025"), ("Jan", "01/02/2027"),
                                ("May again", "05/01/2026")):
                data = {"title": title, "start_date": date, "canceled": "No"}
                db.submit(db.create_draft(self.pat_id, data), data)
        self.sign_in_admin()
        for query, expected in (
            ("", ["May again", "Jan", "Dec", "No date", "May"]),
            ("?sort=bad", ["May again", "Jan", "Dec", "No date", "May"]),
            ("?sort=latest", ["Jan", "May again", "May", "Dec", "No date"]),
            ("?sort=earliest", ["Dec", "May again", "May", "Jan", "No date"]),
            ("?sort=earliest&q=may", ["May again", "May"]),
        ):
            with self.subTest(query):
                page = self.client.get(f"/reports/{query}").get_data(as_text=True)
                self.assertEqual(re.findall(r"<td>(May again|May|Jan|Dec|No date)</td>", page), expected)
                csv_text = self.client.get(f"/reports.csv{query}").get_data(as_text=True)
                self.assertEqual(re.findall(r",(May again|May|Jan|Dec|No date),", csv_text), expected)
        page = self.client.get("/reports/?q=may&sort=latest").get_data(as_text=True)
        self.assertIn('aria-sort="descending"', page)
        self.assertIn('href="/reports/?sort=earliest&amp;q=may#reports"', page)  # the heading changes the direction
        self.assertIn('type="hidden" name="sort" value="latest">', page)  # the filters keep the sort
        self.assertIn('/reports.csv?sort=latest&amp;q=may"', page)
        self.assertIn('/report/1?sort=latest&amp;q=may"', page)
        report = self.client.get("/report/1?q=may&sort=latest").get_data(as_text=True)
        self.assertIn('href="/reports/?sort=latest&amp;q=may"', report)
        self.assertNotIn("aria-sort", self.client.get("/reports/").get_data(as_text=True))

    def test_pages(self):
        with self.app.app_context():
            for day in ("01", "02"):
                data = {"title": "Walk", "start_date": f"05/{day}/2026", "canceled": "No"}
                db.submit(db.create_draft(self.pat_id, data), data)
        self.sign_in_admin()

        def show(query):
            page = self.client.get(f"/reports/{query}").get_data(as_text=True)
            return " ".join(page.split()), page.count('<td class="mono">')

        total = show("")[1]
        with mock.patch("filters.PAGE_SIZE", total - 1):
            first, rows = show("?sort=latest")
            self.assertEqual(rows, total - 1)
            self.assertIn(f"{total} submitted reports, latest start date first. Page 1 of 2", first)
            self.assertIn('href="/reports/?page=2&amp;sort=latest#reports"', first)  # the sort stays
            self.assertNotIn("Previous page", first)
            for query in ("?page=2&sort=latest", "?page=99&sort=latest"):  # a number that is too high shows the last page
                last, rows = show(query)
                self.assertEqual(rows, 1)
                self.assertIn("Previous page", last)
                self.assertNotIn("Next page", last)
            link = re.search(r'<td class="mono"><a href="([^"]+)"', last)[1].replace("&amp;", "&")
            report = self.client.get(link).get_data(as_text=True)
            self.assertIn('href="/reports/?sort=latest&amp;page=2"', report)  # "Back" opens the same page
            self.assertEqual(show("?page=x")[1], total - 1)
            self.assertEqual(self.client.get("/reports.csv").get_data(as_text=True).count(",Walk,"), 2)
            self.assertIn("2 of", show("?q=walk")[0])  # the search looks at all pages

    def test_proxies_do_not_change_the_email_addresses(self):
        self.sign_in_admin()
        for path in ("/users", "/users?q=pat", "/audit-log"):
            self.assertIn("no-transform", self.client.get(path).headers["Cache-Control"], path)
        link_page = self.client.post(f"/users/{self.pat_id}/reset-password")
        self.assertEqual(link_page.headers["Cache-Control"], "no-store")
        new_user = self.client.post("/users", data={"name": "Kim Roe", "email": "kim@example.org", "role": "Leader"})
        self.assertIn("no-store", new_user.headers["Cache-Control"])  # the page with the link stays out of caches

    def test_page_size(self):
        with self.app.app_context():
            for number in range(30):
                data = {"title": f"Walk {number}", "start_date": "05/01/2026", "canceled": "No"}
                db.submit(db.create_draft(self.pat_id, data), data)
        self.sign_in_admin()

        def show(query):
            page = self.client.get(f"/reports/?q=walk{query}").get_data(as_text=True)
            return page, page.count('<td class="mono">')

        page, rows = show("&size=25")
        self.assertEqual(rows, 25)
        self.assertIn("<option selected>25</option>", page)
        self.assertIn('href="/reports/?page=2&amp;size=25&amp;q=walk#reports"', page)  # the next page has the same size
        self.assertIn('href="/reports/?size=25"', page)  # "Clear filters" keeps the size
        link = re.search(r'<td class="mono"><a href="([^"]+)"', page)[1].replace("&amp;", "&")
        self.assertIn('href="/reports/?size=25&amp;q=walk"', self.client.get(link).get_data(as_text=True))
        for query in ("", "&size=100", "&size=99999", "&size=0", "&size=-5", "&size=x"):  # only the sizes in the list work
            with self.subTest(query):
                page, rows = show(query)
                self.assertEqual(rows, 30)
                self.assertIn("<option selected>100</option>", page)

    def test_lists_can_update_without_a_new_page(self):
        """static/app.js replaces these parts. Each list must have them, also when no row matches."""
        self.sign_in()
        self.file_report()
        self.sign_in_admin()
        for path in ("/reports/", "/participants", "/users", "/audit-log"):
            for query in ("", "?q=zzz"):
                page = self.client.get(path + query).get_data(as_text=True)
                for part in ("filter-links", "results"):
                    self.assertEqual(page.count(f'id="{part}" data-live'), 1, (path, query, part))

    def sign_in_admin_on(self, client):
        self.sign_in("boss@example.org", "admin-password-1", client)

    def test_search_and_filter_users(self):
        self.sign_in_admin()

        def names(query):
            page = self.client.get(f"/users?{query}").get_data(as_text=True)
            return [name for name in ("Boss Admin", "Pat Rivera", "Sam Lee") if f"Reset password for {name}" in page]

        self.assertEqual(names(""), ["Boss Admin", "Pat Rivera", "Sam Lee"])
        self.assertEqual(names("q=rivera+PAT"), ["Pat Rivera"])
        self.assertEqual(names("role=admin"), ["Boss Admin"])
        self.assertEqual(names("role=bad&status=bad"), ["Boss Admin", "Pat Rivera", "Sam Lee"])
        self.assertIn("No users match.", self.client.get("/users?q=zzz").get_data(as_text=True))
        # The filters stay after a change. A user who no longer matches is not in the list, but the message shows.
        reply = self.client.post(f"/users/{self.pat_id}/active?q=pat&status=active", data={"active": "0"})
        self.assertEqual(reply.location, f"/users?changed={self.pat_id}&q=pat&status=active#user-{self.pat_id}")
        page = self.client.get(reply.location).get_data(as_text=True)
        self.assertEqual(page.count("Account for Pat Rivera disabled."), 1)
        self.assertNotIn("Reset password for Pat Rivera", page)
        self.assertEqual(names("status=disabled"), ["Pat Rivera"])

    def test_user_changes_return_to_the_row_of_that_user(self):
        self.sign_in_admin()
        for path, form, message in (
            ("role", {"role": "coordinator"}, "Pat Rivera now has the role Data Coordinator."),
            ("active", {"active": "0"}, "Account for Pat Rivera disabled."),
        ):
            reply = self.client.post(f"/users/{self.pat_id}/{path}", data=form)
            self.assertEqual(reply.location, f"/users?changed={self.pat_id}#user-{self.pat_id}")
            page = self.client.get(reply.location).get_data(as_text=True)
            self.assertEqual(page.count(message), 1)
            row = page.split(f'<tr id="user-{self.pat_id}"')[1].split("</tr>")[0]
            self.assertIn(message, row)
        self.assertLess(page.index("Pat Rivera"), page.index("Sam Lee"))  # a disabled account keeps its place
        self.client.post(f"/users/{self.admin_id}/active", data={"active": "0"})
        self.assertIn("You cannot disable your own account.", self.client.get("/users").get_data(as_text=True))

    def test_admin_adds_a_leader(self):
        self.sign_in_admin()
        reply = self.add_user()
        page = reply.get_data(as_text=True)
        [link] = LINK_PATTERN.findall(page)
        self.assertIn("no-store", reply.headers["Cache-Control"])
        with self.app.app_context():
            user = db.get_user_by_email("new@example.org")
        self.assertEqual((user["role"], user["active"]), ("leader", 1))
        newcomer = self.app.test_client()
        self.assertIn("new@example.org", newcomer.get(link).get_data(as_text=True))
        self.assertTrue(self.choose(link, newcomer).location.endswith("/my-reports"))
        self.assertEqual(newcomer.get("/my-reports").status_code, 200)  # signed in already
        other = self.app.test_client()
        self.assertTrue(self.sign_in("new@example.org", "my-own-password", other).location.endswith("/my-reports"))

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
        link = self.reset_link()
        other = self.app.test_client()
        self.assertIn("not correct", self.sign_in(client=other).get_data(as_text=True))
        self.assertTrue(self.choose(link, other).location.endswith("/my-reports"))

    def test_reset_signs_out_every_browser_of_that_account(self):
        pat, sam = self.app.test_client(), self.app.test_client()
        self.sign_in(client=pat)
        self.sign_in("sam@example.org", "leader-password-2", sam)
        self.sign_in_admin()
        link = self.reset_link()
        self.assertIn("/sign-in", pat.get("/my-reports").location)
        self.choose(link, self.app.test_client())
        self.assertIn("/sign-in", pat.get("/my-reports").location)  # still out after the new password
        self.assertEqual(sam.get("/my-reports").status_code, 200)
        self.assertEqual(self.client.get("/users").status_code, 200)

    def test_admin_who_resets_own_password_still_gets_the_link(self):
        self.sign_in_admin()
        page = self.client.post(f"/users/{self.admin_id}/reset-password").get_data(as_text=True)
        [link] = LINK_PATTERN.findall(page)
        self.assertIn("/sign-in", self.client.get("/users").location)
        self.assertEqual(self.choose(link, self.client).status_code, 302)
        self.assertEqual(self.client.get("/users").status_code, 200)

    def test_password_link_works_one_time(self):
        self.sign_in_admin()
        old, link = self.reset_link(), self.reset_link()
        other = self.app.test_client()
        self.assertEqual(self.choose(old, other).status_code, 404)  # a newer link replaces it
        self.assertEqual(self.choose(link, other).status_code, 302)
        self.assertEqual(self.choose(link, other, "someone-elses-password").status_code, 404)
        self.assertTrue(self.sign_in(password="my-own-password", client=other).location.endswith("/my-reports"))

    def test_two_uses_of_a_password_link_at_the_same_moment(self):
        self.sign_in_admin()
        link = self.reset_link()
        first, second = self.app.test_client(), self.app.test_client()
        real_replace = db.replace_password

        def first_gets_in_between(user, password):
            """Both requests passed the link check. The first one saves before the second one."""
            with mock.patch("db.replace_password", real_replace):
                self.assertTrue(self.choose(link, first).location.endswith("/my-reports"))
            return real_replace(user, password)

        with mock.patch("db.replace_password", first_gets_in_between):
            reply = self.choose(link, second, "someone-elses-password")
        self.assertIn("/choose-password/", reply.location)
        self.assertEqual(second.get(reply.location).status_code, 404)
        self.assertIn("/sign-in", second.get("/my-reports").location)  # not signed in
        self.assertTrue(self.sign_in(client=second, password="my-own-password").location.endswith("/my-reports"))

    def test_password_link_mistakes_keep_the_link(self):
        self.sign_in_admin()
        link = self.reset_link()
        other = self.app.test_client()
        self.assertIn("12 characters or more", self.choose(link, other, "short").get_data(as_text=True))
        page = self.choose(link, other, again="something-else").get_data(as_text=True)
        self.assertIn("Enter the same password twice.", page)
        self.assertEqual(self.choose(link, other).status_code, 302)

    def test_bad_old_and_disabled_password_links(self):
        self.sign_in_admin()
        link = self.reset_link()
        other = self.app.test_client()
        self.assertEqual(other.get(link + "x").status_code, 404)
        later = time.time() + (auth.LINK_DAYS + 1) * 24 * 60 * 60
        with mock.patch("itsdangerous.timed.time.time", return_value=later):
            self.assertIn("This link does not work", other.get(link).get_data(as_text=True))
        with self.app.app_context():
            db.set_active(self.pat_id, False)
        self.assertEqual(self.choose(link, other).status_code, 404)

    def test_password_link_works_with_csrf_checks_on_https(self):
        app = create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": self.app.config["DATABASE"],
                          "SESSION_COOKIE_SECURE": True})
        with app.test_request_context():
            link = auth.make_password_link(db.get_user(self.pat_id))
        self.assertTrue(link.startswith("https://"))
        client = app.test_client()
        reply = client.get(link)
        self.assertEqual(reply.headers["Referrer-Policy"], "same-origin")
        [token] = re.findall(r'name="csrf_token" value="([^"]+)"', reply.get_data(as_text=True))
        form = {"csrf_token": token, "new_password": "my-own-password", "new_password_again": "my-own-password"}
        self.assertEqual(client.post(link, data=form, headers={"Referer": link}).status_code, 302)

    def test_admin_disables_and_enables(self):
        self.sign_in_admin()
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "0"})
        other = self.app.test_client()
        self.assertIn("Your account is disabled.", self.sign_in(client=other).get_data(as_text=True))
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


class ParticipantTests(AppTestCase):
    def error_for(self, names, count="3"):
        self.sign_in()
        data = {**DETAILS, "participants": count, "participant_names": names}
        self.client.post("/trip-report", data=LEADER)
        return self.client.post("/trip-report/check", data=data).get_json().get("participant_names", "")

    def test_rules_for_names(self):
        self.assertEqual(self.error_for("Rivera Pat, Lee Sam\r\nvan Dorn Casper"), "")
        self.assertEqual(self.error_for("Rivera Pat"), "")  # some names can be unknown
        self.assertIn("Enter the participant names", self.error_for(""))
        self.assertIn("comma inside a name", self.error_for("Rivera, Pat"))
        self.assertIn("3 names and 2 participants", self.error_for("Rivera Pat, Lee Sam, Ng Kim", "2"))

    def test_names_show_in_the_report_and_statistics(self):
        self.sign_in()
        self.file_report()
        report_id = self.reports()[0]["id"]
        self.assertIn("Lee Sam", self.client.get(f"/my-reports/{report_id}").get_data(as_text=True))
        self.sign_in_admin()
        self.assertIn("Lee Sam", self.client.get("/reports.csv").get_data(as_text=True))
        page = self.client.get("/participants").get_data(as_text=True)
        self.assertRegex(page, r"<td>Lee Sam</td>\s*<td class=\"number\">1</td>\s*<td class=\"number\">5.5</td>")


class CorrectionTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        for names in ("Kowalski Greta\nLee Sam", "Kowalksi Greta, Rivera Pat", "Greta Kowalksi\nKowalski Greta"):
            with self.app.app_context():
                data = {**LEADER, **DETAILS, "participant_names": names}
                data = {name: value for name, value in data.items() if name not in ("step", "action")}
                db.submit(db.create_draft(self.pat_id, data), data)
        self.ids = sorted(report["id"] for report in self.reports())
        self.sign_in_admin()

    def data(self, report_id):
        with self.app.app_context():
            return db.get(report_id)["data"]

    def edit(self, report_id, **changes):
        form = {name: self.data(report_id).get(name, "") for name, _, _ in fields.FIELDS}
        return self.client.post(f"/report/{report_id}/edit", data=form | changes, follow_redirects=True)

    def correct(self, old, new):
        return self.client.post("/participants/correct", data={"name": old, "new_name": new, "year": "2026"},
                                follow_redirects=True).get_data(as_text=True)

    def test_correct_a_name_in_all_reports(self):
        form = self.client.get("/participants/correct?name=Kowalksi+Greta").get_data(as_text=True)
        self.assertIn("Kowalski Greta: 2 activities", form)
        self.assertIn("Correct 2 reports", form)
        page = self.correct("Kowalksi Greta", "Kowalski Greta")
        self.assertIn("in 2 reports.", page)
        self.assertNotIn("<td>Kowalksi", page)
        self.assertRegex(page, r"<td>Kowalski Greta</td>\s*<td class=\"number\">3</td>\s*<td class=\"number\">16.5</td>")
        self.assertEqual([self.data(report_id)["participant_names"] for report_id in self.ids],
                         ["Kowalski Greta\nLee Sam", "Kowalski Greta\nRivera Pat", "Kowalski Greta"])
        self.assertNotIn("Kowalksi", self.client.get("/reports.csv").get_data(as_text=True))

    def test_changed_static_files_get_a_new_address(self):
        page = self.client.get("/users").get_data(as_text=True)
        for name in ("app.js", "app.css", "tokens.css"):
            version = int((Path(self.app.static_folder) / name).stat().st_mtime)
            self.assertIn(f"/static/{name}?v={version}", page)
        self.assertEqual(self.client.get(f"/static/app.js?v={version}").status_code, 200)

    def test_search_participants(self):
        page = self.client.get("/participants?q=GRETA+kowalski").get_data(as_text=True)
        self.assertIn("<td>Kowalski Greta</td>", page)
        self.assertNotIn("<td>Lee Sam</td>", page)
        self.assertIn("1 of 4 participants", " ".join(page.split()))
        self.assertIn("No participants match.", self.client.get("/participants?q=zzz").get_data(as_text=True))
        reply = self.client.post("/participants/correct", data={
            "name": "Kowalksi Greta", "new_name": "Kowalski Greta", "year": "2026", "q": "greta"})
        self.assertEqual(reply.location, "/participants?year=2026&q=greta")

    def test_participant_pages(self):
        def show(query):
            page = self.client.get(f"/participants?{query}").get_data(as_text=True)
            return " ".join(page.split()), re.findall(r"participants/correct\?name=([^&]+)", page)

        everyone = show("year=2026")[1]
        self.assertEqual(len(everyone), 4)
        with mock.patch("filters.PAGE_SIZE", 3):
            first, names = show("year=2026")
            self.assertIn("4 participants, most miles in 2026 first. Page 1 of 2", first)
            self.assertIn('href="/participants?year=2026&amp;page=2#people"', first)
            last, more = show("year=2026&page=2")
            self.assertEqual(names + more, everyone)  # the order stays, and nobody is missing
            self.assertIn("Previous page", last)
            self.assertNotIn("Next page", last)
            self.assertIn("1 of 4 participants", show("q=" + more[0])[0])  # the search looks at all pages
        # After a correction, the same page opens.
        form = self.client.get("/participants/correct?name=Kowalksi+Greta&year=2026&page=2").get_data(as_text=True)
        self.assertIn('href="/participants?year=2026&amp;page=2"', form)
        self.assertIn('<input type="hidden" name="page" value="2">', form)
        reply = self.client.post("/participants/correct", data={
            "name": "Kowalksi Greta", "new_name": "Kowalski Greta", "year": "2026", "page": "2"})
        self.assertEqual(reply.location, "/participants?year=2026&page=2")

    def test_wrong_new_names_are_refused(self):
        for bad in ("", "Kowalski", "Kowalski, Greta"):
            self.assertIn("error-summary", self.correct("Kowalksi Greta", bad), bad)
        self.assertIn("Kowalksi", self.data(self.ids[1])["participant_names"])
        self.assertEqual(self.client.get("/participants/correct?name=No+Body").status_code, 404)

    def test_edit_one_report(self):
        report_id = self.ids[0]
        with self.app.app_context():
            before = db.get(report_id)
        page = self.edit(report_id, title="Ridge hike, corrected").get_data(as_text=True)
        self.assertIn("Report changed.", page)
        self.assertIn("by Boss Admin:", page)
        with self.app.app_context():
            after = db.get(report_id)
            self.assertEqual(db.last_edit(report_id)["changes"], {"title": ["Ridge hike", "Ridge hike, corrected"]})
        filled = {name: value for name, value in before["data"].items() if value}
        self.assertEqual({name: value for name, value in after["data"].items() if value},
                         filled | {"title": "Ridge hike, corrected"})
        self.assertEqual(after["updated_at"], before["updated_at"])

    def test_edit_checks_only_changed_answers(self):
        with self.app.app_context():
            old = {"title": "Old hike", "leader_name": "Pat", "canceled": "No", "committee": "Education", "report": "x"}
            report_id = db.create_draft(self.pat_id, old)
            db.submit(report_id, old)
        self.assertIn("Report changed.", self.edit(report_id, title="Old walk").get_data(as_text=True))
        self.assertIn("Enter the activity title.", self.edit(report_id, title="").get_data(as_text=True))
        self.assertIn("Nothing changed.", self.edit(report_id).get_data(as_text=True))
        self.assertEqual(self.data(report_id)["title"], "Old walk")

    def test_edit_changes_all_kinds_of_answers(self):
        report_id = self.ids[0]
        self.edit(report_id, distance="7.5", committee="Paddling", paddling_class="[Class A]", start_date="11/15/2026")
        data = self.data(report_id)
        self.assertEqual((data["distance"], data["committee"], data["start_date"]), ("7.5", "Paddling", "11/15/2026"))
        self.assertNotIn("pace", data)  # paddling reports have no pace
        self.assertIn("Select the pace.", self.edit(report_id, committee="[Committee A]").get_data(as_text=True))

    def test_edit_to_canceled_removes_the_details_and_keeps_them_in_the_log(self):
        self.edit(self.ids[0], canceled="Yes")
        self.assertNotIn("distance", self.data(self.ids[0]))
        with self.app.app_context():
            self.assertEqual(db.last_edit(self.ids[0])["changes"]["distance"], ["5.5", ""])

    def test_number_of_participants_must_agree_with_the_names(self):
        self.edit(self.ids[0], participant_names="A B\nC D\nE F")
        self.assertIn("3 names and 2 participants", self.edit(self.ids[0], participants="2").get_data(as_text=True))

    def test_answer_that_is_not_in_the_list_now_stays(self):
        with self.app.app_context():
            db.correct_reports(self.admin_id, lambda now: now | {"committee": "Education"}, self.ids[0])
        self.assertIn("<option selected>Education</option>",
                      self.client.get(f"/report/{self.ids[0]}/edit").get_data(as_text=True))
        self.edit(self.ids[0], title="New title")
        self.assertEqual(self.data(self.ids[0])["committee"], "Education")

    def set_miles(self, report_id, *people, client=None):
        form = {}
        for n, (name, miles) in enumerate(people):
            form |= {f"name-{n}": name, f"miles-{n}": miles}
        return (client or self.client).post(f"/report/{report_id}/miles", data=form, follow_redirects=True)

    def person(self, name):
        with self.app.app_context():
            rows = stats.participant_rows(db.submitted_reports())
        return next(((row["activities"], row["miles"]) for row in rows if row["name"] == name), None)

    def test_correct_the_miles_of_one_person(self):
        page = self.set_miles(self.ids[0], ("Kowalski Greta", "2.5"), ("Lee Sam", "")).get_data(as_text=True)
        self.assertIn("Participant miles changed.", page)
        self.assertEqual(self.person("Lee Sam"), (1, 5.5))
        self.assertEqual(self.person("Kowalski Greta"), (2, 8.0))
        self.assertEqual(self.data(self.ids[0])["distance"], "5.5")
        self.assertIn("Kowalski Greta: 2.5", self.client.get("/reports.csv").get_data(as_text=True))

        self.edit(self.ids[0], title="Another title")
        self.assertEqual(self.person("Kowalski Greta"), (2, 8.0))  # an edit keeps the corrected miles
        self.correct("Kowalski Greta", "Kowalski Gretta")
        self.assertEqual(self.person("Kowalski Gretta"), (2, 8.0))  # and so does a new name
        self.set_miles(self.ids[0], ("Kowalski Gretta", ""), ("Lee Sam", "0"))
        self.assertEqual(self.person("Kowalski Gretta"), (2, 11.0))
        self.assertEqual(self.person("Lee Sam"), (1, 0.0))

    def test_wrong_miles_are_refused(self):
        for bad in ("-1", "abc", "2.25", "nan"):
            self.assertIn("error-summary", self.set_miles(self.ids[0], ("Lee Sam", bad)).get_data(as_text=True), bad)
        self.assertNotIn(fields.MILES, self.data(self.ids[0]))

    def test_leader_edits_only_their_own_report(self):
        self.sign_in()
        path = f"/my-reports/{self.ids[0]}/edit"
        self.assertIn(path, self.client.get(f"/my-reports/{self.ids[0]}").get_data(as_text=True))
        form = {name: self.data(self.ids[0]).get(name, "") for name, _, _ in fields.FIELDS} | {"distance": "6"}
        self.assertIn("Report changed.", self.client.post(path, data=form, follow_redirects=True).get_data(as_text=True))
        self.assertEqual(self.data(self.ids[0])["distance"], "6")
        sam = self.app.test_client()
        self.sign_in("sam@example.org", "leader-password-2", sam)
        self.assertEqual(sam.get(path).status_code, 404)
        self.assertEqual(sam.post(path, data=form | {"distance": "9"}).status_code, 404)
        self.assertEqual(self.data(self.ids[0])["distance"], "6")

    def test_leaders_cannot_open_the_pages_for_all_reports(self):
        self.sign_in()
        for path in (f"/report/{self.ids[0]}", f"/report/{self.ids[0]}/edit", f"/report/{self.ids[0]}/miles",
                     "/participants/correct?name=Lee+Sam", "/participants", "/stats", "/reports/", "/reports.csv"):
            self.assertEqual(self.client.get(path).status_code, 403, path)
        for path in (f"/report/{self.ids[0]}/edit", f"/report/{self.ids[0]}/miles", "/participants/correct"):
            self.assertEqual(self.client.post(path, data={"name": "Lee Sam"}).status_code, 403, path)


class CoordinatorTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.file_report()
        self.report_id = self.reports()[0]["id"]
        with self.app.app_context():
            self.dana_id = db.create_user("dana@example.org", "Dana Cole", "data-password-12", "coordinator")
        self.dana = self.app.test_client()
        self.first_page = self.sign_in("dana@example.org", "data-password-12", self.dana).location

    def test_pages_that_a_coordinator_can_open(self):
        self.assertTrue(self.first_page.endswith("/reports/"))
        for path in ("/reports/", f"/report/{self.report_id}", f"/report/{self.report_id}/edit", "/stats",
                     f"/report/{self.report_id}/miles", "/participants/correct?name=Lee+Sam", "/participants", "/reports.csv",
                     "/my-reports", "/trip-report"):
            self.assertEqual(self.dana.get(path).status_code, 200, path)
        self.assertIn("<h1>Statistics</h1>", self.dana.get("/stats").get_data(as_text=True))
        page = self.dana.get("/reports/").get_data(as_text=True)
        self.assertIn('id="nav-analytics">Analytics<', page)
        self.assertRegex(page, r'<a href="/stats" *>Statistics</a>')
        self.assertNotIn("Admin tools", page)
        self.assertIn("Data Coordinator", page)
        self.assertNotIn('href="/users"', page)

    def test_coordinator_edits_a_report_of_a_leader(self):
        with self.app.app_context():
            data = db.get(self.report_id)["data"]
        self.dana.post(f"/report/{self.report_id}/edit", data=data | {"distance": "8"})
        self.dana.post(f"/report/{self.report_id}/miles", data={"name-0": "Lee Sam", "miles-0": "3"})
        data = self.reports()[0]["data"]
        self.assertEqual((data["distance"], data[fields.MILES]), ("8", {"Lee Sam": "3"}))

    def test_coordinator_cannot_manage_accounts_or_send_waivers(self):
        self.assertEqual(self.dana.get("/users").status_code, 403)
        for action in ("role", "active", "reset-password"):
            answer = self.dana.post(f"/users/{self.dana_id}/{action}", data={"role": "admin", "active": "1"})
            self.assertEqual(answer.status_code, 403, action)
        self.assertEqual(self.dana.post(f"/waivers/report/{self.report_id}").status_code, 404)
        self.assertNotIn("Upload and send", self.dana.get(f"/report/{self.report_id}").get_data(as_text=True))

    def test_every_other_admin_page_is_only_for_admins(self):
        """A new page in admin.py must not open for coordinators by accident."""
        only_admins = {rule.endpoint for rule in self.app.url_map.iter_rules() if rule.endpoint.startswith("admin.")}
        self.assertEqual(only_admins - admin.COORDINATOR_PAGES,
                         {"admin.users", "admin.set_role", "admin.set_active", "admin.reset_password", "admin.audit_log"})

    def test_admin_changes_a_role(self):
        self.sign_in_admin()
        page = self.client.post(f"/users/{self.sam_id}/role", data={"role": "coordinator"}, follow_redirects=True)
        self.assertIn("Sam Lee now has the role Data Coordinator.", page.get_data(as_text=True))
        self.client.post(f"/users/{self.dana_id}/role", data={"role": "leader"})
        self.assertEqual(self.dana.get("/reports/").status_code, 403)  # works at once
        self.assertEqual(self.client.post(f"/users/{self.sam_id}/role", data={"role": "owner"}).status_code, 400)
        self.client.post(f"/users/{self.admin_id}/role", data={"role": "leader"})
        self.assertEqual(self.client.get("/users").status_code, 200)  # an admin keeps their own role

    def test_admin_adds_a_coordinator(self):
        self.sign_in_admin()
        self.client.post("/users", data={"name": "New", "email": "new@example.org", "role": "Data Coordinator"})
        with self.app.app_context():
            self.assertEqual(db.get_user_by_email("new@example.org")["role"], "coordinator")


class WaiverTests(AppTestCase):
    PDF = b"%PDF-1.7 test file"

    def setUp(self):
        super().setUp()
        self.app.config.update(SMTP_HOST="smtp.test", SMTP_PORT=587, SMTP_SECURITY="starttls", SMTP_USER="app",
                               SMTP_PASSWORD="secret", MAIL_FROM="app@example.org", WAIVER_EMAIL="office@example.org")
        smtp = mock.patch("waiver.smtplib.SMTP")
        self.server = smtp.start().return_value
        self.addCleanup(smtp.stop)
        self.sign_in()
        self.file_report()
        self.report_id = self.reports()[0]["id"]

    def upload(self, content=PDF, name="waiver.pdf", client=None, page="my", report_id=None):
        return (client or self.client).post(
            f"/waivers/report/{report_id or self.report_id}",
            data={"waiver": (io.BytesIO(content), name), "page": page}, follow_redirects=True,
        )

    def waivers(self):
        with self.app.app_context():
            return db.list_waivers(self.report_id)

    def test_upload_sends_the_file(self):
        page = self.upload(page="done").get_data(as_text=True)
        self.assertIn("1 file sent to office@example.org.", page)
        self.server.starttls.assert_called_once()
        message = self.server.send_message.call_args.args[0]
        self.assertEqual(message["To"], "office@example.org")
        self.assertEqual(message["Reply-To"], "pat@example.org")
        self.assertEqual(message["Subject"], "Waiver: Ridge hike")
        record_id = self.reports()[0]["record_id"]
        self.assertIn(f"AMCDV Record ID: {record_id}\nActivity Name: Ridge hike\n", message.get_body().get_content())
        attachment = next(message.iter_attachments())
        self.assertEqual((attachment.get_filename(), attachment.get_content()), ("waiver.pdf", self.PDF))
        waiver = self.waivers()[0]
        self.assertTrue(waiver["sent_at"])
        self.assertIsNone(waiver["error"])

    def test_failure_is_recorded_and_resend_works(self):
        self.server.send_message.side_effect = smtplib.SMTPServerDisconnected("gone")
        page = self.upload().get_data(as_text=True)
        self.assertIn("The app saved the files but did not send the email.", page)
        waiver = self.waivers()[0]
        self.assertIsNone(waiver["sent_at"])
        self.assertTrue(waiver["error"])
        self.assertIn("Not sent", self.client.get("/my-reports").get_data(as_text=True))

        self.server.send_message.side_effect = None
        self.client.post(f"/waivers/{waiver['id']}/send")
        waiver = self.waivers()[0]
        self.assertTrue(waiver["sent_at"])
        self.assertIsNone(waiver["error"])

    def test_resend_after_success_keeps_the_success_if_it_fails(self):
        self.upload()
        waiver = self.waivers()[0]
        self.client.post(f"/waivers/{waiver['id']}/send")
        self.assertEqual(self.server.send_message.call_count, 2)
        self.server.send_message.side_effect = smtplib.SMTPDataError(550, b"no")
        self.client.post(f"/waivers/{waiver['id']}/send")
        after = self.waivers()[0]
        self.assertTrue(after["sent_at"])
        self.assertIn("did not accept", after["error"])

    def test_error_after_the_email_is_accepted_is_not_a_failure(self):
        self.server.quit.side_effect = smtplib.SMTPServerDisconnected("gone")
        self.upload()
        self.assertTrue(self.waivers()[0]["sent_at"])

    def test_email_not_set_up_keeps_the_file(self):
        self.app.config["SMTP_HOST"] = ""
        self.assertIn("Email is not set up", self.upload().get_data(as_text=True))
        self.assertEqual(len(self.waivers()), 1)

    def test_wrong_files_are_refused(self):
        self.assertIn("Select only PDF, JPG, or PNG files.", self.upload(b"MZ program").get_data(as_text=True))
        self.assertIn("Select one or more files.", self.upload(b"", "").get_data(as_text=True))
        self.assertEqual(self.upload(self.PDF + b"x" * 11_000_000).status_code, 413)
        self.assertEqual(self.waivers(), [])

    def test_file_of_10_mb_is_accepted(self):
        content = self.PDF.ljust(10 * 1024 * 1024, b"x")
        self.upload(content)
        self.assertEqual(len(self.waivers()), 1)

    def test_other_pages_keep_the_small_limit(self):
        big = {**LEADER, "title": "x" * 300_000}
        self.assertEqual(self.client.post("/trip-report", data=big).status_code, 413)

    def upload_many(self, *files):
        data = {"waiver": [(io.BytesIO(content), name) for name, content in files]}
        return self.client.post(f"/waivers/report/{self.report_id}", data=data, follow_redirects=True)

    def test_several_files_go_in_one_email(self):
        png = b"\x89PNG\r\n\x1a\n page"
        page = self.upload_many(("one.pdf", self.PDF), ("two.png", png)).get_data(as_text=True)
        self.assertIn("2 files sent to office@example.org.", page)
        self.assertEqual([waiver["file_names"] for waiver in self.waivers()], [["one.pdf", "two.png"]])
        self.client.post(f"/waivers/{self.waivers()[0]['id']}/send")
        self.assertEqual(self.server.send_message.call_count, 2)
        for call in self.server.send_message.call_args_list:
            sent = [(part.get_filename(), part.get_content()) for part in call.args[0].iter_attachments()]
            self.assertEqual(sent, [("one.pdf", self.PDF), ("two.png", png)])

    def test_one_wrong_file_stops_the_upload(self):
        page = self.upload_many(("one.pdf", self.PDF), ("notes.docx", b"PK")).get_data(as_text=True)
        self.assertIn("notes.docx", page)
        self.assertEqual(self.waivers(), [])
        self.server.send_message.assert_not_called()

    def test_size_limit_is_for_all_files_together(self):
        half = self.PDF.ljust(5 * 1024 * 1024 + 1, b"x")
        page = self.upload_many(("one.pdf", half), ("two.pdf", half)).get_data(as_text=True)
        self.assertIn("a total size of 10 MB or less", page)
        self.assertEqual(self.waivers(), [])

    def test_file_name_is_made_safe(self):
        self.upload(name="../../etc/x\tBcc: a@b.org.exe")
        self.assertEqual(self.waivers()[0]["file_names"], ["x Bcc: a@b.org.pdf"])

    def test_number_of_files_has_a_limit(self):
        for _ in range(10):
            self.upload()
        self.assertIn("Select fewer files.", self.upload().get_data(as_text=True))
        self.assertEqual(len(self.waivers()), 10)

    def test_only_the_leader_and_admins_have_access(self):
        self.upload()
        path = f"/waivers/{self.waivers()[0]['id']}/send"
        sam, boss, visitor = (self.app.test_client() for _ in range(3))
        self.sign_in("sam@example.org", "leader-password-2", sam)
        self.sign_in("boss@example.org", "admin-password-1", boss)
        self.assertEqual(sam.post(path).status_code, 404)
        self.assertEqual(self.upload(client=sam).status_code, 404)
        self.assertIn("/sign-in", visitor.post(path).location)
        self.assertEqual(self.server.send_message.call_count, 1)
        self.assertIn(f"/report/{self.report_id}#", boss.post(path, data={"page": "admin"}).location)
        self.assertEqual(self.upload(client=boss, page="admin").status_code, 200)
        self.assertEqual(self.server.send_message.call_count, 3)

    def test_delete_removes_one_upload_and_its_files(self):
        self.upload_many(("one.pdf", self.PDF), ("two.pdf", self.PDF))
        self.upload(name="keep.pdf")
        path = f"/waivers/{self.waivers()[0]['id']}/delete"
        page = self.client.post(path, data={"page": "my", "reason": "Wrong file"}, follow_redirects=True).get_data(as_text=True)
        self.assertIn("2 files deleted.", page)
        self.assertEqual([waiver["file_names"] for waiver in self.waivers()], [["keep.pdf"]])
        with self.app.app_context():
            rows, _, _ = db._run("SELECT file_name FROM waiver_files")
        self.assertEqual([row["file_name"] for row in rows], ["keep.pdf"])
        self.assertEqual(self.client.post(path, data={"reason": "Wrong file"}).status_code, 404)  # a second click
        self.assertEqual(self.server.send_message.call_count, 2)  # a delete sends no email

    def test_delete_needs_a_reason(self):
        self.upload(name="<one>.pdf")
        path = f"/waivers/{self.waivers()[0]['id']}/delete"
        self.assertIn(f'href="{path}?page=my"', self.client.get(f"/my-reports/{self.report_id}").get_data(as_text=True))
        page = self.client.get(f"{path}?page=my").get_data(as_text=True)
        self.assertIn("Delete &lt;one&gt;.pdf?", page)
        self.assertIn("This does not delete the email that the app sent.", page)
        self.assertIn(f'href="/my-reports/{self.report_id}#sec-waiver"', page)
        self.assertNotIn("error-summary", page)
        for reason, message in (("", "Enter the reason."), (" \n ", "Enter the reason."), ("x" * 201, "Use 200 characters or fewer.")):
            with self.subTest(reason[:5]):
                page = self.client.post(path, data={"page": "my", "reason": reason}).get_data(as_text=True)
                self.assertIn(message, page)
                self.assertIn('name="page" value="my"', page)
        self.assertIn("x" * 201, page)  # the typed text stays
        self.assertEqual(len(self.waivers()), 1)
        self.assertEqual(self.client.post(path, data={"page": "my", "reason": "Wrong file"}).location,
                         f"/my-reports/{self.report_id}#sec-waiver")
        self.assertEqual(self.waivers(), [])

    def test_delete_makes_room_for_more_files(self):
        for _ in range(10):
            self.upload()
        self.client.post(f"/waivers/{self.waivers()[0]['id']}/delete", data={"reason": "Wrong file"})
        self.assertIn("1 file sent", self.upload().get_data(as_text=True))

    def test_only_the_leader_and_admins_can_delete(self):
        self.upload()
        path = f"/waivers/{self.waivers()[0]['id']}/delete"
        with self.app.app_context():
            db.create_user("dana@example.org", "Dana Data", "coordinator-password-1", "coordinator")
        sam, dana, boss, visitor = (self.app.test_client() for _ in range(4))
        self.sign_in("sam@example.org", "leader-password-2", sam)
        self.sign_in("dana@example.org", "coordinator-password-1", dana)
        self.sign_in("boss@example.org", "admin-password-1", boss)
        for person in (sam, dana):
            self.assertEqual(person.get(path).status_code, 404)
            self.assertEqual(person.post(path, data={"reason": "Wrong file"}).status_code, 404)
        self.assertIn("/sign-in", visitor.post(path).location)
        self.assertEqual(len(self.waivers()), 1)
        self.assertNotIn(path, dana.get(f"/report/{self.report_id}").get_data(as_text=True))
        self.assertIn(path, boss.get(f"/report/{self.report_id}").get_data(as_text=True))
        boss.post(path, data={"page": "admin", "reason": "Wrong file"})
        self.assertEqual(self.waivers(), [])

    def test_canceled_reports_and_drafts_take_no_waiver(self):
        with self.app.app_context():
            canceled = db.create_draft(self.pat_id, {"canceled": "Yes"})
            db.submit(canceled, {"canceled": "Yes"})
            draft = db.create_draft(self.pat_id, {})
        for report_id in (canceled, draft):
            self.assertEqual(self.upload(report_id=report_id).status_code, 404)
        self.assertNotIn("sec-waiver", self.client.get(f"/my-reports/{canceled}").get_data(as_text=True))

    def test_admin_list_and_csv_show_the_waiver(self):
        self.sign_in_admin()
        self.assertIn(",No,,", self.client.get("/reports.csv").get_data(as_text=True))
        self.upload(page="admin")
        self.assertIn(",Yes,Yes,20", self.client.get("/reports.csv").get_data(as_text=True))
        self.assertIn("</span> Sent", self.client.get("/reports/").get_data(as_text=True))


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

    def seed(self, sql, app=None):
        """Run the seed command. Return (result, number of backup files)."""
        with tempfile.TemporaryDirectory() as folder, mock.patch("app.HERE", Path(folder)):
            result = (app or self.app).test_cli_runner().invoke(args=["seed", "-"], input=sql)
            return result, len(list(Path(folder).glob("backups/*.db")))

    SEED_USER = (
        "INSERT INTO users (email, name, role, password_hash, created_at) "
        "VALUES ('old@example.org', 'Old Leader', 'leader', '!', 't') ON CONFLICT (email) DO NOTHING;\n"
    )

    def test_seed_command(self):
        sql = f"BEGIN;\n{self.SEED_USER}COMMIT;\n"
        result, backups = self.seed(sql)
        self.assertIn("Added 1 accounts and 0 reports.", result.output)
        self.assertEqual(backups, 1)
        self.assertIn("Added 0 accounts", self.seed(sql)[0].output)
        self.assertEqual(self.sign_in("old@example.org", "!").status_code, 200)  # "!" is not a password

    def test_seed_command_adds_nothing_after_an_error(self):
        for sql in (f"BEGIN;\n{self.SEED_USER}INSERT INTO nowhere VALUES (1);\nCOMMIT;\n", self.SEED_USER):
            result, _ = self.seed(sql)
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("Nothing was added.", result.output)
            with self.app.app_context():
                self.assertIsNone(db.get_user_by_email("old@example.org"))

    def test_seed_command_needs_an_admin(self):
        app = self.new_app()
        result, backups = self.seed(f"BEGIN;\n{self.SEED_USER}COMMIT;\n", app)
        self.assertIn("Make the first admin.", result.output)
        self.assertEqual(backups, 0)
        with app.app_context():
            self.assertEqual(db.count_users(), 0)

    def test_placeholder_warning(self):
        self.assertTrue(has_placeholders({"paces": ["Easy", "[Pace B]"]}))
        self.assertFalse(has_placeholders({"paces": ["Easy"], "paddling_default_distance": "10"}))

    def test_secret_key_is_required(self):
        with self.assertRaises(RuntimeError):
            create_app({"SECRET_KEY": "", "DATABASE": self.app.config["DATABASE"]})

    def test_old_app_does_not_open_a_newer_database(self):
        path = self.app.config["DATABASE"]
        with db.closing(sqlite3.connect(path)) as connection:
            connection.execute("PRAGMA user_version = 999")
        before = Path(path).read_bytes()
        with self.assertRaisesRegex(RuntimeError, "The database is newer than the app"):
            create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": path})
        self.assertEqual(Path(path).read_bytes(), before)

    def test_changelog_starts_with_the_app_version(self):
        self.assertRegex(VERSION, r"^20\d\d\.(0[1-9]|1[0-2])\.[1-9]\d*$")
        text = (Path(__file__).parents[1] / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^## (\d\S+)", text, re.MULTILINE)[0], VERSION)

    def test_footer_shows_the_version_only_after_sign_in(self):
        self.assertNotIn(VERSION, self.client.get("/sign-in").text)
        self.assertNotIn(VERSION, self.client.get("/report-a-problem").text)
        self.sign_in()
        self.assertIn(VERSION, self.client.get("/my-reports").text)

    def test_feedback_pages_are_open_to_everyone(self):
        start = self.client.get("/sign-in").text
        for path in ("/report-a-problem", "/request-a-feature"):
            self.assertIn(f'href="{path}"', start)
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn("mailto:systemadmin@amcdv.org?subject=", page.text)

    def test_feedback_address_comes_from_env(self):
        for value, address in (("help@example.org", "help@example.org"), ("", "systemadmin@amcdv.org")):
            with mock.patch.dict("os.environ", {"FEEDBACK_EMAIL": value}):
                client = self.new_app().test_client()
            for path in ("/report-a-problem", "/request-a-feature"):
                self.assertIn(f"mailto:{address}?subject=", client.get(path).text)


class WaiverMigrationTests(unittest.TestCase):
    def test_old_waivers_keep_their_file(self):
        """Waivers from before migration 003 had the file in the same row."""
        with tempfile.TemporaryDirectory() as folder:
            path = f"{folder}/old.db"
            with db.closing(sqlite3.connect(path)) as old:
                for name in ("001_initial.sql", "002_waivers.sql"):
                    old.executescript((db.MIGRATIONS / name).read_text())
                old.executescript("""
                    INSERT INTO users VALUES (1, 'a@example.org', 'A', 'leader', '!', 1, 't');
                    INSERT INTO reports VALUES (1, 1, 'submitted', 't', 't', 't', '{}');
                    INSERT INTO waivers VALUES (7, 1, 1, 't', 'old.pdf', 'application/pdf', x'2550', 't', NULL, 's', 'x');
                    PRAGMA user_version = 2;
                """)
            app = create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": path})
            with app.app_context():
                waiver = db.get_waiver(7)
                with db.closing(db._connect()) as connection:
                    self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                    with self.assertRaises(sqlite3.IntegrityError):  # migration 005 keeps the links to users
                        connection.execute("DELETE FROM users WHERE id = 1")
            self.assertEqual(waiver["sent_at"], "s")
            self.assertEqual(waiver["files"],
                             [{"file_name": "old.pdf", "media_type": "application/pdf", "content": b"%P"}])


class EndDateTests(AppTestCase):
    def test_duration_comes_from_the_two_dates(self):
        for start, end, days in (
            ("11/14/2026", "11/16/2026", "3"),
            ("12/30/2027", "01/02/2028", "4"),
            ("11/14/2026", "11/14/2026", "1"),
            ("11/14/2026", "", "1"),
            ("11/14/2026", "11/13/2026", ""),
            ("11/14/2026", "soon", ""),
            ("", "11/14/2026", ""),
        ):
            with self.subTest(start=start, end=end):
                self.assertEqual(fields.with_dates({"start_date": start, "end_date": end})["duration_days"], days)

    def test_older_reports_get_the_end_date_from_the_duration(self):
        for start, days, expected in (
            ("02/28/2028", "2", "02/29/2028"),
            ("11/14/2026", "1", ""),
            ("11/14/2026", "two", ""),
            ("13/14/2026", "3", ""),
            ("12/31/9999", "3", ""),
            (None, None, ""),
        ):
            with self.subTest(start=start, days=days):
                self.assertEqual(fields.end_date({"start_date": start, "duration_days": days}), expected)

    def test_end_date_errors(self):
        self.sign_in()
        for end, message in (
            ("11/13/2026", "Enter a date on or after the start date."),
            ("11/16/2027", "Check the year of each date."),
            ("Sunday", "Enter the date as MM/DD/YYYY."),
        ):
            with self.subTest(end):
                page = self.client.post("/trip-report", data=LEADER | {"end_date": end}).get_data(as_text=True)
                self.assertIn(message, page)
                self.assertIn(f'value="{end}"', page)

    def test_report_with_end_date(self):
        self.sign_in()
        self.client.post("/trip-report", data=LEADER | {"end_date": "11/16/2026"})
        self.client.post("/trip-report/details", data=DETAILS | {"duration_days": "9"})  # not a question now
        self.assertIn("11/16/2026", self.client.get("/trip-report/review").get_data(as_text=True))
        self.client.post("/trip-report/review")
        data = self.reports()[0]["data"]
        self.assertEqual((data["end_date"], data["duration_days"]), ("11/16/2026", "3"))
        form = LEADER | DETAILS | {"end_date": "11/16/2026"}
        page = self.client.post("/my-reports/1/edit", data=form | {"start_date": "11/17/2026"}).get_data(as_text=True)
        self.assertIn("on or after the start date", page)
        self.client.post("/my-reports/1/edit", data=form | {"start_date": "11/15/2026"})
        self.assertEqual(self.reports()[0]["data"]["duration_days"], "2")

    def test_older_report_and_draft_keep_their_duration(self):
        old = {name: value for name, value in (LEADER | DETAILS | {"duration_days": "3"}).items()
               if name not in ("step", "action")}
        with self.app.app_context():
            db.submit(db.create_draft(self.pat_id, old), old)
            draft = db.create_draft(self.pat_id, old)
        self.sign_in()
        self.assertIn("11/16/2026", self.client.get("/my-reports/1").get_data(as_text=True))
        self.assertIn('value="11/16/2026"', self.client.get("/my-reports/1/edit").get_data(as_text=True))
        self.client.post("/my-reports/1/edit", data=old | {"end_date": "11/16/2026", "title": "New title"})
        report = self.reports()[0]["data"]
        self.assertEqual((report["title"], report["duration_days"]), ("New title", "3"))
        self.client.post(f"/my-reports/{draft}/continue")
        self.client.post("/trip-report/review")
        self.assertEqual(self.reports()[0]["data"]["end_date"], "11/16/2026")
        self.sign_in_admin()
        self.assertIn("11/14/2026,11/16/2026", self.client.get("/reports.csv").get_data(as_text=True))


class ActivityIdTests(AppTestCase):
    """Each report has the ID of its activity on activities.outdoors.org."""

    ADDRESS = "https://activities.outdoors.org/s/oc-activity/a5UVX0000019J1F2AU/act00021248"

    def post(self, text):
        return self.client.post("/trip-report", data=LEADER | {"activity_id": text})

    def test_an_id_or_a_web_address_gives_the_id(self):
        for text in ("act00021248", " ACT00021248 ", "ACT-00021248", self.ADDRESS, self.ADDRESS + "/",
                     self.ADDRESS + "?language=en_US#top", self.ADDRESS.removeprefix("https://")):
            with self.subTest(text):
                self.assertEqual(fields.clean_activity_id(text.strip()), "act00021248")

    def test_report_keeps_only_the_id(self):
        self.sign_in()
        self.assertIn("/trip-report/details", self.post(self.ADDRESS).location)
        self.client.post("/trip-report/details", data=DETAILS)
        self.assertIn("act00021248", self.client.get("/trip-report/review").get_data(as_text=True))
        self.client.post("/trip-report/review")
        self.assertEqual(self.reports()[0]["data"]["activity_id"], "act00021248")
        self.sign_in_admin()
        self.assertIn("Activity title,Activity ID,", self.client.get("/reports.csv").get_data(as_text=True))
        self.assertIn("Ridge hike,act00021248,", self.client.get("/reports.csv").get_data(as_text=True))

    def test_id_is_required_and_checked(self):
        self.sign_in()
        self.assertIn("Enter the activity ID.", self.post("").get_data(as_text=True))
        no_id = self.ADDRESS.rsplit("/", 1)[0]
        for text in ("21248", "act123", "act000212480", "act0002124x", no_id):
            with self.subTest(text):
                page = self.post(text).get_data(as_text=True)
                self.assertIn("Enter an ID such as act00021248", page)
                self.assertIn(f'value="{text}"', page)  # the typed text stays
        reply = self.client.post("/trip-report/check", data=LEADER | {"activity_id": self.ADDRESS})
        self.assertNotIn("activity_id", reply.get_json())

    def test_older_draft_needs_the_id_and_older_report_does_not(self):
        old = {name: value for name, value in (LEADER | DETAILS).items()
               if name not in ("step", "action", "activity_id")}
        with self.app.app_context():
            db.submit(db.create_draft(self.pat_id, old), old)
            draft = db.create_draft(self.pat_id, old)
        self.sign_in()
        self.client.post(f"/my-reports/{draft}/continue")
        self.assertIn("/trip-report?check=1", self.client.post("/trip-report/review").location)
        self.assertEqual(self.client.get("/my-reports/1").status_code, 200)
        self.client.post("/my-reports/1/edit", data=old | {"activity_id": "", "title": "New title"})
        self.assertEqual(self.reports()[0]["data"]["title"], "New title")
        self.client.post("/my-reports/1/edit", data=old | {"activity_id": self.ADDRESS})
        self.assertEqual(self.reports()[0]["data"]["activity_id"], "act00021248")
        page = self.client.post("/my-reports/1/edit", data=old | {"activity_id": ""}).get_data(as_text=True)
        self.assertIn("Enter the activity ID.", page)


class AuditLogTests(AppTestCase):
    """Admins see who changed what. Each event is saved together with its change."""

    def setUp(self):
        super().setUp()
        with self.app.app_context():
            db._run("DELETE FROM audit_log")  # the accounts that setUp makes
        self.app.config["SMTP_HOST"] = ""
        self.sign_in_admin()

    def events(self):
        with self.app.app_context():
            return db.audit_events()

    def page(self, query=""):
        return self.client.get(f"/audit-log{query}").get_data(as_text=True)

    def add_report(self, **answers):
        data = {name: value for name, value in (LEADER | DETAILS).items() if name not in ("step", "action")} | answers
        with self.app.app_context():
            report_id = db.create_draft(self.pat_id, data)
            db.submit(report_id, data)
        return report_id

    def test_only_admins_see_the_page(self):
        with self.app.app_context():
            db.create_user("dana@example.org", "Dana Data", "coordinator-password-1", "coordinator")
        for email, password in (("pat@example.org", "leader-password-1"), ("dana@example.org", "coordinator-password-1")):
            other = self.app.test_client()
            self.sign_in(email, password, other)
            self.assertEqual(other.get("/audit-log").status_code, 403)
            self.assertNotIn("/audit-log", other.get("/my-reports").get_data(as_text=True))
        self.assertIn("/sign-in", self.app.test_client().get("/audit-log").location)
        self.assertIn('href="/audit-log"', self.client.get("/users").get_data(as_text=True))

    def test_empty_log(self):
        self.assertIn("There are no events.", self.page())

    def test_account_changes(self):
        self.client.post("/users", data={"name": "New Person", "email": "new@example.org", "role": "Leader"})
        self.client.post(f"/users/{self.pat_id}/role", data={"role": "coordinator"})
        self.client.post(f"/users/{self.pat_id}/role", data={"role": "coordinator"})  # no change, so no event
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "0"})
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "0"})
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "1"})
        link = LINK_PATTERN.search(
            self.client.post(f"/users/{self.pat_id}/reset-password").get_data(as_text=True))[1]
        pat = self.app.test_client()
        pat.post(link, data={"new_password": "brand-new-password", "new_password_again": "brand-new-password"})
        events = self.events()
        self.assertEqual([event["action"] for event in reversed(events)],
                         ["user_added", "role_changed", "user_disabled", "user_enabled", "password_reset", "password_changed"])
        self.assertEqual({event["user_name"] for event in events[1:]}, {"Boss Admin"})
        self.assertEqual((events[0]["user_name"], events[0]["target_name"]), ("Pat Rivera", "Pat Rivera"))
        page = self.page()
        self.assertIn("From Leader to Data Coordinator", page)
        self.assertIn("new@example.org", page)
        with self.app.app_context():
            saved = " ".join(str(tuple(row)) for row in db._run("SELECT * FROM audit_log")[0])
            hashes = [row["password_hash"] for row in db._run("SELECT password_hash FROM users")[0]]
        for secret in ("brand-new-password", link, *hashes):
            self.assertNotIn(secret, saved)

    def test_a_failed_change_adds_no_event(self):
        self.client.post("/users", data={"name": "Pat Again", "email": "pat@example.org", "role": "Leader"})
        self.client.post(f"/users/{self.admin_id}/role", data={"role": "leader"})
        self.assertEqual(self.events(), [])

    def test_a_failed_event_undoes_the_change(self):
        with self.app.app_context():
            full = mock.patch("db._log", side_effect=sqlite3.OperationalError("disk full"))
            with full, self.assertRaises(sqlite3.OperationalError):
                db.set_role(self.pat_id, "admin", by=self.admin_id)
            self.assertEqual(db.get_user(self.pat_id)["role"], "leader")

    def test_server_command(self):
        result = self.app.test_cli_runner().invoke(
            args=["create-admin", "--email", "cli@example.org", "--name", "Cli Admin", "--password", "cli-password-12"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("<td>Server</td>", self.page("?person=server"))
        self.assertIn("No events match.", self.page(f"?person={self.admin_id}"))

    def test_deleted_waiver(self):
        report_id = self.add_report()
        self.client.post(f"/waivers/report/{report_id}", data={"waiver": [
            (io.BytesIO(b"%PDF-1.7 a"), "signed.pdf"), (io.BytesIO(b"%PDF-1.7 b"), "<roster>.pdf")]})
        with self.app.app_context():
            waiver_id = db.list_waivers(report_id)[0]["id"]
        self.client.post(f"/waivers/{waiver_id}/delete", data={"reason": ""})
        self.assertEqual(self.events(), [])
        for _ in range(2):
            self.client.post(f"/waivers/{waiver_id}/delete", data={"reason": "The <wrong> activity"})
        self.assertEqual(len(self.events()), 1)
        page = self.page()
        self.assertIn("signed.pdf, &lt;roster&gt;.pdf", page)
        self.assertIn("Reason: The &lt;wrong&gt; activity", page)
        self.assertIn("signed.pdf", self.page("?q=wrong+activity"))
        self.assertIn("by Boss Admin", page)
        self.assertIn("Not sent", page)
        self.assertIn(f'href="/report/{report_id}"', page)

    def test_csv_downloads(self):
        self.add_report()
        self.add_report(title="River walk")
        with self.app.app_context():
            db.create_user("dana@example.org", "Dana Data", "coordinator-password-1", "coordinator")
            db._run("DELETE FROM audit_log")
        dana, sam = self.app.test_client(), self.app.test_client()
        self.sign_in("dana@example.org", "coordinator-password-1", dana)
        self.sign_in("sam@example.org", "leader-password-2", sam)
        self.client.get("/reports.csv")
        dana.get("/reports.csv?q=<river>+walk&year=2026&sort=latest")
        dana.get("/reports.csv?q=walk")
        dana.head("/reports.csv")
        self.assertEqual(sam.get("/reports.csv").status_code, 403)
        events = self.events()
        self.assertEqual([(event["user_name"], event["details"]["reports"], event["details"]["filters"]) for event in events],
                         [("Dana Data", 1, {"q": "walk"}), ("Dana Data", 0, {"q": "<river> walk", "year": "2026"}),
                          ("Boss Admin", 2, {})])
        page = self.page("?event=csv_downloaded")
        for text in ("2 reports", "No filters", "1 report\n", "Search: &lt;river&gt; walk", "Year: 2026"):
            self.assertIn(text, page)

    def test_report_edit_shows_old_and_new_answers(self):
        report_id = self.add_report()
        with self.app.app_context():
            db.correct_reports(self.sam_id, lambda data: data | {"title": "River walk", fields.MILES: {"Lee Sam": "2.5"}})
        page = self.page()
        for text in ("<summary>Activity title, Participant miles</summary>", "<dd>Ridge hike</dd>", "<dd>River walk</dd>",
                     "<dd>Lee Sam: 2.5</dd>", "<td>Sam Lee</td>", f'href="/report/{report_id}"'):
            self.assertIn(text, page)

    def test_search_and_filters(self):
        report_id = self.add_report()
        with self.app.app_context():
            db.correct_reports(self.sam_id, lambda data: data | {"title": "River walk"}, report_id)
            db.set_role(self.pat_id, "coordinator", by=self.admin_id)
            # 02:00 UTC on June 2 is the evening of June 1 in New York.
            db._run("UPDATE audit_log SET at = '2026-06-02T02:00:00+00:00'")
            db._run("UPDATE report_edits SET edited_at = '2026-06-05T16:00:00+00:00'")
        role, edit = "<td>Role changed</td>", "<td>Report edited</td>"
        for query, expected in (
            ("", {role, edit}),
            ("?event=role_changed", {role}),
            (f"?person={self.sam_id}", {edit}),
            ("?q=RIDGE+river", {edit}),  # words from the old and the new title
            ("?q=pat%40example.org", {role}),
            ("?from=06/02/2026", {edit}),
            ("?to=06/01/2026", {role}),
            ("?from=06/01/2026&to=06/05/2026", {role, edit}),
            ("?event=bad", set()),
            ("?person=999", set()),
            ("?q=nothing", set()),
        ):
            with self.subTest(query):
                page = self.page(query)
                self.assertEqual({text for text in (role, edit) if text in page}, expected)
                self.assertEqual("No events match." in page, not expected)
        page = self.page("?from=June")
        self.assertIn("Enter the date as MM/DD/YYYY.", page)
        self.assertIn('value="June"', page)
        self.assertIn(role, page)  # a wrong date does not hide events
        self.assertIn("Enter a date on or after the “From date”.", self.page("?from=06/05/2026&to=06/01/2026"))

    def test_pages(self):
        with self.app.app_context():
            for n in range(205):
                db._run("INSERT INTO audit_log (at, user_id, action, target_user_id) VALUES (?, ?, 'password_reset', ?)",
                        (f"2026-06-01T00:{n // 60:02}:{n % 60:02}+00:00", self.admin_id, self.pat_id))
        for query, rows, newer, older in (("", 100, False, True), ("?page=2", 100, True, True), ("?page=3", 5, True, False),
                                          ("?page=99", 5, True, False), ("?page=-1", 100, False, True), ("?page=x", 100, False, True)):
            with self.subTest(query):
                page = self.page(query)
                self.assertEqual(page.count("<td>Password reset</td>"), rows)
                self.assertEqual(("Newer events" in page, "Older events" in page), (newer, older))
        self.assertIn("?page=3&amp;q=pat#events", self.page("?q=pat&page=2"))


class RecordNumberTests(AppTestCase):
    """The number in the record ID starts at 0001 each year."""

    def submit_at(self, when):
        with self.app.app_context(), mock.patch("db._now", return_value=when):
            report_id = db.create_draft(self.pat_id, {})
            db.submit(report_id, {})
            return db.get(report_id)["record_id"]

    def test_numbers_start_again_each_year(self):
        times = ["2026-12-30T12:00:00+00:00", "2026-12-31T12:00:00+00:00", "2027-01-01T12:00:00+00:00"]
        self.assertEqual([self.submit_at(when) for when in times], ["REC-2026-0001", "REC-2026-0002", "REC-2027-0001"])

    def test_year_is_the_submit_year_and_drafts_have_no_number(self):
        with self.app.app_context():
            with mock.patch("db._now", return_value="2026-12-31T12:00:00+00:00"):
                kept, deleted = db.create_draft(self.pat_id, {}), db.create_draft(self.pat_id, {})
            self.assertIsNone(db.get(kept)["record_id"])
            db.delete_draft(deleted, self.pat_id)
            with mock.patch("db._now", return_value="2027-01-02T12:00:00+00:00"):
                db.submit(kept, {})
                db.submit(kept, {})  # a second submit does not change the number
            self.assertEqual(db.get(kept)["record_id"], "REC-2027-0001")
        self.assertEqual(self.submit_at("2027-01-03T12:00:00+00:00"), "REC-2027-0002")

    def test_inserted_reports_get_numbers(self):
        with self.app.app_context():
            for when in ("2015-05-01", "2016-05-01", "2015-06-01"):
                db._run(
                    "INSERT INTO reports (user_id, status, created_at, updated_at, submitted_at) "
                    "VALUES (?, 'submitted', ?, ?, ?)", (self.pat_id, when, when, when)
                )
            ids = [report["record_id"] for report in reversed(db.submitted_reports())]
        self.assertEqual(ids, ["REC-2015-0001", "REC-2016-0001", "REC-2015-0002"])

    def test_migration_numbers_old_reports_in_time_order(self):
        with self.app.app_context():
            with db.closing(db._connect()) as connection:
                connection.executescript("""
                    ALTER TABLE users DROP COLUMN last_sign_in_at;  -- from migration 008
                    ALTER TABLE users DROP COLUMN last_seen_at;
                    ALTER TABLE users DROP COLUMN inactive_from;
                    DROP TABLE audit_log;  -- from migration 007
                    DROP TRIGGER reports_number_on_submit;
                    DROP TRIGGER reports_number_on_insert;
                    DROP INDEX reports_year_number;
                    ALTER TABLE reports DROP COLUMN number;
                    PRAGMA user_version = 5;
                """)
                for status, when in (("submitted", "2026-02-02"), ("draft", None), ("submitted", "2026-01-01"),
                                     ("submitted", "2025-01-01")):
                    connection.execute(
                        "INSERT INTO reports (user_id, status, created_at, updated_at, submitted_at) "
                        "VALUES (?, ?, 't', 't', ?)", (self.pat_id, status, when)
                    )
                connection.commit()
            db.init()
            ids = [db.get(number)["record_id"] for number in (1, 2, 3, 4)]
        self.assertEqual(ids, ["REC-2026-0002", None, "REC-2026-0001", "REC-2025-0001"])
        self.assertEqual(self.submit_at("2026-03-03"), "REC-2026-0003")


class LastActiveTests(AppTestCase):
    def set_times(self, user_id, **days_ago):
        with self.app.app_context():
            for column, days in days_ago.items():
                db._run(f"UPDATE users SET {column} = ? WHERE id = ?", (db._ago(days=days), user_id))

    def user(self, user_id):
        with self.app.app_context():
            return db.get_user(user_id)

    def names(self, query=""):
        page = self.client.get(f"/users?{query}").get_data(as_text=True)
        return [name for name in ("Boss Admin", "Pat Rivera", "Sam Lee") if f"<td>{name}" in page]

    def test_sign_in_and_visits_are_recorded(self):
        self.assertIsNone(self.user(self.pat_id)["last_seen_at"])
        self.sign_in(password="wrong")
        self.assertIsNone(self.user(self.pat_id)["last_sign_in_at"])
        self.sign_in()
        self.assertTrue(self.user(self.pat_id)["last_sign_in_at"])
        self.set_times(self.pat_id, last_sign_in_at=20, last_seen_at=10)
        before = self.user(self.pat_id)
        self.client.get("/my-reports")  # still signed in, so there is no new sign-in
        after = self.user(self.pat_id)
        self.assertEqual(after["last_sign_in_at"], before["last_sign_in_at"])
        self.assertGreater(after["last_seen_at"], before["last_seen_at"])
        with mock.patch("db._run", wraps=db._run) as run:  # the next page does not write again
            self.client.get("/my-reports")
        self.assertFalse([call for call in run.call_args_list if call.args[0].startswith("UPDATE")])

    def test_users_page_shows_and_filters_the_last_visit(self):
        self.sign_in_admin()
        self.set_times(self.pat_id, last_seen_at=100, last_sign_in_at=120)
        page = self.client.get("/users").get_data(as_text=True)
        self.assertIn("No record", page)
        self.assertIn("Last sign-in", page)
        self.assertNotIn("The app disables an account", page)
        for query, expected in (("seen=recent", ["Boss Admin"]), ("seen=90", ["Pat Rivera"]), ("seen=365", []),
                                ("seen=none", ["Sam Lee"]), ("seen=bad", ["Boss Admin", "Pat Rivera", "Sam Lee"])):
            with self.subTest(query):
                self.assertEqual(self.names(query), expected)
        reply = self.client.post(f"/users/{self.pat_id}/active?seen=90", data={"active": "0"})
        self.assertIn("seen=90", reply.location)  # the filter stays

    def test_inactive_accounts_are_disabled(self):
        for user_id in (self.admin_id, self.pat_id, self.sam_id):
            self.set_times(user_id, inactive_from=500)
        self.set_times(self.sam_id, last_seen_at=300)
        self.client.get("/sign-in")
        self.assertTrue(self.user(self.pat_id)["active"])  # without the setting, nothing happens
        self.app.config["DISABLE_INACTIVE_DAYS"] = 365
        self.assertIn("Your account is disabled.", self.sign_in().get_data(as_text=True))  # old accounts cannot slip in first
        self.assertFalse(self.user(self.pat_id)["active"])
        self.assertTrue(self.user(self.sam_id)["active"])
        self.assertTrue(self.user(self.admin_id)["active"])  # never an admin
        self.sign_in_admin()
        self.assertIn("after 365 days", self.client.get("/users").get_data(as_text=True))
        log = self.client.get("/audit-log?event=user_expired").get_data(as_text=True)
        self.assertIn("No activity for 365 days", log)
        self.assertIn("Pat Rivera", log)
        # An enabled account gets the full number of days again.
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "1"})
        with self.app.app_context():
            db.disable_inactive(365)
        self.assertTrue(self.user(self.pat_id)["active"])

    def test_seeded_accounts_get_the_full_number_of_days(self):
        with self.app.app_context():
            db._run("UPDATE users SET inactive_from = NULL, created_at = '2015-01-01T00:00:00+00:00'")
            db.disable_inactive(365)
        self.assertTrue(self.user(self.pat_id)["active"])
        self.assertTrue(self.user(self.pat_id)["inactive_from"])

    def test_setting(self):
        for text, expected in (("", 0), ("0", 0), ("365", 365)):
            with mock.patch.dict("os.environ", DISABLE_INACTIVE_DAYS=text):
                self.assertEqual(inactive_days(), expected)
        for text in ("5", "-40", "a year", "1.5"):
            with mock.patch.dict("os.environ", DISABLE_INACTIVE_DAYS=text), self.assertRaises(RuntimeError):
                inactive_days()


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

    def test_role_must_be_a_known_role(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert(
                "INSERT INTO users (email, name, role, password_hash, created_at) VALUES ('x@y.org', 'X', 'owner', 'h', 't')"
            )


if __name__ == "__main__":
    unittest.main()
