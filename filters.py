"""Search and filters for the list of submitted reports. These are plain functions, so they are easy to test.

The answers come from the web address, for example /reports/?q=ridge&year=2026. An empty answer means no filter.
"""

import fields

NAMES = ("q", "year", "committee", "region", "canceled", "waiver")

WAIVERS = ("Sent", "Not sent", "No waiver")

SEARCHED = ("title", "activity_id", "leader_name", "co_leaders", "participant_names", "region_other", "report")


def read(args):
    """Return only the filters that have an answer."""
    found = {name: " ".join(args.get(name, "").split()) for name in NAMES}
    return {name: value for name, value in found.items() if value}


def year_of(report):
    when = fields.parse_date(report["data"].get("start_date", ""))
    return str(when.year) if when else ""


def waiver_status(counts):
    if not counts:
        return "No waiver"
    return "Not sent" if counts["unsent"] else "Sent"


def apply(reports, waiver_counts, active):
    """Return the reports that match all filters. Each word of the search must be in the report, in any order."""
    words = active.get("q", "").casefold().split()

    def matches(report):
        data = report["data"]
        values = {
            "year": year_of(report),
            "committee": data.get("committee"),
            "region": data.get("region"),
            "canceled": data.get("canceled"),
            "waiver": waiver_status(waiver_counts.get(report["id"])),
        }
        if any(active[name] != value for name, value in values.items() if name in active):
            return False
        if not words:
            return True
        text = "\n".join([report["record_id"], *(data.get(name) or "" for name in SEARCHED)]).casefold()
        return all(word in text for word in words)

    return [report for report in reports if matches(report)]


def choices(reports):
    """Return the choices for each list. They come from the reports, so old committees and regions are there too."""
    def used(name):
        return sorted({report["data"].get(name) for report in reports} - {None, ""}, key=str.casefold)

    return {
        "year": sorted({year_of(report) for report in reports} - {""}, reverse=True),
        "committee": used("committee"),
        "region": used("region"),
        "canceled": ["No", "Yes"],
        "waiver": WAIVERS,
    }
