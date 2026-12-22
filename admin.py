"""The pages that admins use: read and export reports, and manage accounts."""

import csv
import io
import secrets
import sqlite3

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

import auth
import db
import fields
import stats

pages = Blueprint("admin", __name__)
pages.before_request(auth.require_admin)  # every page here needs an admin account

ROLES = ["Leader", "Admin"]
USER_LABELS = {"name": "Name", "email": "Email address", "role": "Role"}
PASSWORD_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # no letters that look alike (l, 1, o, 0, i)


@pages.route("/reports/")
def report_list():
    return render_template("report_list.html", reports=db.submitted_reports())


@pages.route("/report/<int:report_id>")
def one_report(report_id):
    report = db.get(report_id)
    if not report or report["status"] != "submitted":
        abort(404)
    return render_template(
        "report.html", report=report, data=report["data"], names=list(report["data"]), labels=fields.LABELS,
        back_url=url_for("admin.report_list"), back_text="Back to all reports",
    )


@pages.route("/stats")
def statistics():
    reports = db.submitted_reports()
    years = stats.years_with_reports(reports)
    requested = request.args.get("year", "")
    # An unknown or missing year shows the newest year that has reports.
    year = int(requested) if requested.isdigit() and int(requested) in years else (years[0] if years else None)
    summary = stats.summarize(reports, year) if year else None
    return render_template("stats.html", years=years, year=year, summary=summary)


def safe_cell(value):
    """Stop spreadsheet programs from running typed text as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@pages.route("/reports.csv")
def export_csv():
    names = [name for name, _, _ in fields.FIELDS]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Record ID", "Submitted (UTC)", "Account email"] + [fields.LABELS[name] for name in names])
    for report in db.submitted_reports():
        answers = [safe_cell(report["data"].get(name, "")) for name in names]
        writer.writerow([report["record_id"], report["submitted_at"], safe_cell(report["account_email"])] + answers)
    return Response(
        "\ufeff" + output.getvalue(),  # the first character helps Excel read accents
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=activity-reports.csv"},
    )


# ---- Accounts ----


def make_password():
    """Make a random password such as k7m2-xq4p-9tnc-w3hd."""
    groups = ["".join(secrets.choice(PASSWORD_LETTERS) for _ in range(4)) for _ in range(4)]
    return "-".join(groups)


def show_password(user_name, user_email, password, heading):
    """Show a new password one time. The app does not keep the password itself, only a hash."""
    page = render_template(
        "user_secret.html", heading=heading, user_name=user_name, user_email=user_email, password=password
    )
    response = make_response(page)
    response.headers["Cache-Control"] = "no-store"
    return response


def check_new_user(data):
    errors = {}
    if not data["name"]:
        errors["name"] = "Enter the name."
    elif len(data["name"]) > fields.MAX_SHORT_TEXT:
        errors["name"] = f"Use {fields.MAX_SHORT_TEXT} characters or fewer."
    if not data["email"]:
        errors["email"] = "Enter the email address."
    elif not fields.looks_like_email(data["email"]):
        errors["email"] = "Enter an email address such as name@example.org."
    if data["role"] not in ROLES:
        errors["role"] = "Select a role."
    return errors


@pages.route("/users", methods=["GET", "POST"])
def users():
    data = {"role": "Leader"}
    errors = {}
    if request.method == "POST":
        data = {name: request.form.get(name, "").strip() for name in USER_LABELS}
        errors = check_new_user(data)
        if not errors:
            password = make_password()
            try:
                db.create_user(data["email"], data["name"], password, role=data["role"].lower())
            except sqlite3.IntegrityError:
                errors["email"] = "An account with this email address exists."
            else:
                return show_password(data["name"], data["email"], password, "Account saved")
    return render_template(
        "users.html", users=db.list_users(), data=data, errors=errors, labels=USER_LABELS, roles=ROLES
    )


@pages.route("/users/<int:user_id>/reset-password", methods=["POST"])
def reset_password(user_id):
    user = db.get_user(user_id) or abort(404)
    password = make_password()
    db.set_password(user["id"], password)
    return show_password(user["name"], user["email"], password, "Password reset")


@pages.route("/users/<int:user_id>/active", methods=["POST"])
def set_active(user_id):
    user = db.get_user(user_id) or abort(404)
    active = request.form.get("active") == "1"
    if not active and user["id"] == g.user["id"]:
        flash("You cannot disable your own account. Ask another admin.", "error")
    else:
        db.set_active(user["id"], active)
        flash(f"Account for {user['name']} {'enabled' if active else 'disabled'}.", "success")
    return redirect(url_for("admin.users"))
