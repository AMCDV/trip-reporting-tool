"""AMC-DV activity report. This file starts the app. See README.md.

auth.py     sign in, sign out, and who may open which page
report.py   pages for activity leaders
admin.py    pages for admins (reports and accounts)
fields.py   the questions and their rules
db.py       the database. The table layout is in migrations/
"""

import os
import sqlite3
import tomllib
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import click
from dotenv import load_dotenv
from flask import Flask, render_template
from flask_wtf.csrf import CSRFError, CSRFProtect

import admin
import auth
import db
import report

HERE = Path(__file__).parent


def seed_first_admin(app):
    """If the database has no accounts, make one admin from ADMIN_EMAIL and ADMIN_PASSWORD in .env."""
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if db.count_users() == 0 and email and password:
        db.create_user(email, os.environ.get("ADMIN_NAME", "Admin"), password, role="admin")
        app.logger.warning("First admin %s made. Delete ADMIN_PASSWORD from .env now.", email)


def create_app(test_settings=None):
    if not test_settings:  # tests must not read the real .env file
        load_dotenv(HERE / ".env")
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        DATABASE=os.environ.get("DATABASE") or str(HERE / "data" / "reports.db"),
        ROSTER_EMAIL="activityreport@amcdv.org",
        TIME_ZONE=os.environ.get("TIME_ZONE", "America/New_York"),  # for times shown to people
        SESSION_COOKIE_SAMESITE="Lax",
        # Set HTTPS_ONLY=yes on the real server.
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY", "").lower() == "yes",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=200_000,
        WTF_CSRF_TIME_LIMIT=None,  # leaders can take a long time to write a report
    )
    app.config.update(test_settings or {})

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Set SECRET_KEY in the .env file.")

    with open(HERE / "options.toml", "rb") as file:
        app.config["OPTIONS"] = tomllib.load(file)
    if any("[" in str(value) for value in app.config["OPTIONS"].values()):
        app.logger.warning("options.toml still has placeholder choices. Replace them before real use.")

    CSRFProtect(app)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db.init()
        seed_first_admin(app)

    app.register_blueprint(auth.pages)
    app.register_blueprint(report.pages)
    app.register_blueprint(admin.pages)

    @app.context_processor
    def shared_values():
        return {"options": app.config["OPTIONS"], "roster_email": app.config["ROSTER_EMAIL"]}

    @app.template_filter("local_time")
    def local_time(stamp):
        """Show a stored UTC time as local time, for example 12/21/2026 8:30 PM."""
        if not stamp:
            return "—"
        moment = datetime.fromisoformat(stamp).astimezone(ZoneInfo(app.config["TIME_ZONE"]))
        return f"{moment:%m/%d/%Y} {moment.hour % 12 or 12}:{moment:%M %p}"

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

    @app.cli.command("backup")
    def backup_command():
        """Copy the database into the backups folder."""
        folder = HERE / "backups"
        folder.mkdir(exist_ok=True)
        destination = folder / f"reports-{datetime.now():%Y-%m-%d-%H%M%S}.db"
        db.backup(destination)
        print(f"Saved {destination}")

    return app
