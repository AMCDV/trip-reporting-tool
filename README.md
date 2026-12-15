# AMC-DV activity report

A small web app that saves activity reports. It replaces the Google Form.
Leaders fill in the report. Staff read the reports and download them as a CSV file.

**Status: draft. Read "Before real use" first.**

## Run it on your computer

You need Python 3.11 or newer.

1. Open a terminal in this folder.
2. Make a private Python folder: `python -m venv .venv`
3. Turn it on. Mac or Linux: `source .venv/bin/activate`. Windows: `.venv\Scripts\activate`
4. Install the packages: `pip install -r requirements.txt`
5. Copy `.env.example` to `.env`.
6. Open `.env`. Fill in each value.
7. Start the app: `flask --app app run`
8. Open `http://127.0.0.1:5000` in a browser.

Leader link: `/sign-in?code=YOUR-CODE`. Staff pages: `/staff`.

## Change the drop-down lists

1. Open `options.toml`.
2. Edit the words between the quotation marks.
3. Save the file.
4. Restart the app.

## Back up the reports

All reports are in one file: `data/reports.db`.

1. Run: `flask --app app backup`
2. Copy the new file in `backups/` to a different computer or drive.

Do this each week. These files contain names and email addresses. Keep them private.

To restore a backup:

1. Stop the app.
2. Copy the backup file to `data/reports.db`.
3. Start the app.

## Put it on a server

The server must have:

- Python 3.11 or newer
- HTTPS
- A disk that keeps files after a restart. Some free hosts erase files. Do not use them.

Do the install steps above. Set `HTTPS_ONLY=yes` in `.env`. Then start the app with:

    waitress-serve --port=8080 --call app:create_app

Do not use `flask run` on a real server.

## What each file does

| File | Purpose |
|---|---|
| `app.py` | Starts the app and reads the settings |
| `report.py` | Pages for leaders |
| `admin.py` | Pages for staff and the CSV download |
| `fields.py` | The questions and the rules for each answer |
| `db.py` | All database code |
| `options.toml` | Drop-down lists |
| `templates/` | Page HTML |
| `static/` | Colors (`tokens.css`), layout (`app.css`), script (`app.js`) |
| `tests/` | Automatic checks |

## Add a question

Example: add "Weather" to the details step.

1. In `fields.py`, add `("weather", "Weather", "details"),` to `FIELDS`.
2. In `templates/details.html`, add `{{ f.text("weather", "Weather", data, errors) }}`.
3. If the answer is required, add `need("weather", "Enter the weather.")` in `validate`.
4. Run the tests.

The database does not need a change.

## Run the tests

    python -m unittest discover tests

Run them after each change. All tests must pass.

## Before real use

- Replace the placeholder lists in `options.toml`. Set the paddling default distance.
- Confirm the fonts and support colors with AMC brand staff.
- Test with a keyboard, a screen reader, and a phone.
- Choose who owns the server, the password, and the backups.

## Known limits

- The app does not send a receipt email. It shows a record number.
- Leaders email the roster and waiver. The app does not accept files.
- One shared code gives leader access. If many people learn it, change it.
- There is no limit on sign-in tries. Use long codes and passwords.
- Staff cannot edit or delete a report in the app.
- A browser holds one unfinished report at a time. Do not use two tabs.
- Unfinished drafts stay in the database.
- Distance accepts one decimal only (style guide rule). A leader must round 2.25 to 2.3.
- The fonts load from Google Fonts. If they do not load, the browser uses its own fonts.

## Design rules

The rules are in `STYLEGUIDE.md` in the claude.ai Project "AMC Trip Reporting Tool".
