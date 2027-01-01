"""Search, filters, and sort order for the list of submitted reports. These are plain functions, so they are easy to test.

The answers come from the web address, for example /reports/?q=ridge&year=2026. An empty answer means no filter.
"""

import fields

NAMES = ("q", "year", "committee", "region", "canceled", "waiver")

WAIVERS = ("Sent", "Not sent", "No waiver")

SORTS = ("latest", "earliest")  # by start date. With no sort, the last submitted report is first.

PAGE_SIZES = (25, 50, 100, 250)  # a page with all reports is slow to send and to show
PAGE_SIZE = 100

SEARCHED = ("title", "activity_id", "leader_name", "co_leaders", "participant_names", "region_other", "report")


def read(args):
    """Return only the filters that have an answer."""
    found = {name: " ".join(args.get(name, "").split()) for name in NAMES}
    return {name: value for name, value in found.items() if value}


def read_sort(args):
    """Return the sort order in the web address, or None."""
    return args.get("sort") if args.get("sort") in SORTS else None


def read_size(args):
    """Return the number of rows on each page from the web address, or None for the usual number."""
    size = args.get("size", type=int)
    return size if size in PAGE_SIZES and size != PAGE_SIZE else None


def sort(reports, order):
    """Sort by start date. Reports with the same date keep their order. Reports with no real date are last."""
    if not order:
        return reports
    dates = {report["id"]: fields.parse_date(report["data"].get("start_date") or "") for report in reports}
    dated = [report for report in reports if dates[report["id"]]]
    undated = [report for report in reports if not dates[report["id"]]]
    return sorted(dated, key=lambda report: dates[report["id"]], reverse=order == "latest") + undated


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
