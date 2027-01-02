"""Waiver files: upload, email, send again, and delete.

A person can upload several files at once. The app sends each upload as one email.

The app saves the files first. Then it tries to send the email. If the email fails, the files are safe
and a person can select "Resend". A person can also delete an upload. This does not change an email that was sent.
The leader who made the report and all admins can do this.
"""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

import auth
import db
import fields

pages = Blueprint("waiver", __name__)
pages.before_request(auth.require_user)  # every page here needs a signed-in account

MAX_UPLOAD_MB = 10  # all files of one upload together, because they go in one email
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 200_000  # the files and the other parts of the form
MAX_FILES = 10  # for one report
SMTP_TIMEOUT_SECONDS = 20

# The first bytes of a file show its real type. The name of a file can be wrong.
FILE_TYPES = [
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
]


class SendError(Exception):
    """The email was not sent. The text is safe to show to people."""


def allow_large_upload():
    """Use as a before_request function. Only the upload page accepts a large request, and only after sign-in."""
    if request.endpoint == "waiver.upload" and g.get("user"):
        request.max_content_length = MAX_REQUEST_BYTES


# ---- Email ----


def one_line(text):
    """Email headers must not have line breaks."""
    return " ".join(text.split())


def build_email(report, waiver):
    config, data = current_app.config, report["data"]
    message = EmailMessage()
    message["From"] = config["MAIL_FROM"]
    message["To"] = config["WAIVER_EMAIL"]
    reply_to = one_line(waiver["uploader_email"])
    if parseaddr(reply_to)[1] == reply_to:
        message["Reply-To"] = reply_to
    message["Subject"] = one_line(f"Waiver: {data.get('title', '')}")
    message.set_content(
        f"AMCDV Record ID: {report['record_id']}\n"
        f"Activity Name: {one_line(data.get('title', ''))}\n"
        f"Start date: {data.get('start_date', '')}\n"
        f"Leader: {one_line(data.get('leader_name', ''))}\n"
        f"Uploaded by: {one_line(waiver['uploader_name'])} ({reply_to})\n"
        f"Files attached: {len(waiver['files'])}\n"
    )
    for file in waiver["files"]:
        kind, subtype = file["media_type"].split("/")
        message.add_attachment(file["content"], maintype=kind, subtype=subtype, filename=file["file_name"])
    return message


def send_email(message):
    """Give one email to the email server. Raise SendError if the server does not accept it."""
    config = current_app.config
    if not (config["SMTP_HOST"] and config["MAIL_FROM"]):
        raise SendError("Email is not set up on the server. Tell an admin.")
    server = None
    try:
        where = {"host": config["SMTP_HOST"], "port": config["SMTP_PORT"], "timeout": SMTP_TIMEOUT_SECONDS}
        secure = ssl.create_default_context()
        if config["SMTP_SECURITY"] == "ssl":
            server = smtplib.SMTP_SSL(**where, context=secure)
        else:
            server = smtplib.SMTP(**where)
            if config["SMTP_SECURITY"] != "none":
                server.starttls(context=secure)
        if config["SMTP_USER"]:
            server.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
        server.send_message(message)
    except (OSError, ValueError) as error:  # smtplib errors are also OSError
        current_app.logger.error("Waiver email failed: %s: %s", type(error).__name__, error)
        if isinstance(error, smtplib.SMTPAuthenticationError):
            text = "The email server did not accept the app's password. Tell an admin."
        elif isinstance(error, smtplib.SMTPResponseException | smtplib.SMTPRecipientsRefused):
            text = "The email server did not accept the email."
        else:
            text = "The app could not connect to the email server."
        raise SendError(text) from error
    finally:
        if server:
            try:
                server.quit()
            except OSError:  # the email is already accepted or refused, so this does not matter
                pass


def send_and_record(report, waiver_id):
    """Try to send one upload. Save the result. Show a message on the next page."""
    waiver = db.get_waiver(waiver_id)
    recipient = current_app.config["WAIVER_EMAIL"]
    try:
        send_email(build_email(report, waiver))
    except SendError as error:
        db.record_waiver_failure(waiver_id, str(error))
        flash(f"The app saved the files but did not send the email. {error}", "error")
    else:
        db.record_waiver_sent(waiver_id, recipient)
        count = len(waiver["files"])
        flash(f"{count} {'file' if count == 1 else 'files'} sent to {recipient}.", "success")


# ---- Pages ----


def report_for_waiver(report_id):
    """Return a submitted report that this account may add a waiver to."""
    report = db.get(report_id)
    if not report or (report["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        abort(404)
    if report["status"] != "submitted" or report["data"].get("canceled") == "Yes":
        abort(404)
    return report


def report_url(report):
    """Return the address of the page that the person came from."""
    page = request.values.get("page")
    if page == "admin" and g.user["role"] == "admin":
        return url_for("admin.one_report", report_id=report["id"], _anchor="sec-waiver")
    if page == "done":
        return url_for("report.done", _anchor="sec-waiver")
    return url_for("report.my_report", report_id=report["id"], _anchor="sec-waiver")


def back_to_report(report):
    return redirect(report_url(report))


def safe_name(name, ending):
    """Keep only the last part of the name, with no control characters. The ending agrees with the real type."""
    name = one_line(name.replace("\\", "/").split("/")[-1])
    name = "".join(letter for letter in name if letter.isprintable())
    return (name.rsplit(".", 1)[0].strip(". ")[:100] or "waiver") + ending


def read_upload(report):
    """Check the uploaded files. Return a list of (name, type, content). Raise ValueError if there is a problem."""
    files = []
    for file in request.files.getlist("waiver"):
        if not file.filename:  # the browser sends one empty file if the person chose nothing
            continue
        content = file.read()
        for start, media_type, ending in FILE_TYPES:
            if content.startswith(start):
                files.append((safe_name(file.filename, ending), media_type, content))
                break
        else:
            raise ValueError(f"Select only PDF, JPG, or PNG files. “{one_line(file.filename)}” is not one of these.")
    if not files:
        raise ValueError("Select one or more files.")
    if sum(len(content) for _, _, content in files) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Select files with a total size of {MAX_UPLOAD_MB} MB or less.")
    saved = sum(len(waiver["file_names"]) for waiver in db.list_waivers(report["id"]))
    if saved + len(files) > MAX_FILES:
        raise ValueError(f"A record can have {MAX_FILES} files. This record has {saved}. Select fewer files.")
    return files


@pages.route("/waivers/report/<int:report_id>", methods=["POST"])
def upload(report_id):
    report = report_for_waiver(report_id)
    try:
        files = read_upload(report)
    except ValueError as problem:
        flash(str(problem), "waiver")
    else:
        send_and_record(report, db.add_waiver(report_id, g.user["id"], files))
    return back_to_report(report)


@pages.route("/waivers/<int:waiver_id>/send", methods=["POST"])
def send(waiver_id):
    waiver = db.get_waiver(waiver_id) or abort(404)
    report = report_for_waiver(waiver["report_id"])
    send_and_record(report, waiver_id)
    return back_to_report(report)


@pages.route("/waivers/<int:waiver_id>/delete", methods=["GET", "POST"])
def delete(waiver_id):
    """Ask for the reason, then delete the upload. The audit log keeps the reason."""
    waiver = db.get_waiver(waiver_id) or abort(404)
    report = report_for_waiver(waiver["report_id"])
    reason, errors = one_line(request.form.get("reason", "")), {}
    if request.method == "POST":
        if not reason:
            errors["reason"] = "Enter the reason."
        elif len(reason) > fields.MAX_SHORT_TEXT:
            errors["reason"] = f"Use {fields.MAX_SHORT_TEXT} characters or fewer."
    if request.method == "GET" or errors:
        return render_template("delete_waiver.html", waiver=waiver, report=report, data={"reason": reason}, errors=errors,
                               labels={"reason": "Reason for the deletion"}, back_url=report_url(report),
                               page=request.values.get("page", ""))
    db.delete_waiver(waiver_id, reason, by=g.user["id"])
    count = len(waiver["files"])
    flash(f"{count} {'file' if count == 1 else 'files'} deleted.", "success")
    return back_to_report(report)
