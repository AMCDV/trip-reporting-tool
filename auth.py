"""Sign in, sign out, and the rules about who may open which page.

The session cookie holds only the id of the account. On every request the app
loads the account again, so a disabled account loses access at once.
"""

import time

from flask import Blueprint, abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db

pages = Blueprint("auth", __name__)

# Too many wrong passwords for one email address: block that address for a while.
MAX_FAILURES = 10
WINDOW_SECONDS = 600
_failures = {}  # email in lower case -> times of the failed tries (kept in memory only)

# Checked when the email is unknown. This makes an unknown email take as long as a wrong password.
_DUMMY_HASH = generate_password_hash("this-is-not-a-real-password")


def _recent_failures(email):
    cutoff = time.monotonic() - WINDOW_SECONDS
    recent = [moment for moment in _failures.get(email.lower(), []) if moment > cutoff]
    _failures[email.lower()] = recent
    return recent


def too_many_failures(email):
    return len(_recent_failures(email)) >= MAX_FAILURES


def record_failure(email):
    _recent_failures(email).append(time.monotonic())


def clear_failures(email):
    _failures.pop(email.lower(), None)


@pages.before_app_request
def load_user():
    """Put the signed-in account in g.user. It is None if nobody is signed in."""
    g.user = None
    if request.endpoint == "static":
        return
    user_id = session.get("user_id")
    if user_id is not None:
        user = db.get_user(user_id)
        if user and user["active"]:
            g.user = user
        else:
            session.clear()


def require_user():
    """Use as a before_request function. Send people who are not signed in to the sign-in page."""
    if g.user is None:
        return redirect(url_for("auth.sign_in"))
    return None


def require_admin():
    """Use as a before_request function. Only admins may continue."""
    response = require_user()
    if response:
        return response
    if g.user["role"] != "admin":
        abort(403)
    return None


@pages.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    error = None
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not email or not password:
            error = "Enter your email address and password."
        elif too_many_failures(email):
            error = "Too many wrong passwords. Wait 10 minutes. Then try again."
        else:
            user = db.get_user_by_email(email)
            password_is_right = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
            if user and user["active"] and password_is_right:
                clear_failures(email)
                session.clear()  # start a new session for this sign-in
                session["user_id"] = user["id"]
                session.permanent = True
                return redirect(url_for("admin.report_list" if user["role"] == "admin" else "report.my_reports"))
            record_failure(email)
            error = "The email address or password is not correct. Check them. Then try again."
    return render_template("sign_in.html", error=error, email=email)


@pages.route("/sign-out", methods=["POST"])
def sign_out():
    session.clear()
    return redirect(url_for("auth.sign_in"))


@pages.route("/account/password", methods=["GET", "POST"])
def change_password():
    if g.user is None:
        return redirect(url_for("auth.sign_in"))
    error = None
    done = False
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        again = request.form.get("new_password_again", "")
        if too_many_failures(g.user["email"]):
            error = "Too many wrong passwords. Wait 10 minutes. Then try again."
        elif not db.check_password(g.user, current):
            record_failure(g.user["email"])
            error = "The current password is not correct."
        elif new != again:
            error = "The new passwords do not match. Enter the same password twice."
        else:
            try:
                db.set_password(g.user["id"], new)
                done = True
            except ValueError as problem:
                error = str(problem)
    return render_template(
        "password.html",
        heading="Change your password",
        error=error,
        done=done,
        action=url_for("auth.change_password"),
    )
