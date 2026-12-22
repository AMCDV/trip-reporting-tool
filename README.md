# AMC-DV activity report

A small web app that saves activity reports. It replaces the Google Form.
Leaders sign in and fill in the report. Admins read the reports, download them as a CSV file, and manage accounts.

**Status: draft. Read "Before real use" first.**

## Run it on your computer

You need Python 3.11 or newer and `make`.

1. Copy `.env.example` to `.env`. Open it. Fill in `SECRET_KEY` and the `ADMIN_*` values (see "Accounts").
2. Start the app: `make run`
3. Open `http://127.0.0.1:5000`. Sign in with the admin email and password from `.env`.

`make help` shows all commands. The first `make` command makes the virtual environment and installs the packages.

| Command | What it does |
|---|---|
| `make run` | Starts the app on your computer (debug mode) |
| `make test` | Runs the automatic tests |
| `make lint` | Checks the Python files and the HTML templates |
| `make admin` | Adds an admin account |
| `make shell` | Opens a shell with the virtual environment on |

## Accounts

Every person has an account with an email address and a password. There are two roles:

- **Leader:** fills in reports.
- **Admin:** does the same, and also reads all reports, downloads the CSV file, and manages accounts.

### Make the first admin

Use one of these ways:

- **From `.env`:** Fill in `ADMIN_EMAIL`, `ADMIN_NAME`, and `ADMIN_PASSWORD`. Start the app. The app makes the admin only if the database has no accounts. Then delete `ADMIN_PASSWORD` from `.env`.
- **With a command:** Run `make admin`. It asks for the email, name, and password.

### Add leaders

1. Sign in as an admin. Select "Users".
2. Fill in "Add a user". Select "Add user".
3. The page shows a password one time. Give it to the leader. The app does not keep it.
4. Ask the leader to select "Change password" after the first sign-in.

The "Users" page can also reset a password and disable or enable an account. A disabled account cannot sign in. It loses access at once, and its reports stay.

### If an admin forgets the password

Another admin can reset it on the "Users" page. If no other admin exists, run this on the server:

    flask --app app set-password

## Statistics

Admins select "Statistics" in the header. Select a year. The page shows activities, participants, and miles
for that year, in total and by committee, region, and month. It also shows the number of canceled activities.

- A report belongs to the year of its activity start date.
- Activities do not include canceled activities.
- Miles add only the miles that leaders typed. Some activities use a recognition distance and have no miles.
  The page shows how many activities have miles, and a dash where a row has none.
- Region "Other" is one row. The text that leaders typed for it is in the CSV file.
- The counting is in `stats.py`. To add a table, add a key to `groups` in `summarize` and a line to `tables` in `templates/stats.html`.

## Change the drop-down lists

1. Open `options.toml`.
2. Edit the words between the quotation marks.
3. Save the file.
4. Restart the app.

## Back up the reports

All data is in one file: `data/reports.db`.

1. Run: `flask --app app backup`
2. Copy the new file in `backups/` to a different computer or drive.

Do this each week, and before each update. The file contains names, email addresses, and password hashes. Keep it private.

To restore a backup:

1. Stop the app.
2. Copy the backup file to `data/reports.db`.
3. Start the app.

## Put it on a server

The server must have:

- Python 3.11 or newer
- HTTPS
- A disk that keeps files after a restart. Some free hosts erase files. Do not use them.

Install the packages with `pip install -r requirements.txt`. Make the `.env` file. Set `HTTPS_ONLY=yes`. Then start the app with:

    waitress-serve --port=8080 --call app:create_app

Do not use `make run` or `flask run` on a real server.

The app shows times, such as "Last saved" on the My reports page, in US Eastern time. To use a different time zone, set `TIME_ZONE` in `.env`, for example `TIME_ZONE=America/Chicago`.

## Change the database

The table layout is in the numbered files in `migrations/`. The app runs each new file at startup.

1. Add a file with the next number, for example `migrations/002_name.sql`.
2. Write the SQL change in it.
3. Restart the app.

Never edit a file that has run on a real database. Back up first.

## What each file does

| File | Purpose |
|---|---|
| `app.py` | Starts the app, reads the settings, and has the command-line commands |
| `auth.py` | Sign in, sign out, change password, and who may open which page |
| `report.py` | Pages for leaders |
| `admin.py` | Pages for admins: reports, CSV file, accounts |
| `stats.py` | The counting for the statistics page |
| `fields.py` | The questions and the rules for each answer |
| `db.py` | All database code |
| `migrations/` | The database layout, as numbered SQL files |
| `options.toml` | Drop-down lists |
| `templates/` | Page HTML |
| `static/` | Colors (`tokens.css`), layout (`app.css`), script (`app.js`) |
| `tests/` | Automatic checks |
| `Makefile` | Short commands |

## Add a question

Example: add "Weather" to the details step.

1. In `fields.py`, add `("weather", "Weather", "details"),` to `FIELDS`.
2. In `templates/details.html`, add `{{ f.text("weather", "Weather", data, errors) }}`.
3. If the answer is required, add `need("weather", "Enter the weather.")` in `validate`.
4. Run `make test`.

The database does not need a change.

## Before real use

- Replace the placeholder lists in `options.toml`. Set the paddling default distance.
- Confirm the fonts and support colors with AMC brand staff.
- Test with a keyboard, a screen reader, and a phone.
- Choose who owns the server, the admin accounts, and the backups.

## Known limits

- The app does not send a receipt email. It shows a record number.
- Leaders email the roster and waiver. The app does not accept files.
- Leaders cannot reset their own forgotten password. An admin must do it.
- After a password change, other browsers that are already signed in stay signed in. Disable the account to stop them.
- Too many wrong passwords (10 in 10 minutes) block that email address for a while. The count is in memory. It resets when the app restarts. Someone can also use this to block a real leader for a short time.
- An admin cannot disable their own account, and the app cannot change a role. To change a role, add a new account.
- A browser holds one unfinished report at a time. Do not use two tabs.
- Unfinished drafts stay in the database.
- Distance accepts one decimal only (style guide rule). A leader must round 2.25 to 2.3.
- The fonts load from Google Fonts. If they do not load, the browser uses its own fonts.

## Design rules

The rules are in `docs/design/STYLEGUIDE.md`.
