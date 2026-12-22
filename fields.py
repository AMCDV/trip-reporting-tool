"""The questions on the activity report, and the rules for each answer.

To add or change a question, start here. See "Add a question" in README.md.
Source for the rules: AMC-DV Activity Report Guide, rev 22 Feb 2026.
"""

from datetime import datetime

# (name, label, step). The order here is the order on the review page and in CSV files.
FIELDS = [
    ("email", "Email address", "leader"),
    ("title", "Activity title", "leader"),
    ("start_date", "Activity start date", "leader"),
    ("leader_name", "Activity leader name", "leader"),
    ("co_leaders", "Co-leader names", "leader"),
    ("canceled", "Was this activity canceled?", "leader"),
    ("committee", "Sponsoring committee", "details"),
    ("duration_days", "Duration in days", "details"),
    ("participants", "Number of participants", "details"),
    ("region", "Location region", "details"),
    ("region_other", "Other region", "details"),
    ("pace", "Pace", "details"),
    ("terrain", "Terrain", "details"),
    ("paddling_class", "Class", "details"),
    ("distance_type", "Distance type", "details"),
    ("distance", "Distance in miles", "details"),
    ("distance_choice", "Distance from recognition guidelines", "details"),
    ("report", "Activity report", "details"),
]

LABELS = {name: label for name, label, _ in FIELDS}

STANDARD_ONLY = {"pace", "terrain", "distance_type", "distance_choice"}
PADDLING_ONLY = {"paddling_class"}
PADDLING = "Paddling"

# On standard reports the leader enters the miles ("Custom") or picks a guideline distance ("Fixed").
CUSTOM = "Custom"
FIXED = "Fixed"

MAX_SHORT_TEXT = 200
MAX_REPORT_TEXT = 20000


def step_fields(step):
    return [name for name, _, field_step in FIELDS if field_step == step]


def relevant_fields(data):
    """Return the names of the questions that apply to this report."""
    names = step_fields("leader")
    if data.get("canceled") == "Yes":
        return names  # A canceled activity gets no full report.
    if data.get("committee") == PADDLING:
        unused = STANDARD_ONLY
    else:
        unused = PADDLING_ONLY | {
            CUSTOM: {"distance_choice"},
            FIXED: {"distance"},
        }.get(data.get("distance_type"), {"distance", "distance_choice"})
    return names + [name for name in step_fields("details") if name not in unused]


def parse_date(text):
    """Turn MM/DD/YYYY into a date. Return None if the text is not a real date."""
    try:
        return datetime.strptime(text, "%m/%d/%Y").date()
    except ValueError:
        return None

def looks_like_email(text):
    """A simple check. It stops typing mistakes. It does not prove that the address exists."""
    return "@" in text and "." in text.split("@")[-1] and " " not in text

def _whole_number_at_least(text, minimum):
    return text.isascii() and text.isdigit() and len(text) <= 4 and int(text) >= minimum


def _miles(text):
    """True for a number above 0 with at most one decimal place, such as 2.4."""
    parts = text.split(".")
    if not (text.isascii() and len(parts) <= 2 and all(part.isdigit() for part in parts if part)):
        return False
    if len(parts) == 2 and len(parts[1]) > 1:
        return False
    try:
        return 0 < float(text) < 10000
    except ValueError:
        return False


def validate(step, data, options):
    """Check one step. Return {field name: error message}. Empty means no errors."""
    errors = {}
    wanted = [name for name in relevant_fields(data) if name in step_fields(step)]

    def need(name, message):
        if name in wanted and not data.get(name):
            errors[name] = message

    def must_be_listed(name, choices, message):
        if name in wanted and data.get(name) and data[name] not in choices:
            errors[name] = message

    if step == "leader":
        need("email", "Enter your email address.")
        email = data.get("email", "")
        if email and not looks_like_email(email):
            errors["email"] = "Enter an email address such as name@example.org."
        need("title", "Enter the activity title.")
        need("start_date", "Enter the start date.")
        if data.get("start_date") and not parse_date(data["start_date"]):
            errors["start_date"] = "Enter the date as MM/DD/YYYY."
        need("leader_name", "Enter the activity leader name.")
        if data.get("canceled") not in ("Yes", "No"):
            errors["canceled"] = "Select Yes or No."

    if step == "details" and data.get("canceled") != "Yes":
        need("committee", "Select the sponsoring committee.")
        must_be_listed("committee", options["committees"], "Select a committee from the list.")

        need("duration_days", "Enter the number of days.")
        if data.get("duration_days") and not _whole_number_at_least(data["duration_days"], 1):
            errors["duration_days"] = "Enter a whole number, 1 or more."
        need("participants", "Enter the number of participants.")
        if data.get("participants") and not _whole_number_at_least(data["participants"], 2):
            errors["participants"] = "Enter a whole number, 2 or more."

        need("region", "Select the location region.")
        must_be_listed("region", options["regions"], "Select a region from the list.")
        if data.get("region") == "Other":
            need("region_other", "Enter the correct region.")

        need("pace", "Select the pace.")
        must_be_listed("pace", options["paces"], "Select a pace from the list.")
        need("terrain", "Select the terrain.")
        must_be_listed("terrain", options["terrains"], "Select a terrain from the list.")
        need("paddling_class", "Select the class.")
        must_be_listed("paddling_class", options["paddling_classes"], "Select a class from the list.")

        need("distance_type", "Select how you want to give the distance.")
        must_be_listed("distance_type", (CUSTOM, FIXED), "Select how you want to give the distance.")
        need("distance", "Enter the distance in miles.")
        if "distance" in wanted and data.get("distance") and not _miles(data["distance"]):
            errors["distance"] = "Enter the miles with one decimal, such as 2.4."
        need("distance_choice", "Select a distance from the guidelines.")
        must_be_listed("distance_choice", options["distance_choices"], "Select a distance from the list.")

        need("report", "Write the activity report.")

    limit_for = {"report": MAX_REPORT_TEXT}
    for name in wanted:
        limit = limit_for.get(name, MAX_SHORT_TEXT)
        if len(data.get(name, "")) > limit:
            errors[name] = f"Use {limit} characters or fewer."

    return errors
