"""The pages that activity leaders use.

Flow: sign in (auth.py) -> leader -> details -> review -> done.
A canceled activity goes from leader to review.
"""

from flask import Blueprint, abort, current_app, g, redirect, render_template, request, session, url_for

import auth
import db
import fields

pages = Blueprint("report", __name__)
pages.before_request(auth.require_user)  # every page here needs a signed-in account


def own(report):
    """Return the report only if the signed-in account made it."""
    return report if report and report["user_id"] == g.user["id"] else None


def current_draft():
    """Return the draft that this browser is working on, or None."""
    report = own(db.get(session["draft_id"])) if "draft_id" in session else None
    return report if report and report["status"] == "draft" else None


def read_form(step, data):
    """Copy the posted answers for one step into data."""
    for name in fields.step_fields(step):
        if name in request.form:
            data[name] = request.form[name].replace("\r\n", "\n").strip()
    return data


def save(data):
    draft = current_draft()
    if draft:
        db.save_draft(draft["id"], data)
    else:
        session["draft_id"] = db.create_draft(g.user["id"], data)


def first_step_with_errors(data):
    for step in ("leader", "details"):
        if fields.validate(step, data, current_app.config["OPTIONS"]):
            return step
    return None


def show_step(step, data, errors):
    return render_template(f"{step}.html", step=step, data=data, errors=errors, labels=fields.LABELS)


def handle_step(step, next_page):
    draft = current_draft()
    if draft:
        data = draft["data"]
    elif step == "leader":
        data = {"email": g.user["email"], "leader_name": g.user["name"]}  # the leader can change them
    else:
        data = {}
    options = current_app.config["OPTIONS"]

    if request.method == "POST":
        data = read_form(step, data)
        save(data)
        if request.form.get("action") == "back":
            return redirect(url_for("report.leader"))
        errors = fields.validate(step, data, options)
        if errors:
            return show_step(step, data, errors)
        if step == "leader" and data["canceled"] == "Yes":
            return redirect(url_for("report.review"))
        return redirect(url_for(next_page))

    # "?check=1" shows errors when the review page sends the user back.
    errors = fields.validate(step, data, options) if request.args.get("check") else {}
    return show_step(step, data, errors)


@pages.route("/", methods=["GET", "POST"])
def leader():
    return handle_step("leader", "report.details")


@pages.route("/details", methods=["GET", "POST"])
def details():
    if not current_draft():
        return redirect(url_for("report.leader"))
    return handle_step("details", "report.review")


@pages.route("/review", methods=["GET", "POST"])
def review():
    draft = current_draft()
    if not draft:
        # A second click on "Submit report" comes here. Show the finished report.
        return redirect(url_for("report.done" if "done_id" in session else "report.leader"))
    data = draft["data"]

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
                           names=fields.relevant_fields(data), labels=fields.LABELS)


@pages.route("/done")
def done():
    report = own(db.get(session["done_id"])) if "done_id" in session else None
    if not report:
        return redirect(url_for("report.leader"))
    return render_template("done.html", step="done", report=report, data=report["data"], errors={})


@pages.route("/new", methods=["POST"])
def new():
    session.pop("draft_id", None)
    session.pop("done_id", None)
    return redirect(url_for("report.leader"))


@pages.route("/autosave", methods=["POST"])
def autosave():
    step = request.form.get("step")
    draft = current_draft()
    if step not in ("leader", "details"):
        abort(400)
    save(read_form(step, draft["data"] if draft else {}))
    return "", 204


@pages.route("/check", methods=["POST"])
def check():
    """Check fields while the user works. Uses the same rules as the Next button."""
    step = request.form.get("step")
    if step not in ("leader", "details"):
        abort(400)
    draft = current_draft()
    data = read_form(step, dict(draft["data"]) if draft else {})
    return fields.validate(step, data, current_app.config["OPTIONS"])
