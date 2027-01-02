"""The questions on the activity report, and the rules for each answer.

To add or change a question, start here. See "Add a question" in README.md.
Source for the rules: AMC-DV Activity Report Guide, rev 22 Feb 2026.
"""

import re
from datetime import datetime, timedelta
from functools import lru_cache

# (name, label, step). The order here is the order on the review page and in CSV files.
FIELDS = [
    ("email", "Email address", "leader"),
    ("title", "Activity title", "leader"),
    ("activity_id", "Activity ID", "leader"),
    ("start_date", "Activity start date", "leader"),
    ("end_date", "Activity end date", "leader"),
    ("leader_name", "Activity leader name", "leader"),
    ("co_leaders", "Co-leader names", "leader"),
    ("canceled", "Was this activity canceled?", "leader"),
    ("committee", "Sponsoring committee", "details"),
    ("duration_days", "Duration in days", "details"),
    ("participants", "Number of participants", "details"),
    ("participant_names", "Participant names", "details"),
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

LABELS = {name: label for name, label, _ in FIELDS} | {"participant_miles": "Participant miles"}

STANDARD_ONLY = {"pace", "terrain", "distance_type", "distance_choice"}
PADDLING_ONLY = {"paddling_class"}
PADDLING = "Paddling"

# The app calculates these answers. The form does not ask for them.
CALCULATED = {"duration_days"}

# A longer activity is probably a typing mistake in the year.
MAX_DAYS = 100

# Corrected miles for some participants: {name: miles as text}. This is not a question on the form.
MILES = "participant_miles"

# On standard reports the leader enters the miles ("Custom") or picks a guideline distance ("Fixed").
CUSTOM = "Custom"
FIXED = "Fixed"

MAX_SHORT_TEXT = 200
MAX_REPORT_TEXT = 20000


# The ID of an activity on activities.outdoors.org. It is the last part of the web address.
ACTIVITY_ID = re.compile(r"act-?([0-9]{8})", re.IGNORECASE)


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


def answered_fields(data):
    """Return the names of the questions in a saved report, in the order of FIELDS."""
    return [name for name, _, _ in FIELDS if name in data]


def split_names(text):
    """Turn the list of participants into names. A new line, a comma, or a semicolon starts a new name."""
    names = (" ".join(name.split()) for name in re.split(r"[\n,;]", text or ""))
    return [name for name in names if name]


def person_key(name):
    """Return the same value for each way to write one name. The order of the words and capitals do not matter."""
    return tuple(sorted(name.casefold().split()))


def corrected_miles(data):
    """Return {person_key: miles} for the participants with corrected miles."""
    return {person_key(name): float(miles) for name, miles in data.get(MILES, {}).items()}


def participants_with_miles(data):
    """Return a row for each participant: the name, the miles or None, and whether a person corrected the miles."""
    corrected, miles = corrected_miles(data), activity_miles(data)
    people = {person_key(name): name for name in split_names(data.get("participant_names"))}
    return [
        {"name": name, "miles": corrected.get(key, miles), "corrected": key in corrected}
        for key, name in people.items()
    ]


def finish(data):
    """Keep only the answers that apply, and the corrected miles of people who are still in the list."""
    final = {name: data[name] for name in relevant_fields(data) if name in data}
    people = set(map(person_key, split_names(final.get("participant_names"))))
    miles = {name: value for name, value in data.get(MILES, {}).items() if person_key(name) in people}
    return final | ({MILES: miles} if miles else {})


def check_edit(old, data, options):
    """Check an edited report. Old reports can break newer rules, so check only what the edit changed or added."""
    changed = {name for name in LABELS if data.get(name, "") != old.get(name, "")}
    needed = changed | (set(relevant_fields(data)) - set(relevant_fields(old)))
    if "start_date" in changed:
        needed.add("end_date")  # the end must not be before the new start
    if "participants" in changed and data.get("participant_names"):
        needed.add("participant_names")  # the number and the names must agree
    problems = validate("leader", data, options) | validate("details", data, options)
    return {name: message for name, message in problems.items() if name in needed}


def rename_in_report(data, old, new):
    """Correct one participant name in the answers of a report, and in the corrected miles."""
    if person_key(old) not in map(person_key, split_names(data.get("participant_names"))):
        return data
    miles = {}
    for name, value in data.get(MILES, {}).items():
        if person_key(name) != person_key(old):
            miles[name] = value
        elif person_key(new) == person_key(old) or person_key(new) not in corrected_miles(data):
            miles[new] = value
    return data | {"participant_names": rename_person(data["participant_names"], old, new), MILES: miles}


def rename_person(text, old, new):
    """Correct one name in a list of participants. If the corrected name is already in the list, keep only one."""
    names = split_names(text)
    if person_key(old) not in map(person_key, names):
        return text
    kept = []
    for name in names:
        if person_key(name) == person_key(old):
            name = new
        if person_key(name) != person_key(new) or person_key(new) not in map(person_key, kept):
            kept.append(name)
    return "\n".join(kept)


def activity_miles(data):
    """Return the miles that each participant gets, or None. A guideline distance has its miles in its text."""
    text = data.get("distance")
    if not text:
        found = re.search(r"([\d.]+) miles?$", data.get("distance_choice") or "", re.IGNORECASE)
        text = found[1] if found else None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def clean_activity_id(text):
    """Return the ID, such as act00021248, from an ID or a web address. Return other text with no change."""
    last_part = re.split(r"[?#]", text)[0].rstrip("/").split("/")[-1]
    found = ACTIVITY_ID.fullmatch(last_part)
    return f"act{found[1]}" if found else text


@lru_cache(maxsize=20_000)  # the list, statistics, and audit log read the same dates many times
def parse_date(text):
    """Turn MM/DD/YYYY into a date. Return None if the text is not a real date."""
    try:
        return datetime.strptime(text, "%m/%d/%Y").date()
    except ValueError:
        return None


def end_date(data):
    """Return the last day as MM/DD/YYYY, or "" for a one-day activity.

    Reports from before the end date question have only a duration, so their end date comes from that.
    """
    if "end_date" in data:
        return data["end_date"]
    start, days = parse_date(data.get("start_date") or ""), str(data.get("duration_days") or "")
    if not start or not _whole_number_at_least(days, 2):
        return ""
    try:
        return f"{start + timedelta(days=int(days) - 1):%m/%d/%Y}"
    except OverflowError:
        return ""


def with_dates(data):
    """Return the answers with the end date, and the duration that agrees with the two dates."""
    end = end_date(data)
    first = parse_date(data.get("start_date") or "")
    last = parse_date(end) if end else first
    known = first and last and first <= last
    return data | {"end_date": end, "duration_days": str((last - first).days + 1) if known else ""}


def for_display(data):
    """Return the answers of a saved report. An older report of more than one day also gets its end date."""
    return data | {"end_date": end_date(data)} if end_date(data) else data


def looks_like_email(text):
    """A simple check. It stops typing mistakes. It does not prove that the address exists."""
    return "@" in text and "." in text.split("@")[-1] and " " not in text

def _whole_number_at_least(text, minimum):
    return text.isascii() and text.isdigit() and len(text) <= 4 and int(text) >= minimum


def valid_miles(text, zero=False):
    """Return True for a number above 0 with at most one decimal place, such as 2.4. zero=True also accepts 0."""
    parts = text.split(".")
    if not (text.isascii() and len(parts) <= 2 and all(part.isdigit() for part in parts if part)):
        return False
    if len(parts) == 2 and len(parts[1]) > 1:
        return False
    try:
        return (0 < float(text) or (zero and float(text) == 0)) and float(text) < 10000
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
        need("activity_id", "Enter the activity ID.")
        if data.get("activity_id") and not ACTIVITY_ID.fullmatch(data["activity_id"]):
            errors["activity_id"] = "Enter an ID such as act00021248. You can also paste the web address of the activity."
        need("start_date", "Enter the start date.")
        if data.get("start_date") and not parse_date(data["start_date"]):
            errors["start_date"] = "Enter the date as MM/DD/YYYY."
        if data.get("end_date"):
            first, last = parse_date(data.get("start_date", "")), parse_date(data["end_date"])
            if not last:
                errors["end_date"] = "Enter the date as MM/DD/YYYY."
            elif first and last < first:
                errors["end_date"] = "Enter a date on or after the start date."
            elif first and (last - first).days >= MAX_DAYS:
                errors["end_date"] = f"The activity is longer than {MAX_DAYS} days. Check the year of each date."
        need("leader_name", "Enter the activity leader name.")
        if data.get("canceled") not in ("Yes", "No"):
            errors["canceled"] = "Select Yes or No."

    if step == "details" and data.get("canceled") != "Yes":
        need("committee", "Select the sponsoring committee.")
        must_be_listed("committee", options["committees"], "Select a committee from the list.")

        need("participants", "Enter the number of participants.")
        if data.get("participants") and not _whole_number_at_least(data["participants"], 2):
            errors["participants"] = "Enter a whole number, 2 or more."

        need("participant_names", "Enter the participant names.")
        names = split_names(data.get("participant_names"))
        one_word = [name for name in names if " " not in name]
        count = data.get("participants", "")
        if one_word:
            errors["participant_names"] = (
                f"Enter a first and last name for “{one_word[0][:50]}”. Do not use a comma inside a name."
            )
        elif _whole_number_at_least(count, 2) and len(names) > int(count):
            errors["participant_names"] = f"There are {len(names)} names and {count} participants. Correct the names or the number."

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

        need("distance_type", "Select how you want to enter the distance.")
        must_be_listed("distance_type", (CUSTOM, FIXED), "Select how you want to enter the distance.")
        need("distance", "Enter the distance in miles.")
        if "distance" in wanted and data.get("distance") and not valid_miles(data["distance"]):
            errors["distance"] = "Enter the miles with one decimal, such as 2.4."
        need("distance_choice", "Select a distance from the guidelines.")
        must_be_listed("distance_choice", options["distance_choices"], "Select a distance from the list.")

        need("report", "Write the activity report.")

    limit_for = {"report": MAX_REPORT_TEXT, "participant_names": MAX_REPORT_TEXT}
    for name in wanted:
        limit = limit_for.get(name, MAX_SHORT_TEXT)
        if len(data.get(name, "")) > limit:
            errors[name] = f"Use {limit} characters or fewer."

    return errors
