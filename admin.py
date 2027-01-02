"""The pages for data coordinators and admins.

Both roles read, edit, and export all reports, and see the statistics. Only admins manage accounts
and see the audit log.
"""

import csv
import difflib
import io
import secrets
import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

import audit
import auth
import db
import fields
import filters
import stats
from report import edit_answers

pages = Blueprint("admin", __name__)

# Data coordinators can open these pages. All other pages here are only for admins.
COORDINATOR_PAGES = {
    "admin.report_list", "admin.one_report", "admin.edit_report", "admin.edit_miles",
    "admin.correct_name", "admin.statistics", "admin.participants", "admin.export_csv",
}


@pages.before_request
def check_access():
    return auth.require_coordinator() if request.endpoint in COORDINATOR_PAGES else auth.require_admin()


@pages.after_request
def keep_email_addresses(response):
    """Tell Cloudflare not to change the pages that list email addresses.

    Cloudflare replaces each address with "[email protected]", and its script shows the address only when a page opens.
    A filter adds rows later (see static/app.js), so their addresses stayed hidden.
    """
    if request.endpoint in ("admin.users", "admin.audit_log"):
        response.cache_control.no_transform = True
    return response


USER_STATUS = {"active": "Active", "disabled": "Disabled"}
LAST_ACTIVE = {"recent": "In the last 30 days", "90": "More than 90 days ago", "365": "More than 1 year ago", "none": "No record"}
USER_LABELS = {"name": "Name", "email": "Email address", "role": "Role"}


def one_page(rows):
    """Return the rows of the page in the web address, and the values that the template needs for the other pages."""
    size = filters.read_size(request.args)
    count = size or filters.PAGE_SIZE
    last_page = max(1, -(-len(rows) // count))  # rounds up
    page = min(max(request.args.get("page", 1, type=int), 1), last_page)
    return rows[(page - 1) * count:page * count], {
        "found": len(rows), "page": page, "last_page": last_page,
        "size": size, "page_sizes": filters.PAGE_SIZES, "page_size": count,
    }


@pages.route("/reports/")
def report_list():
    reports, waiver_counts, active = db.submitted_reports(), db.waiver_counts(), filters.read(request.args)
    order = filters.read_sort(request.args)
    found = filters.sort(filters.apply(reports, waiver_counts, active), order)
    shown, paging = one_page(found)
    return render_template(
        "report_list.html", reports=shown, **paging,
        total=len(reports), waiver_counts=waiver_counts, active=active, order=order, choices=filters.choices(reports),
    )


@pages.route("/report/<int:report_id>")
def one_report(report_id):
    report = submitted_report(report_id)
    data = fields.for_display(report["data"])
    active = filters.read(request.args)  # the filters and page of the list that the user came from
    page = request.args.get("page", type=int)
    return render_template(
        "report.html", report=report, data=data, names=fields.answered_fields(data),
        labels=fields.LABELS,
        back_url=url_for("admin.report_list", sort=filters.read_sort(request.args), page=page,
                         size=filters.read_size(request.args), **active),
        back_text="Back to the filtered reports" if active else "Back to all reports",
        edit_url=url_for("admin.edit_report", report_id=report_id), last_edit=db.last_edit(report_id),
        people=fields.participants_with_miles(report["data"]),
        miles_url=url_for("admin.edit_miles", report_id=report_id),
        waivers=db.list_waivers(report_id), waiver_page="admin",
    )


def submitted_report(report_id):
    report = db.get(report_id)
    if not report or report["status"] != "submitted":
        abort(404)
    return report


@pages.route("/report/<int:report_id>/edit", methods=["GET", "POST"])
def edit_report(report_id):
    return edit_answers(submitted_report(report_id), url_for("admin.one_report", report_id=report_id))


@pages.route("/report/<int:report_id>/miles", methods=["GET", "POST"])
def edit_miles(report_id):
    """Correct the miles of some participants. The others get the miles of the activity."""
    report = submitted_report(report_id)
    people = fields.participants_with_miles(report["data"])
    if not people:
        abort(404)
    names = [person["name"] for person in people]
    data = {f"miles-{n}": f"{person['miles']:g}" for n, person in enumerate(people) if person["corrected"]}
    errors = {}
    back_url = url_for("admin.one_report", report_id=report_id, _anchor="sec-people")
    if request.method == "POST":
        data = {name: value.strip() for name, value in request.form.items() if name.startswith("miles-")}
        for name, value in data.items():
            if value and not fields.valid_miles(value, zero=True):
                errors[name] = "Enter the miles with one decimal, such as 2.4. Enter 0 for no miles."
        if not errors:
            miles = {request.form.get("name" + name[5:], ""): value for name, value in data.items() if value}
            saved = db.correct_reports(
                g.user["id"], lambda now: fields.finish(now | {fields.MILES: miles}), report_id
            )
            flash("Participant miles changed." if saved else "Nothing changed.", "report")
            return redirect(url_for("admin.one_report", report_id=report_id))
    return render_template("edit_miles.html", report=report, names=names, data=data, errors=errors,
                           labels={f"miles-{n}": name for n, name in enumerate(names)},
                           activity_miles=fields.activity_miles(report["data"]), back_url=back_url)


def pick_year(years):
    """Return the year in the web address. An unknown or missing year gives the newest year, or None if there is none."""
    requested = request.args.get("year", "")
    return int(requested) if requested.isdigit() and int(requested) in years else (years[0] if years else None)


@pages.route("/participants")
def participants():
    """Show the activities and miles of each person, for one year and for all years."""
    named = [report for report in db.submitted_reports() if report["data"].get("participant_names")
             and report["data"].get("canceled") != "Yes"]
    years = stats.years_with_reports(named)
    year = pick_year(years)
    q = " ".join(request.args.get("q", "").split())
    people = stats.participant_totals(named, year)
    found = [person for person in people if all(word in person["name"].casefold() for word in q.casefold().split())]
    shown, paging = one_page(found)
    return render_template("participants.html", years=years, year=year, q=q, people=shown, total=len(people), **paging)


@pages.route("/participants/correct", methods=["GET", "POST"])
def correct_name():
    """Correct the name of one participant in all reports that have it."""
    name = " ".join(request.values.get("name", "").split())
    # the app uses these to open the same list again
    year, q, page = request.values.get("year", ""), request.values.get("q", ""), request.values.get("page", type=int)
    size = filters.read_size(request.values)
    key = fields.person_key(name)
    submitted = db.submitted_reports()
    reports = [
        report for report in submitted
        if key in map(fields.person_key, fields.split_names(report["data"].get("participant_names")))
    ]
    if not reports:
        abort(404)
    data, errors = {"new_name": name}, {}
    if request.method == "POST":
        new = " ".join(request.form.get("new_name", "").split())
        data["new_name"] = new
        if " " not in new:
            errors["new_name"] = "Enter a first and last name."
        elif fields.split_names(new) != [new]:
            errors["new_name"] = "Enter one name. Do not use a comma or a semicolon."
        elif len(new) > fields.MAX_SHORT_TEXT:
            errors["new_name"] = f"Use {fields.MAX_SHORT_TEXT} characters or fewer."
        else:
            count = db.correct_reports(g.user["id"], lambda now: fields.rename_in_report(now, name, new))
            flash(f"{name} is now {new} in {count} {'report' if count == 1 else 'reports'}.", "participant")
            return redirect(url_for("admin.participants", year=year or None, q=q or None, page=page, size=size))
    people = {row["name"]: row for row in stats.participant_rows(submitted) if fields.person_key(row["name"]) != key}
    similar = [people[match] for match in difflib.get_close_matches(name, people, n=5, cutoff=0.75)]
    return render_template("correct_name.html", name=name, year=year, q=q, page=page, size=size, reports=reports, similar=similar,
                           data=data, errors=errors, labels={"new_name": "Correct name"})


@pages.route("/stats")
def statistics():
    reports = db.submitted_reports()
    years = stats.years_with_reports(reports)
    year = pick_year(years)
    summary = stats.summarize(reports, year) if year else None
    return render_template("stats.html", years=years, year=year, summary=summary)


def safe_cell(value):
    """Stop spreadsheet programs from running typed text as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def waiver_cells(count):
    if not count:
        return ["No", "", ""]
    return ["Yes", "No" if count["unsent"] else "Yes", count["sent_at"] or ""]


@pages.route("/reports.csv")
def export_csv():
    """Download all reports, or only those that match the filters in the web address. Use its sort order."""
    names = [name for name, _, _ in fields.FIELDS]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Record ID", "Submitted (UTC)", "Account email"] + [fields.LABELS[name] for name in names]
                    + ["Corrected participant miles", "Waiver uploaded", "All waiver files sent", "Waiver last sent (UTC)"])
    counts = db.waiver_counts()
    active = filters.read(request.args)
    reports = filters.apply(db.submitted_reports(), counts, active)
    for report in filters.sort(reports, filters.read_sort(request.args)):
        data = fields.for_display(report["data"])
        answers = [safe_cell(data.get(name, "")) for name in names]
        corrected = report["data"].get(fields.MILES, {})
        writer.writerow([report["record_id"], report["submitted_at"], safe_cell(report["account_email"])] + answers
                        + [safe_cell("; ".join(f"{name}: {miles}" for name, miles in corrected.items()))]
                        + waiver_cells(counts.get(report["id"])))
    if request.method == "GET":  # HEAD gets no file
        db.record_csv_download(g.user["id"], len(reports), active)  # if this fails, the person gets no file
    return Response(
        "\ufeff" + output.getvalue(),  # the first character helps Excel read accents
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=activity-reports.csv"},
    )


# ---- Accounts ----


def unknown_password():
    """Make a random password that nobody sees. It locks the account until the person chooses one."""
    return secrets.token_urlsafe(32)


def show_password_link(user_id, heading):
    """Show the link that lets this person choose a password."""
    user = db.get_user(user_id)
    page = render_template(
        "user_link.html", heading=heading, user=user, link=auth.make_password_link(user), days=auth.LINK_DAYS
    )
    response = make_response(page)
    response.headers["Cache-Control"] = "no-store"
    return response


def role_key(text):
    """Return the role for the text that people see, for example "coordinator" for "Data Coordinator"."""
    return next(key for key, name in auth.ROLES.items() if name == text)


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
    if data["role"] not in auth.ROLES.values():
        errors["role"] = "Select a role."
    return errors


def user_filters():
    """Return the search and filters in the web address. Ignore empty and unknown values."""
    q = " ".join(request.args.get("q", "").split())
    role, status, seen = (request.args.get(name) for name in ("role", "status", "seen"))
    chosen = {"q": q, "role": role if role in auth.ROLES else "", "status": status if status in USER_STATUS else "",
              "seen": seen if seen in LAST_ACTIVE else ""}
    return {name: value for name, value in chosen.items() if value}


def was_seen(user, choice):
    """Return True if the last visit of this user fits the choice. The choices are in LAST_ACTIVE."""
    if not user["last_seen_at"] or choice == "none":
        return choice == "none" and not user["last_seen_at"]
    days = (datetime.now(UTC) - datetime.fromisoformat(user["last_seen_at"])).days
    return days < 30 if choice == "recent" else days >= int(choice)


def matches_user(user, q="", role="", status="", seen=""):
    """Return True if the name or email address has every word of q, and the other filters fit."""
    text = f"{user['name']} {user['email']}".casefold()
    return (
        all(word in text for word in q.casefold().split())
        and role in ("", user["role"])
        and status in ("", "active" if user["active"] else "disabled")
        and (not seen or was_seen(user, seen))
    )


@pages.route("/users", methods=["GET", "POST"])
def users():
    data = {"role": "Leader"}
    errors = {}
    if request.method == "POST":
        data = {name: request.form.get(name, "").strip() for name in USER_LABELS}
        errors = check_new_user(data)
        if not errors:
            try:
                user_id = db.create_user(
                    data["email"], data["name"], unknown_password(), role=role_key(data["role"]), by=g.user["id"]
                )
            except sqlite3.IntegrityError:
                errors["email"] = "An account with this email address exists."
            else:
                return show_password_link(user_id, "Account saved")
    chosen, accounts = user_filters(), db.list_users()
    found = [user for user in accounts if matches_user(user, **chosen)]
    return render_template(
        "users.html", users=found, total=len(accounts), chosen=chosen, statuses=USER_STATUS, last_active=LAST_ACTIVE,
        inactive_days=current_app.config["DISABLE_INACTIVE_DAYS"], data=data, errors=errors, labels=USER_LABELS,
        roles=list(auth.ROLES.values()), changed=request.args.get("changed", type=int),
    )


@pages.route("/users/<int:user_id>/reset-password", methods=["POST"])
def reset_password(user_id):
    user = db.get_user(user_id) or abort(404)
    db.set_password(user["id"], unknown_password(), by=g.user["id"])
    return show_password_link(user["id"], "Password reset")


def back_to_user(user):
    """Go to the row of this user. The list is long, so the row also shows the message."""
    return redirect(url_for("admin.users", changed=user["id"], **user_filters(), _anchor=f"user-{user['id']}"))


@pages.route("/users/<int:user_id>/role", methods=["POST"])
def set_role(user_id):
    user = db.get_user(user_id) or abort(404)
    role = request.form.get("role")
    if role not in auth.ROLES:
        abort(400)
    if user["id"] == g.user["id"]:
        flash("You cannot change your own role. Ask another admin.", "error")
    else:
        db.set_role(user["id"], role, by=g.user["id"])
        flash(f"{user['name']} now has the role {auth.ROLES[role]}.", "success")
    return back_to_user(user)


@pages.route("/users/<int:user_id>/active", methods=["POST"])
def set_active(user_id):
    user = db.get_user(user_id) or abort(404)
    active = request.form.get("active") == "1"
    if not active and user["id"] == g.user["id"]:
        flash("You cannot disable your own account. Ask another admin.", "error")
    else:
        db.set_active(user["id"], active, by=g.user["id"])
        flash(f"Account for {user['name']} {'enabled' if active else 'disabled'}.", "success")
    return back_to_user(user)


# ---- Audit log ----


@pages.route("/audit-log")
def audit_log():
    """Show who changed what, newest first."""
    events, chosen = db.audit_events(), audit.read(request.args)
    errors = audit.check(chosen)
    usable = {name: value for name, value in chosen.items() if name not in errors}
    found = audit.apply(events, usable, ZoneInfo(current_app.config["TIME_ZONE"]))
    shown, paging = one_page(found)
    return render_template(
        "audit_log.html", events=shown, total=len(events), **paging,
        chosen=chosen, errors=errors, labels=audit.LABELS,
        people=audit.people(events), event_names=audit.EVENTS, filter_names=audit.FILTER_NAMES, answer_labels=fields.LABELS, answer_text=audit.answer_text,
    )
