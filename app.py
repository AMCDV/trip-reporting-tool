"""AMC-DV activity report. This file starts the app. See README.md.

auth.py     sign in, sign out, and who may open which page
report.py   pages for activity leaders
admin.py    pages for data coordinators and admins (all reports) and for admins (accounts)
audit.py    the events of the audit log
waiver.py   upload waiver files and email them
feedback.py how to report a problem or request a feature
fields.py   the questions and their rules
db.py       the database. The table layout is in migrations/
"""

import os
import sqlite3
import sys
import tomllib
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import click
from dotenv import load_dotenv
from flask import Flask, g, render_template
from flask_wtf.csrf import CSRFError, CSRFProtect

import admin
import auth
import db
import feedback
import report
import waiver

# Year, month, and the number of the release in that month. See "Make a release" in README.md.
VERSION = "2027.01.1"
HERE = Path(__file__).parent
ROSTER_EMAIL = "activityreport@amcdv.org"
DEFAULT_FEEDBACK_EMAIL = "systemadmin@amcdv.org"  # to change it, set FEEDBACK_EMAIL in .env


def seed_first_admin(app):
    """If the database has no accounts, make one admin from ADMIN_EMAIL and ADMIN_PASSWORD in .env."""
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if db.count_users() == 0 and email and password:
        db.create_user(email, os.environ.get("ADMIN_NAME", "Admin"), password, role="admin")
        app.logger.warning("First admin %s made. Delete ADMIN_PASSWORD from .env now.", email)


def email_settings():
    """Read the settings for waiver emails. Without SMTP_HOST the app saves files but cannot send them."""
    port = int(os.environ.get("SMTP_PORT") or 587)
    user = os.environ.get("SMTP_USER", "")
    security = (os.environ.get("SMTP_SECURITY") or ("ssl" if port == 465 else "starttls")).lower()
    if security not in ("starttls", "ssl", "none"):
        raise RuntimeError("SMTP_SECURITY must be starttls, ssl, or none.")
    return {
        "SMTP_HOST": os.environ.get("SMTP_HOST", ""),
        "SMTP_PORT": port,
        "SMTP_USER": user,
        "SMTP_PASSWORD": os.environ.get("SMTP_PASSWORD", ""),
        "SMTP_SECURITY": security,
        "MAIL_FROM": os.environ.get("MAIL_FROM") or user,
        "WAIVER_EMAIL": os.environ.get("WAIVER_EMAIL") or ROSTER_EMAIL,
    }


def inactive_days():
    """Read the number of days with no activity before the app disables an account. 0 means never."""
    text = os.environ.get("DISABLE_INACTIVE_DAYS", "").strip()
    if text in ("", "0"):
        return 0
    if not text.isdecimal() or int(text) < 30:
        raise RuntimeError("DISABLE_INACTIVE_DAYS must be a number of 30 or more. Use 0 to never disable an account.")
    return int(text)


def has_placeholders(options):
    """Return True if a drop-down list has a choice in [square brackets]. See options.toml."""
    lists = [value for value in options.values() if isinstance(value, list)]
    return any(choice.startswith("[") for choices in lists for choice in choices)


def create_app(test_settings=None):
    if not test_settings:  # tests must not read the real .env file
        load_dotenv(HERE / ".env")
        # Not app.logger: it hides messages below "warning" on a real server.
        print(f"AMC-DV activity report, version {VERSION}", file=sys.stderr, flush=True)
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        DATABASE=os.environ.get("DATABASE") or str(HERE / "data" / "reports.db"),
        ROSTER_EMAIL=ROSTER_EMAIL,
        # Gets reports of problems and requests for features.
        FEEDBACK_EMAIL=os.environ.get("FEEDBACK_EMAIL", "").strip() or DEFAULT_FEEDBACK_EMAIL,
        TIME_ZONE=os.environ.get("TIME_ZONE", "America/New_York"),  # for times shown to people
        SESSION_COOKIE_SAMESITE="Lax",
        # Set HTTPS_ONLY=yes on the real server.
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY", "").lower() == "yes",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        DISABLE_INACTIVE_DAYS=inactive_days(),
        MAX_CONTENT_LENGTH=200_000,
        WTF_CSRF_TIME_LIMIT=None,  # leaders can take a long time to write a report
    )
    app.config.update(email_settings())
    app.config.update(test_settings or {})

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Set SECRET_KEY in the .env file.")

    with open(HERE / "options.toml", "rb") as file:
        app.config["OPTIONS"] = tomllib.load(file)
    if has_placeholders(app.config["OPTIONS"]):
        app.logger.warning("options.toml still has placeholder choices. Replace them before real use.")

    # The CSRF check reads the form. So load the account and set the upload limit before it.
    app.before_request(auth.load_user)
    app.before_request(waiver.allow_large_upload)
    CSRFProtect(app)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db.init()
        seed_first_admin(app)

    app.register_blueprint(auth.pages)
    app.register_blueprint(report.pages)
    app.register_blueprint(admin.pages)
    app.register_blueprint(waiver.pages)
    app.register_blueprint(feedback.pages)

    @app.context_processor
    def shared_values():
        return {
            "options": app.config["OPTIONS"],
            "role_names": auth.ROLES,
            "is_coordinator": bool(g.get("user") and auth.is_coordinator(g.user)),
            "roster_email": app.config["ROSTER_EMAIL"],
            "waiver_email": app.config["WAIVER_EMAIL"],
            "feedback_email": app.config["FEEDBACK_EMAIL"],
            "version": VERSION,
        }

    @app.template_filter("local_time")
    def local_time(stamp):
        """Show a stored UTC time as local time, for example 12/21/2026 8:30 PM."""
        if not stamp:
            return "—"
        moment = datetime.fromisoformat(stamp).astimezone(ZoneInfo(app.config["TIME_ZONE"]))
        return f"{moment:%m/%d/%Y} {moment.hour % 12 or 12}:{moment:%M %p}"

    @app.url_defaults
    def add_file_version(endpoint, values):
        """Give a changed CSS or script file a new address, so that no browser or proxy shows an old copy."""
        if endpoint == "static":
            file = Path(app.static_folder) / values["filename"]
            if file.is_file():
                values["v"] = int(file.stat().st_mtime)

    @app.errorhandler(CSRFError)
    def expired_page(error):
        return render_template(
            "message.html", heading="This page expired", text="Go back. Reload the page. Then try again."
        ), 400

    @app.errorhandler(403)
    def not_allowed(error):
        return render_template(
            "message.html", heading="No access", text="Your account cannot open this page. Ask an admin."
        ), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("message.html", heading="Page not found", text="Check the address. Then try again."), 404

    @app.errorhandler(413)
    def too_large(error):
        text = f"The maximum size of one upload is {waiver.MAX_UPLOAD_MB} MB. Go back. Select fewer or smaller files."
        return render_template("message.html", heading="The upload is too large", text=text), 413

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.password_option()
    def create_admin_command(email, name, password):
        """Add an admin account. Use it to make the first admin or to add another."""
        try:
            db.create_user(email, name, password, role="admin")
        except (ValueError, sqlite3.IntegrityError) as error:
            raise click.ClickException(str(error)) from error
        print(f"Admin {email} saved.")

    @app.cli.command("set-password")
    @click.option("--email", prompt=True)
    @click.password_option()
    def set_password_command(email, password):
        """Set a new password for an account. Use it if an admin forgets the password."""
        user = db.get_user_by_email(email)
        if not user:
            raise click.ClickException(f"No account has the email address {email}.")
        try:
            db.set_password(user["id"], password)
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        print(f"Password saved for {email}.")

    def save_backup():
        folder = HERE / "backups"
        folder.mkdir(exist_ok=True)
        destination = folder / f"reports-{datetime.now():%Y-%m-%d-%H%M%S}.db"
        db.backup(destination)
        print(f"Saved {destination}")

    @app.cli.command("backup")
    def backup_command():
        """Copy the database into the backups folder."""
        save_backup()

    @app.cli.command("seed")
    @click.argument("file", type=click.File(encoding="utf-8"))
    def seed_command(file):
        """Load old reports from a SQL file. Use "-" to read from standard input."""
        if not any(user["role"] == "admin" for user in db.list_users()):
            raise click.ClickException("Make the first admin. Then run this command again.")
        sql = file.read()
        save_backup()
        users, reports = db.count_users(), db.count_reports()
        try:
            changed = db.run_script(sql)
        except (ValueError, sqlite3.Error) as error:
            raise click.ClickException(f"Nothing was added. {error}") from error
        print(f"Added {db.count_users() - users} accounts and {db.count_reports() - reports} reports.")
        print(f"Rows added or changed in total: {changed}")

    return app
