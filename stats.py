"""Counts for the statistics and participants pages. These are plain functions, so they are easy to test.

Rules:
- A report belongs to the year of its activity start date.
- "Activities" do not include canceled activities. Canceled activities have their own count.
- "Miles" add only the miles that leaders typed. Some activities have a recognition distance
  from a list and no miles. They count as activities but add no miles.
- Each participant gets the miles of the activity, or the corrected miles of that person. Here a recognition distance does count,
  because the guidelines give those miles to people.
- Two names are the same person if they have the same words. The order of the words and
  capital letters do not matter: "Rivera Pat" is "Pat Rivera". A different spelling is a different person.
"""

import calendar
from collections import Counter

import fields


def _empty_row(name):
    return {"name": name, "activities": 0, "participants": 0, "miles": 0.0, "with_miles": 0}


def _add(row, participants, miles):
    row["activities"] += 1
    row["participants"] += participants
    if miles is not None:
        row["miles"] += miles
        row["with_miles"] += 1


def _number(text, kind):
    """Read a number that a leader typed. Return None if it is empty or not a number."""
    try:
        return kind(text)
    except (TypeError, ValueError):
        return None


def person_key(name):
    """Return a value that is the same for one person. Return None for a name that nobody could read."""
    key = fields.person_key(name)
    return None if "illegible" in key else key


def participant_rows(reports):
    """Return the activities and miles of each person, most miles first. Remove canceled activities before you call this."""
    people = {}
    for report in reports:
        activity = fields.activity_miles(report["data"])
        corrected = fields.corrected_miles(report["data"])
        # A name that is in one report two times counts one time.
        names = {person_key(name): name for name in fields.split_names(report["data"].get("participant_names"))}
        for key, name in names.items():
            if key:
                miles = corrected.get(key, activity)
                person = people.setdefault(key, {"spellings": Counter(), "activities": 0, "miles": 0.0, "with_miles": 0})
                person["spellings"][name] += 1
                person["activities"] += 1
                if miles is not None:
                    person["miles"] += miles
                    person["with_miles"] += 1
    rows = [
        {
            "name": person["spellings"].most_common(1)[0][0],
            "activities": person["activities"],
            "miles": person["miles"],
            "with_miles": person["with_miles"],
        }
        for person in people.values()
    ]
    return sorted(rows, key=lambda row: (-round(row["miles"], 1), row["name"].casefold()))


def participant_totals(reports, year):
    """Return each person with the totals of one year and of all years, most miles in that year first.

    "year" is None for a person with no activity in that year. Canceled activities do not count.
    """
    held = [report for report in reports if report["data"].get("canceled") != "Yes"]
    in_year = [report for report in held if years_with_reports([report]) == [year]]
    of_year = {person_key(row["name"]): row for row in participant_rows(in_year)}
    people = [
        {"name": row["name"], "year": of_year.get(person_key(row["name"])), "lifetime": row}
        for row in participant_rows(held)
    ]
    # The rows are in the order of lifetime miles. This sort keeps that order for people with equal miles.
    return sorted(people, key=lambda person: -round(person["year"]["miles"], 1) if person["year"] else 1)


def years_with_reports(reports):
    """Return the years that have at least one report, newest first."""
    years = set()
    for report in reports:
        when = fields.parse_date(report["data"].get("start_date", ""))
        if when:
            years.add(when.year)
    return sorted(years, reverse=True)


def summarize(reports, year):
    """Count the reports for one year. Return a dictionary for the statistics page."""
    overall = _empty_row("Total")
    canceled = 0
    groups = {"committee": {}, "region": {}}
    months = [_empty_row(calendar.month_name[number]) for number in range(1, 13)]

    for report in reports:
        data = report["data"]
        when = fields.parse_date(data.get("start_date", ""))
        if not when or when.year != year:
            continue
        if data.get("canceled") == "Yes":
            canceled += 1
            continue

        participants = _number(data.get("participants"), int) or 0
        miles = _number(data.get("distance"), float)
        rows = [overall, months[when.month - 1]]
        for key, group in groups.items():
            name = data.get(key) or "Not given"
            rows.append(group.setdefault(name, _empty_row(name)))
        for row in rows:
            _add(row, participants, miles)

    def by_activities(rows):  # most activities first, then by name
        return sorted(rows.values(), key=lambda row: (-row["activities"], row["name"]))

    return {
        "year": year,
        "canceled": canceled,
        "overall": overall,
        "committee": by_activities(groups["committee"]),
        "region": by_activities(groups["region"]),
        "month": months,
    }
