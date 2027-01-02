"""The pages that activity leaders use.

Flow: sign in (auth.py) -> my reports -> leader -> details -> review -> done.
The report steps are under /trip-report. "/" goes to My reports.
A canceled activity goes from leader to review.
"Clear form" on the leader or details page goes to the clear page, which asks what to clear.
"My reports" lists the drafts and submitted reports of the account. A leader continues a draft from there,
or edits a submitted report.
"""

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for

import auth
import db
import fields

pages = Blueprint("report", __name__)
pages.before_request(auth.require_user)  # every page here needs a signed-in account

STEP_NAMES = {"leader": "Leader and activity", "details": "Activity details"}


def own(report):
    """Return the report only if the signed-in account made it."""
    return report if report and report["user_id"] == g.user["id"] else None


def current_draft():
    """Return the draft that this browser is working on, or None."""
    report = own(db.get(session["draft_id"])) if "draft_id" in session else None
    return report if report and report["status"] == "draft" else None


def read_form(step, data):
    """Return data with the posted answers for one step."""
    posted = {
        name: request.form[name].replace("\r\n", "\n").strip()
        for name in fields.step_fields(step) if name in request.form and name not in fields.CALCULATED
    }
    if "activity_id" in posted:  # a leader can paste the web address of the activity
        posted["activity_id"] = fields.clean_activity_id(posted["activity_id"])
    return fields.with_dates(data | posted)


def save(data):
    draft = current_draft()
    if draft:
        db.save_draft(draft["id"], data)
    else:
        session["draft_id"] = db.create_draft(g.user["id"], data)


def account_answers():
    """Return the first answers of a new report. The leader can change them."""
    return {"email": g.user["email"], "leader_name": g.user["name"]}


def first_step_with_errors(data):
    for step in ("leader", "details"):
        if fields.validate(step, data, current_app.config["OPTIONS"]):
            return step
    return None


def show_step(step, data, errors):
    # A leader who starts a new report can have other drafts. Tell them where to find those.
    other_drafts = not current_draft() and any(
        report["status"] == "draft" for report in db.reports_for_user(g.user["id"])
    )
    return render_template(f"{step}.html", step=step, data=data, errors=errors, labels=fields.LABELS,
                           other_drafts=other_drafts)


def handle_step(step, next_page):
    draft = current_draft()
    if draft:
        data = fields.with_dates(draft["data"])
    elif step == "leader":
        data = account_answers()
    else:
        data = {}
    options = current_app.config["OPTIONS"]

    if request.method == "POST":
        data = read_form(step, data)
        save(data)
        action = request.form.get("action")
        if action == "back":
            return redirect(url_for("report.leader"))
        if action == "save":
            return redirect(url_for(f"report.{step}", saved=1))
        if action == "clear":
            return redirect(url_for("report.clear", step=step))
        errors = fields.validate(step, data, options)
        if errors:
            return show_step(step, data, errors)
        if step == "leader" and data["canceled"] == "Yes":
            return redirect(url_for("report.review"))
        return redirect(url_for(next_page))

    # "?check=1" shows errors when the review page sends the user back.
    errors = fields.validate(step, data, options) if request.args.get("check") else {}
    return show_step(step, data, errors)


@pages.route("/")
def index():
    return redirect(url_for("report.my_reports"))


@pages.route("/trip-report", methods=["GET", "POST"])
def leader():
    return handle_step("leader", "report.details")


@pages.route("/trip-report/details", methods=["GET", "POST"])
def details():
    if not current_draft():
        return redirect(url_for("report.leader"))
    return handle_step("details", "report.review")


@pages.route("/trip-report/review", methods=["GET", "POST"])
def review():
    draft = current_draft()
    if not draft:
        # A second click on "Submit report" comes here. Show the finished report.
        return redirect(url_for("report.done" if "done_id" in session else "report.leader"))
    data = fields.with_dates(draft["data"])

    bad_step = first_step_with_errors(data)
    if bad_step:
        return redirect(url_for(f"report.{bad_step}", check=1))

    if request.method == "POST":
        # Keep only the answers that apply, then submit.
        final = {name: data.get(name, "") for name in fields.relevant_fields(data)}
        db.submit(draft["id"], final)
        session["done_id"] = session.pop("draft_id")
        return redirect(url_for("report.done"))

    return render_template("review.html", step="review", data=data, errors={},
                           names=fields.relevant_fields(data), leader_fields=fields.step_fields("leader"),
                           labels=fields.LABELS)


@pages.route("/trip-report/done")
def done():
    report = own(db.get(session["done_id"])) if "done_id" in session else None
    if not report:
        return redirect(url_for("report.leader"))
    return render_template("done.html", step="done", report=report, data=report["data"], errors={},
                           waivers=db.list_waivers(report["id"]))


@pages.route("/trip-report/new", methods=["POST"])
def new():
    session.pop("draft_id", None)
    session.pop("done_id", None)
    return redirect(url_for("report.leader"))


@pages.route("/trip-report/clear", methods=["GET", "POST"])
def clear():
    """Ask what to do: clear the answers on one page, or delete the draft."""
    draft = current_draft()
    step = request.values.get("step")
    if not draft or step not in STEP_NAMES:
        return redirect(url_for("report.leader"))

    if request.method == "POST":
        choice = request.form.get("choice")
        if choice == "page":
            data = {name: value for name, value in draft["data"].items() if name not in fields.step_fields(step)}
            if step == "leader":
                data |= account_answers()
            db.save_draft(draft["id"], data)
            return redirect(url_for(f"report.{step}"))
        if choice == "delete":
            db.delete_draft(draft["id"], g.user["id"])
            session.pop("draft_id")
            return redirect(url_for("report.my_reports", deleted=1))
        abort(400)

    return render_template("clear.html", step=step, step_name=STEP_NAMES[step], data=draft["data"], errors={})


@pages.route("/my-reports")
def my_reports():
    reports = db.reports_for_user(g.user["id"])
    return render_template(
        "my_reports.html",
        drafts=[report for report in reports if report["status"] == "draft"],
        submitted=[report for report in reports if report["status"] == "submitted"],
        current_id=session.get("draft_id"),
        waiver_counts=db.waiver_counts(),
    )


def own_report(report_id, status):
    report = own(db.get(report_id))
    if not report or report["status"] != status:
        abort(404)
    return report


@pages.route("/my-reports/<int:report_id>")
def my_report(report_id):
    report = own_report(report_id, "submitted")
    data = fields.for_display(report["data"])
    return render_template("report.html", report=report, data=data, names=fields.answered_fields(data),
                           labels=fields.LABELS, back_url=url_for("report.my_reports"), back_text="Back to my reports",
                           waivers=db.list_waivers(report_id), waiver_page="my",
                           last_edit=db.last_edit(report_id),
                           edit_url=url_for("report.edit_report", report_id=report_id),
                           people=fields.participants_with_miles(report["data"]))


def edit_answers(report, done_url):
    """Show and save the edit page of a submitted report. Check first that the account may edit the report."""
    old = data = fields.with_dates(report["data"])
    errors = {}
    if request.method == "POST":
        posted = read_form("details", read_form("leader", {}))
        changed = {name: value for name, value in posted.items() if value != old.get(name, "")}
        data = old | changed
        errors = fields.check_edit(old, data, current_app.config["OPTIONS"])
        if not errors:
            saved = db.correct_reports(g.user["id"], lambda now: fields.finish(now | changed), report["id"])
            flash("Report changed." if saved else "Nothing changed.", "report")
            return redirect(done_url)
    return render_template("edit_report.html", report=report, data=data, errors=errors, labels=fields.LABELS,
                           back_url=done_url)


@pages.route("/my-reports/<int:report_id>/edit", methods=["GET", "POST"])
def edit_report(report_id):
    return edit_answers(own_report(report_id, "submitted"), url_for("report.my_report", report_id=report_id))


@pages.route("/my-reports/<int:report_id>/continue", methods=["POST"])
def continue_draft(report_id):
    session["draft_id"] = own_report(report_id, "draft")["id"]
    session.pop("done_id", None)
    return redirect(url_for("report.leader"))


@pages.route("/my-reports/<int:report_id>/delete", methods=["POST"])
def delete_draft(report_id):
    own_report(report_id, "draft")
    db.delete_draft(report_id, g.user["id"])
    if session.get("draft_id") == report_id:
        session.pop("draft_id")
    return redirect(url_for("report.my_reports", deleted=1))


@pages.route("/trip-report/autosave", methods=["POST"])
def autosave():
    step = request.form.get("step")
    draft = current_draft()
    if step not in ("leader", "details"):
        abort(400)
    save(read_form(step, draft["data"] if draft else {}))
    return "", 204


@pages.route("/trip-report/check", methods=["POST"])
def check():
    """Check fields while the user works. This uses the same rules as the Next button."""
    step = request.form.get("step")
    if step not in ("leader", "details"):
        abort(400)
    draft = current_draft()
    data = read_form(step, dict(draft["data"]) if draft else {})
    return fields.validate(step, data, current_app.config["OPTIONS"])
