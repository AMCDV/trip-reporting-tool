"""Tests for tools/release_notes.py. Run with: make test"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from release_notes import read_version, release_notes

CHANGELOG = """# Changelog

## 2027.02.1 (February 3, 2027)

- New page.

### Before you update

- Set `NEW_SETTING`.

## 2027.01.1 (January 20, 2027)

- First version.
"""


class ReleaseNotesTests(unittest.TestCase):
    def test_reads_the_version(self):
        self.assertEqual(read_version('import os\nVERSION = "2027.02.1"\n'), "2027.02.1")
        for wrong in ('VERSION = "2027.2.1"', 'VERSION = "2027.13.1"', 'VERSION = "2027.02.0"', ""):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "is not correct"):
                read_version(wrong)

    def test_returns_only_the_text_of_the_version(self):
        notes = release_notes("2027.02.1", CHANGELOG)
        self.assertTrue(notes.startswith("- New page."))
        self.assertIn("Before you update", notes)
        self.assertNotIn("First version", notes)

    def test_stops_if_the_changelog_is_not_ready(self):
        not_released = CHANGELOG.replace("(February 3, 2027)", "(not released)")
        no_date = CHANGELOG.replace(" (February 3, 2027)", "")
        for version, text, message in (
            ("2027.02.1", not_released, "no release date"),
            ("2027.02.1", no_date, "no release date"),
            ("2027.02.2", CHANGELOG, "is not 2027.02.2"),
            ("2027.01.1", CHANGELOG, "is not 2027.01.1"),  # an old version
            ("2027.02.1", "# Changelog\n", "is not 2027.02.1"),
            ("2027.02.1", "## 2027.02.1 (February 3, 2027)\n\n## 2027.01.1 (January 20, 2027)\n", "has no text"),
        ):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                release_notes(version, text)


if __name__ == "__main__":
    unittest.main()
