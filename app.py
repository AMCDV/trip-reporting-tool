"""AMC-DV activity report. This file starts the app. See README.md.

report.py   pages for activity leaders
admin.py    pages for staff
fields.py   the questions and their rules
db.py       the database
"""

import os
import sqlite3
import tomllib
from datetime import timedelta
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask, render_template
from flask_wtf.csrf import CSRFError, CSRFProtect

import admin
import db
import report

HERE = Path(__file__).parent


def seed_first_admin(app):
    """If the database has no users, make one admin from ADMIN_EMAIL and ADMIN_PASSWORD in .env."""
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if db.count_users() == 0 and email and password:
        db.create_user(email, os.environ.get("ADMIN_NAME", "Admin"), password, role="admin")
        app.logger.warning("First admin %s made. Delete ADMIN_PASSWORD from .env now.", email)


def create_app(test_settings=None):
    load_dotenv(HERE / ".env")
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        LEADER_ACCESS_CODE=os.environ.get("LEADER_ACCESS_CODE", ""),
        STAFF_PASSWORD=os.environ.get("STAFF_PASSWORD", ""),
        DATABASE=os.environ.get("DATABASE") or str(HERE / "data" / "reports.db"),
        ROSTER_EMAIL="activityreport@amcdv.org",
        SESSION_COOKIE_SAMESITE="Lax",
        # Set HTTPS_ONLY=yes on the real server.
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY", "").lower() == "yes",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=200_000,
        WTF_CSRF_TIME_LIMIT=None,  # leaders can take a long time to write a report
    )
    app.config.update(test_settings or {})

    missing = [name for name in ("SECRET_KEY", "LEADER_ACCESS_CODE", "STAFF_PASSWORD") if not app.config[name]]
    if missing:
        raise RuntimeError(f"Set these values in the .env file: {', '.join(missing)}")

    with open(HERE / "options.toml", "rb") as file:
        app.config["OPTIONS"] = tomllib.load(file)
    if any("[" in str(value) for value in app.config["OPTIONS"].values()):
        app.logger.warning("options.toml still has placeholder choices. Replace them before real use.")

    CSRFProtect(app)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db.init()
        seed_first_admin(app)

    app.register_blueprint(report.pages)
    app.register_blueprint(admin.pages)

    @app.context_processor
    def shared_values():
        return {"options": app.config["OPTIONS"], "roster_email": app.config["ROSTER_EMAIL"]}

    @app.errorhandler(CSRFError)
    def expired_page(error):
        return render_template(
            "message.html", heading="This page expired", text="Go back. Reload the page. Then try again."
        ), 400

    @app.errorhandler(404)
    def not_found(error):
        return render_template("message.html", heading="Page not found", text="Check the address. Then try again."), 404

    @app.cli.command("backup")
    def backup_command():
        """Copy the database into the backups folder."""
        from datetime import datetime

        folder = HERE / "backups"
        folder.mkdir(exist_ok=True)
        destination = folder / f"reports-{datetime.now():%Y-%m-%d-%H%M%S}.db"
        db.backup(destination)
        print(f"Saved {destination}")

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

    return app
