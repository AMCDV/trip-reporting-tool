"""Sign in, sign out, and the rules about who may open which page.

The session cookie holds the id of the account and a mark of its password.
On every request the app loads the account again and compares the mark. A disabled
account loses access at once. A new password signs out all other browsers.
"""

import hashlib
import time
from datetime import date

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

import db

pages = Blueprint("auth", __name__)

# After too many wrong passwords for one email address, the app blocks that address for some minutes.
MAX_FAILURES = 10
WINDOW_SECONDS = 600
_failures = {}  # email in lower case -> times of the failed tries (kept in memory only)

# The app checks this when the email is unknown. Then an unknown email takes as long as a wrong password.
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


# ---- Password links ----
# An admin sends a link. The person opens it and chooses a password.

LINK_DAYS = 7
PASSWORD_LABELS = {"new_password": "New password", "new_password_again": "New password again"}


def _link_signer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="choose-password")


def _password_mark(user):
    """Return a mark that changes when the password changes. Then old links and old sessions stop working."""
    return hashlib.sha256(user["password_hash"].encode()).hexdigest()


def make_password_link(user):
    token = _link_signer().dumps([user["id"], _password_mark(user)])
    scheme = "https" if current_app.config["SESSION_COOKIE_SECURE"] else None
    return url_for("auth.choose_password", token=token, _external=True, _scheme=scheme)


def _user_from_link(token):
    """Return the account for a link. Return None if the link is wrong, used, or too old."""
    try:
        user_id, mark = _link_signer().loads(token, max_age=LINK_DAYS * 24 * 60 * 60)
    except BadSignature:  # an expired link also raises this
        return None
    user = db.get_user(user_id)
    return user if user and user["active"] and mark == _password_mark(user) else None


def disable_inactive_accounts():
    """Do this on the first request of each day, if DISABLE_INACTIVE_DAYS is set. The app has no timer."""
    days, today = current_app.config["DISABLE_INACTIVE_DAYS"], date.today()
    if days and current_app.extensions.get("inactive_checked") != today:
        db.disable_inactive(days)
        current_app.extensions["inactive_checked"] = today


def load_user():
    """Put the signed-in account in g.user before each request (see app.py). It is None if nobody is signed in."""
    g.user = None
    if request.endpoint == "static":
        return
    disable_inactive_accounts()
    user_id = session.get("user_id")
    if user_id is not None:
        user = db.get_user(user_id)
        if user and user["active"] and session.get("password_mark") == _password_mark(user):
            g.user = user
            db.record_visit(user)
        else:
            session.clear()


def require_user():
    """Use as a before_request function. Send people who are not signed in to the sign-in page."""
    if g.user is None:
        return redirect(url_for("auth.sign_in"))
    return None


# The roles, from the least access to the most.
ROLES = {"leader": "Leader", "coordinator": "Data Coordinator", "admin": "Admin"}


def is_coordinator(user):
    """Return True for people who may see and edit all reports. Admins may do everything that coordinators do."""
    return user["role"] in ("coordinator", "admin")


def require_coordinator():
    """Use as a before_request function. Only data coordinators and admins may continue."""
    response = require_user()
    if response:
        return response
    if not is_coordinator(g.user):
        abort(403)
    return None


def require_admin():
    """Use as a before_request function. Only admins may continue."""
    response = require_user()
    if response:
        return response
    if g.user["role"] != "admin":
        abort(403)
    return None


def start_session(user):
    """Sign this account in. Return the redirect to its first page."""
    clear_failures(user["email"])
    db.record_sign_in(user["id"])
    session.clear()  # start a new session for this sign-in
    session["user_id"] = user["id"]
    session["password_mark"] = _password_mark(user)
    session.permanent = True
    return redirect(url_for("admin.report_list" if is_coordinator(user) else "report.my_reports"))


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
                return start_session(user)
            if user and password_is_right:  # only the owner of the account sees this
                error = "Your account is disabled. Ask an admin to enable it."
            else:
                record_failure(email)
                error = "The email address or password is not correct. Try again."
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
                new_hash = db.replace_password(g.user, new)
                if new_hash is None:  # the password changed in another browser a moment ago
                    session.clear()
                    return redirect(url_for("auth.sign_in"))
                # Keep this browser signed in. The app signs out all other browsers.
                session["password_mark"] = _password_mark({"password_hash": new_hash})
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


@pages.route("/choose-password/<token>", methods=["GET", "POST"])
def choose_password(token):
    """Show the page that a password link opens. The person does not need to be signed in."""
    user = _user_from_link(token)
    errors = {}
    if user is None:
        page = render_template(
            "message.html", heading="This link does not work",
            text="The link was used, or it is too old. Ask an admin for a new link.",
        )
        response = make_response(page, 404)
    else:
        if request.method == "POST":
            new = request.form.get("new_password", "")
            try:
                if new != request.form.get("new_password_again", ""):
                    errors["new_password_again"] = "Enter the same password twice."
                elif new_hash := db.replace_password(user, new):
                    return start_session(user | {"password_hash": new_hash})
                else:  # another request used the link a moment ago
                    return redirect(url_for("auth.choose_password", token=token))
            except ValueError as problem:
                errors["new_password"] = str(problem)
        response = make_response(
            render_template("choose_password.html", user=user, errors=errors, labels=PASSWORD_LABELS)
        )
    # Keep the link out of caches and away from other sites.
    # Do not use "no-referrer". The CSRF check needs the referrer on HTTPS.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "same-origin"
    return response
