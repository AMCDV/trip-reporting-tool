"""End-to-end (E2E) tests in a real browser. Run with: make e2e-test

These tests are for static/app.js and for full tasks. Put tests of rules in tests/, because those tests are faster.
Each test starts the app with a new database on this computer. No email is sent.
"""

import logging
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth
import db
from app import create_app

logging.getLogger("werkzeug").setLevel(logging.ERROR)  # hide one line for each request

OPTIONS = {  # fixed lists, so edits to options.toml do not break the tests
    "committees": ["Hiking", "Paddling"],
    "regions": ["Delaware", "Other"],
    "paces": ["Easy"],
    "terrains": ["Soft ground"],
    "paddling_classes": ["Class A"],
    "distance_choices": ["Field Trips: 5 Miles"],
    "paddling_default_distance": "10",
}


class E2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        smtp = mock.patch("waiver.smtplib.SMTP")
        self.mail = smtp.start().return_value
        self.addCleanup(smtp.stop)
        settings = {
            "TESTING": True, "SECRET_KEY": "test", "DATABASE": str(Path(folder.name) / "test.db"),
            "SESSION_COOKIE_SECURE": False, "DISABLE_INACTIVE_DAYS": 0,
            "SMTP_HOST": "smtp.test", "SMTP_PORT": 587, "SMTP_SECURITY": "starttls", "SMTP_USER": "",
            "SMTP_PASSWORD": "", "MAIL_FROM": "app@example.org", "WAIVER_EMAIL": "office@example.org",
        }
        with mock.patch.dict("os.environ", {"ADMIN_EMAIL": "", "ADMIN_PASSWORD": ""}):
            self.app = create_app(settings)
        self.app.config["OPTIONS"] = OPTIONS
        auth._failures.clear()
        with self.app.app_context():
            db.create_user("boss@example.org", "Boss Admin", "admin-password-1", "admin")
            db.create_user("pat@example.org", "Pat Rivera", "leader-password-1")
            db.create_user("sam@example.org", "Sam Lee", "leader-password-2")

        server = make_server("127.0.0.1", 0, self.app, threaded=True)  # 0: use any free port
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.site = f"http://127.0.0.1:{server.server_port}"

        context = self.browser.new_context(base_url=self.site)
        self.addCleanup(context.close)
        # Do not load the fonts from the internet. Then the tests do not need a connection.
        context.route(lambda address: not address.startswith(self.site), lambda route: route.abort())
        self.page = context.new_page()
        self.script_errors = []
        self.page.on("pageerror", lambda error: self.script_errors.append(str(error)))

    def tearDown(self):
        self.assertEqual(self.script_errors, [])

    def sign_in(self, email="pat@example.org", password="leader-password-1"):
        self.page.goto("/sign-in")
        self.page.get_by_label("Email address").fill(email)
        self.page.get_by_label("Password").fill(password)
        self.page.get_by_role("button", name="Sign in").click()
        expect(self.page.get_by_role("button", name="Sign out")).to_be_visible()

    def button(self, name):
        """Find a button that people can see. The form also has a hidden "Next" button for the Enter key."""
        return self.page.get_by_role("button", name=name, exact=True)

    def fill_leader_step(self):
        self.page.get_by_label("Activity title").fill("Creek paddle")
        self.page.get_by_label("Activity ID").fill("act00021248")
        self.page.get_by_label("Activity start date", exact=True).fill("11/14/2026")
        self.page.get_by_label("No", exact=True).check()

    def test_leader_submits_a_report_and_uploads_a_waiver(self):
        page = self.page
        self.sign_in()
        page.goto("/trip-report")
        self.fill_leader_step()
        self.button("Next").click()

        # The questions change with the committee and the type of distance.
        expect(page.get_by_role("heading", name="Activity details")).to_be_visible()
        page.get_by_label("Sponsoring committee").select_option("Hiking")
        expect(page.get_by_label("Pace")).to_be_visible()
        expect(page.get_by_label("Class", exact=True)).to_be_hidden()
        page.get_by_label("Select a distance from the recognition guidelines").check()
        expect(page.get_by_label("Distance from recognition guidelines")).to_be_visible()
        expect(page.get_by_label("Distance in miles")).to_be_hidden()
        page.get_by_label("Sponsoring committee").select_option("Paddling")
        expect(page.get_by_label("Pace")).to_be_hidden()
        expect(page.get_by_label("Distance from recognition guidelines")).to_be_hidden()
        expect(page.get_by_label("Distance in miles")).to_have_value("10")

        page.get_by_label("Class", exact=True).select_option("Class A")
        page.get_by_label("Number of participants").fill("2")
        page.get_by_label("Participant names").fill("Pat Rivera\nSam Lee")
        page.get_by_label("Location region").select_option("Delaware")
        page.get_by_label("Activity report").fill("Good day.")
        self.button("Next").click()
        expect(page.get_by_role("heading", name="Review and submit")).to_be_visible()
        self.button("Submit report").click()
        expect(page.get_by_text("Report saved.")).to_be_visible()

        # A second click must not send the files again. Playwright cannot read a page that is loading the next one.
        # So the page records the state of the button after app.js changes it.
        page.evaluate("""document.addEventListener("submit", (event) => {
            const button = event.target.querySelector("button[type=submit]");
            sessionStorage.setItem("button", `${button.textContent} ${button.disabled}`);
        })""")
        page.get_by_label("Waiver files", exact=True).set_input_files(
            {"name": "waiver.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7 test file"})
        self.button("Upload and send").click()
        expect(page.get_by_text("1 file sent to office@example.org.")).to_be_visible()
        self.assertEqual(page.evaluate("sessionStorage.getItem('button')"), "Uploading true")
        self.assertEqual(self.mail.send_message.call_count, 1)

    def test_autosave_and_the_warning_about_unsaved_changes(self):
        page = self.page
        self.sign_in()
        page.clock.install()
        page.goto("/trip-report")
        state = page.locator("#save-state")
        page.get_by_label("Activity title").press_sequentially("Ridge hike")
        expect(state).to_have_text("Unsaved changes")

        warnings = []
        def stay(dialog):
            warnings.append(dialog.type)
            dialog.dismiss()
        page.on("dialog", stay)
        with page.expect_event("dialog"):
            page.get_by_role("link", name="Report a problem").click(no_wait_after=True)
        self.assertEqual(warnings, ["beforeunload"])
        expect(page.get_by_label("Activity title")).to_have_value("Ridge hike")

        page.clock.fast_forward(31_000)  # the app saves every 30 seconds
        expect(state).to_have_text("All changes saved")
        page.get_by_role("link", name="Report a problem").click()
        expect(page.get_by_role("heading", name="Report a problem")).to_be_visible()
        self.assertEqual(len(warnings), 1)
        page.goto("/trip-report")
        expect(page.get_by_label("Activity title")).to_have_value("Ridge hike")

    def test_dates_show_an_error_and_the_calendar_corrects_it(self):
        page = self.page
        # The calendar is a window of the browser. A test cannot select a day in it, so only record that it opens.
        page.add_init_script("HTMLInputElement.prototype.showPicker = function () { window.openedWith = this.value; }")
        self.sign_in()
        page.goto("/trip-report")
        start = page.get_by_label("Activity start date", exact=True)
        start.fill("tomorrow")
        start.press("Tab")
        expect(page.locator("#start_date-error")).to_be_visible()
        expect(start).to_have_attribute("aria-invalid", "true")

        box = page.locator(".date-field").filter(has=page.locator("#start_date"))
        box.locator(".date-native").fill("2026-11-14")
        expect(start).to_have_value("11/14/2026")
        expect(page.locator("#start_date-error")).to_be_hidden()
        page.get_by_role("button", name="Open calendar: activity end date").click()
        self.assertEqual(page.evaluate("window.openedWith"), "2026-11-14")  # the end date starts at the start date

    def test_filter_changes_the_list_without_a_new_page(self):
        page = self.page
        self.sign_in("boss@example.org", "admin-password-1")
        page.goto("/users")
        page.evaluate("window.samePage = true")
        rows = page.locator("#results tbody tr")
        expect(rows).to_have_count(3)
        page.get_by_role("searchbox", name="Name or email address").press_sequentially("sam")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("Sam Lee")
        expect(page).to_have_url(re.compile(r"/users\?q=sam$"))
        page.get_by_role("link", name="Clear filters").click()
        expect(rows).to_have_count(3)
        page.go_back()
        expect(rows).to_have_count(1)
        expect(page.get_by_role("searchbox", name="Name or email address")).to_have_value("sam")
        self.assertTrue(page.evaluate("window.samePage"))

    def test_app_asks_before_it_disables_an_account(self):
        page = self.page
        self.sign_in("boss@example.org", "admin-password-1")
        page.goto("/users")
        # Filter first. The question must also work for rows that the filter adds.
        page.get_by_role("searchbox", name="Name or email address").fill("sam")
        row = page.locator("#results tbody tr")
        expect(row).to_have_count(1)
        question = page.get_by_role("dialog")
        sent = []
        page.on("request", lambda request: sent.append(request.url) if request.method == "POST" else None)

        row.get_by_role("button", name="Disable account").click()
        expect(question).to_contain_text("Disable the account for Sam Lee?")
        question.get_by_role("button", name="Cancel").click()
        expect(question).to_be_hidden()
        page.wait_for_timeout(500)  # a wrong request would start in this time
        self.assertEqual(sent, [])
        expect(row.locator(".tag")).to_contain_text("Active")

        row.get_by_role("button", name="Disable account").click()
        question.get_by_role("button", name="Disable account").click()
        expect(row.locator(".tag")).to_contain_text("Disabled")
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
