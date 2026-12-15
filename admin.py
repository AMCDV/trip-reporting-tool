"""The pages that staff use to read and export submitted reports."""

import csv
import hmac
import io

from flask import Blueprint, Response, abort, current_app, redirect, render_template, request, session, url_for

import db
import fields

pages = Blueprint("admin", __name__, url_prefix="/staff")


@pages.before_request
def require_password():
    if request.endpoint != "admin.sign_in" and not session.get("staff"):
        return redirect(url_for("admin.sign_in"))


@pages.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    error = None
    if request.method == "POST":
        typed = request.form.get("password", "")
        if hmac.compare_digest(typed.encode(), current_app.config["STAFF_PASSWORD"].encode()):
            session["staff"] = True
            return redirect(url_for("admin.report_list"))
        error = "That password is not correct. Try again."
    return render_template("sign_in.html", error=error, heading="Staff sign in", action="admin.sign_in",
                           field="password", label="Password")


@pages.route("/sign-out", methods=["POST"])
def sign_out():
    session.pop("staff", None)
    return redirect(url_for("admin.sign_in"))


@pages.route("/")
def report_list():
    return render_template("staff_list.html", reports=db.submitted_reports())


@pages.route("/report/<int:report_id>")
def one_report(report_id):
    report = db.get(report_id)
    if not report or report["status"] != "submitted":
        abort(404)
    return render_template("staff_report.html", report=report, data=report["data"],
                           names=list(report["data"]), labels=fields.LABELS)


def safe_cell(value):
    """Stop spreadsheet programs from running typed text as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@pages.route("/reports.csv")
def export_csv():
    names = [name for name, _, _ in fields.FIELDS]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Record ID", "Submitted (UTC)"] + [fields.LABELS[name] for name in names])
    for report in db.submitted_reports():
        answers = [safe_cell(report["data"].get(name, "")) for name in names]
        writer.writerow([report["record_id"], report["submitted_at"]] + answers)
    return Response(
        "\ufeff" + output.getvalue(),  # the first character helps Excel read accents
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=activity-reports.csv"},
    )
