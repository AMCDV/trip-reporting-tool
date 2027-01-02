"""The events of the audit log: their names, and the search and filters. These are plain functions, so they are easy to test.

db.audit_events() reads the events. The answers of the filters come from the web address.
"""

from datetime import datetime

import fields

EVENTS = {
    "report_edited": "Report edited",
    "waiver_deleted": "Waiver deleted",
    "csv_downloaded": "CSV downloaded",
    "user_added": "User added",
    "role_changed": "Role changed",
    "user_disabled": "Account disabled",
    "user_expired": "Inactive account disabled",
    "user_enabled": "Account enabled",
    "password_reset": "Password reset",
    "password_changed": "Password changed",
}

# The filters that a person can use for a CSV file. See filters.py.
FILTER_NAMES = {"q": "Search", "year": "Year", "committee": "Committee", "region": "Region", "canceled": "Canceled",
                "waiver": "Waiver"}

SERVER = "server"  # the filter for events with no account, such as "flask create-admin"
NAMES = ("q", "person", "event", "from", "to")
LABELS = {"from": "From date", "to": "To date"}


def read(args):
    """Return only the filters that have an answer."""
    found = {name: " ".join(args.get(name, "").split()) for name in NAMES}
    return {name: value for name, value in found.items() if value}


def check(chosen):
    """Check the dates. Return {filter name: error message}."""
    errors = {name: "Enter the date as MM/DD/YYYY." for name in ("from", "to")
              if name in chosen and not fields.parse_date(chosen[name])}
    first, last = (fields.parse_date(chosen.get(name, "")) for name in ("from", "to"))
    if first and last and last < first:
        errors["to"] = "Enter a date on or after the “From date”."
    return errors


def person_key(event):
    return str(event["user_id"] or SERVER)


def people(events):
    """Return {key: name} for each person who did something, in the order of the names."""
    found = {person_key(event): f"{event['user_name']} ({event['user_email']})" if event["user_id"] else "Server"
             for event in events}
    return dict(sorted(found.items(), key=lambda item: item[1].casefold()))


def answer_text(value):
    """Return one old or new answer as text. Corrected miles are {name: miles}."""
    if isinstance(value, dict):
        return "\n".join(f"{name}: {miles}" for name, miles in value.items())
    return str(value or "")


def _search_text(event):
    details = event["details"]
    changes = [text for pair in event["changes"].values() for text in map(answer_text, pair)]
    parts = [event["user_name"], event["user_email"], event["target_name"], event["target_email"], event["record_id"],
             event["title"], details.get("uploaded_by"), details.get("reason"), *details.get("file_names", []),
             *details.get("filters", {}).values(), *changes]
    return "\n".join(part for part in parts if part).casefold()


def apply(events, chosen, zone):
    """Return the events that match all filters. A day is a day in the time zone that people see."""
    words = chosen.get("q", "").casefold().split()
    first, last = (fields.parse_date(chosen.get(name, "")) for name in ("from", "to"))

    def matches(event):
        if chosen.get("person", person_key(event)) != person_key(event):
            return False
        if chosen.get("event", event["action"]) != event["action"]:
            return False
        if first or last:
            day = datetime.fromisoformat(event["at"]).astimezone(zone).date()
            if (first and day < first) or (last and day > last):
                return False
        if not words:
            return True
        text = _search_text(event)
        return all(word in text for word in words)

    return [event for event in events if matches(event)]
