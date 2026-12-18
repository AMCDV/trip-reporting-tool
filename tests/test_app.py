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
        client.post("/", data=LEADER)
        client.post("/details", data=DETAILS)
        return client.post("/review")


class SignInTests(AppTestCase):
    def test_pages_need_sign_in(self):
        for path in ("/", "/details", "/review", "/users", "/account/password"):
            self.assertIn("/sign-in", self.client.get(path).location, path)

    def test_wrong_password_and_unknown_email_look_the_same(self):
        wrong = self.sign_in(password="not-the-password").get_data(as_text=True)
        unknown = self.sign_in(email="nobody@example.org").get_data(as_text=True)
        self.assertIn("The email address or password is not correct.", wrong)
        self.assertIn("The email address or password is not correct.", unknown)
        self.assertIn("/sign-in", self.client.get("/").location)

    def test_email_ignores_upper_and_lower_case(self):
        self.assertIn("/", self.sign_in(email="PAT@Example.ORG").location)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_empty_fields(self):
        self.assertIn("Enter your email address and password.", self.sign_in("", "").get_data(as_text=True))

    def test_each_role_goes_to_its_own_page(self):
        self.assertTrue(self.sign_in().location.endswith("/"))
        other = self.app.test_client()
        self.assertTrue(self.sign_in("boss@example.org", "admin-password-1", other).location.endswith("/"))

    def test_sign_out(self):
        self.sign_in()
        self.assertEqual(self.client.get("/").status_code, 200)
        self.client.post("/sign-out")
        self.assertIn("/sign-in", self.client.get("/").location)

    def test_new_sign_in_clears_the_old_draft(self):
        self.sign_in()
        self.client.post("/", data=LEADER)
        self.sign_in("sam@example.org", "leader-password-2")
        with self.client.session_transaction() as session:
            self.assertNotIn("draft_id", session)

    def test_disabled_account_loses_access_at_once(self):
        self.sign_in()
        self.assertEqual(self.client.get("/").status_code, 200)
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
        self.assertTrue(self.sign_in().location.endswith("/"))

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
        self.assertTrue(self.sign_in(password="a-new-password-1", client=other).location.endswith("/"))

    def test_mistakes_are_refused(self):
        self.sign_in()
        self.assertIn("current password is not correct", self.change(current="wrong"))
        self.assertIn("do not match", self.change(again="something-else-1"))
        self.assertIn("12 characters or more", self.change(new="short", again="short"))
        other = self.app.test_client()
        self.assertTrue(self.sign_in(client=other).location.endswith("/"))  # the old password still works

    def test_page_needs_sign_in(self):
        self.assertIn("/sign-in", self.client.post("/account/password", data={}).location)


class ReportTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_first_page_starts_with_the_account_details(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('value="pat@example.org"', page)
        self.assertIn('value="Pat Rivera"', page)

    def test_full_report(self):
        self.assertIn("/details", self.client.post("/", data=LEADER).location)
        self.assertIn("/review", self.client.post("/details", data=DETAILS).location)
        self.assertIn("/done", self.client.post("/review").location)
        self.client.post("/review")  # a double click must not make a second report
        [report] = self.reports()
        self.assertEqual(report["data"]["participants"], "6")
        self.assertEqual(report["user_id"], self.pat_id)
        self.assertNotIn("paddling_class", report["data"])
        self.assertIn(report["record_id"], self.client.get("/done").get_data(as_text=True))

    def test_paddling_report(self):
        self.client.post("/", data=LEADER)
        paddling = DETAILS | {"committee": "Paddling", "paddling_class": "[Class A]", "pace": "", "terrain": ""}
        self.client.post("/details", data=paddling)
        self.client.post("/review")
        self.assertNotIn("pace", self.reports()[0]["data"])

    def test_canceled_activity_skips_details(self):
        self.assertIn("/review", self.client.post("/", data=LEADER | {"canceled": "Yes"}).location)
        self.assertIn("/done", self.client.post("/review").location)
        self.assertNotIn("report", self.reports()[0]["data"])

    def test_bad_answers_show_errors(self):
        page = self.client.post("/", data=LEADER | {"start_date": "2026-11-14"}).get_data(as_text=True)
        self.assertIn("Enter the date as MM/DD/YYYY.", page)
        self.client.post("/", data=LEADER)
        bad = DETAILS | {"participants": "1", "region": "Other", "distance": "2.45"}
        page = self.client.post("/details", data=bad).get_data(as_text=True)
        self.assertIn("2 or more", page)
        self.assertIn("Enter the correct region.", page)
        self.assertIn("one decimal", page)

    def test_review_cannot_skip_details(self):
        self.client.post("/", data=LEADER)
        self.assertIn("/details", self.client.post("/review").location)
        self.assertEqual(self.reports(), [])

    def test_a_draft_belongs_to_one_account(self):
        self.client.post("/", data=LEADER)
        with self.client.session_transaction() as session:
            pat_draft = session["draft_id"]
        sam = self.app.test_client()
        self.sign_in("sam@example.org", "leader-password-2", sam)
        with sam.session_transaction() as session:  # Sam tries to use Pat's draft
            session["draft_id"] = pat_draft
        self.assertTrue(sam.get("/details").location.endswith("/"))  # no draft for Sam: back to step 1
        self.assertNotIn("pat@example.org", sam.get("/").get_data(as_text=True))
        sam.post("/review")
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
        self.assertNotIn("REC-", sam.get("/done", follow_redirects=True).get_data(as_text=True))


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
        self.client.post("/", data=LEADER | {"title": "=1+1", "canceled": "Yes"})
        self.client.post("/review")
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
        self.assertTrue(self.sign_in("new@example.org", password, newcomer).location.endswith("/"))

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
        self.assertTrue(self.sign_in(password=password, client=other).location.endswith("/"))

    def test_admin_disables_and_enables(self):
        self.sign_in_admin()
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "0"})
        other = self.app.test_client()
        self.assertIn("not correct", self.sign_in(client=other).get_data(as_text=True))
        self.client.post(f"/users/{self.pat_id}/active", data={"active": "1"})
        self.assertTrue(self.sign_in(client=other).location.endswith("/"))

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
        self.assertTrue(self.sign_in(password="brand-new-password").location.endswith("/"))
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
