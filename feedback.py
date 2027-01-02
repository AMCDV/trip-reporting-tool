"""Pages that tell people how to report a problem or request a feature by email.

The pages are open to everyone, because a person who cannot sign in must also be able to report it.
"""

from flask import Blueprint, render_template

pages = Blueprint("feedback", __name__)


@pages.route("/report-a-problem")
def problem():
    return render_template("report_problem.html")


@pages.route("/request-a-feature")
def feature():
    return render_template("request_feature.html")
