"""Check that the version is ready for release. Then write its text from CHANGELOG.md to a file.

Run with: python3 tools/release_notes.py notes.md
It prints the version. It stops with an error if the changelog is not ready. The workflow "Release" uses it.
"""

import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_version(app_text):
    """Find VERSION in the text of app.py. This does not import the app, so it needs no packages."""
    found = re.search(r'^VERSION = "(20\d\d\.(?:0[1-9]|1[0-2])\.[1-9]\d*)"$', app_text, re.MULTILINE)
    if not found:
        raise ValueError("VERSION in app.py is not correct. Use the year, month, and number, for example 2027.01.2.")
    return found[1]


def release_notes(version, changelog):
    """Return the changelog text of the version, without its heading. Raise ValueError if it is not ready."""
    sections = re.split(r"^## ", changelog, flags=re.MULTILINE)[1:]
    if not sections or sections[0].split(maxsplit=1)[0] != version:
        raise ValueError(f"The first version in CHANGELOG.md is not {version}.")
    heading, _, text = sections[0].partition("\n")
    date = heading.removeprefix(version).strip()
    try:
        datetime.strptime(date, "(%B %d, %Y)")
    except ValueError:
        raise ValueError(
            f"Version {version} has no release date in CHANGELOG.md. Write it as: ## {version} (January 20, 2027)"
        ) from None
    if not text.strip():
        raise ValueError(f"Version {version} has no text in CHANGELOG.md.")
    return text.strip() + "\n"


def main(output):
    try:
        version = read_version((ROOT / "app.py").read_text(encoding="utf-8"))
        notes = release_notes(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    except ValueError as error:
        sys.exit(f"Error: {error}")
    Path(output).write_text(notes, encoding="utf-8")
    print(version)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Error: Enter the name of the output file. Example: python3 tools/release_notes.py notes.md")
    main(sys.argv[1])
