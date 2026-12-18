"""Counts for the statistics page. These are plain functions, so they are easy to test.

Rules:
- A report belongs to the year of its activity start date.
- "Activities" do not include canceled activities. Canceled activities have their own count.
- "Miles" add only the miles that leaders typed. Some activities have a recognition distance
  from a list and no miles. They count as activities but add no miles.
"""

import calendar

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
