# AMC-DV activity report

A small web app that saves activity reports. It replaces the Google Form.
Leaders sign in and complete the report. Admins read the reports, download them as a CSV file, and manage accounts.

**Status: draft. Read "Before real use" first.**

## Run it on your computer

You need Python 3.11 or newer and `make`.

1. Copy `.env.example` to `.env`. Open it. Enter `SECRET_KEY` and the `ADMIN_*` values (see "Accounts").
2. Start the app: `make run`
3. Open `http://127.0.0.1:5000`. Sign in with the admin email and password from `.env`.

`make help` shows all commands. The first `make` command makes the virtual environment and installs the packages.

| Command | What it does |
|---|---|
| `make run` | Starts the app on your computer (debug mode) |
| `make test` | Runs the automatic tests |
| `make e2e-test` | Runs the end-to-end (E2E) tests in a real browser (Chromium). The first time, it downloads the browser |
| `make lint` | Checks the Python files and the HTML templates |
| `make admin` | Adds an admin account |
| `make shell` | Opens a shell with the virtual environment on |

## Accounts

Every person has an account with an email address and a password. There are three roles:

- **Leader:** submits reports, and edits their own reports.
- **Data Coordinator:** does the same, and also reads and edits all reports, corrects participant names and miles,
  sees the statistics, and downloads the CSV file.
- **Admin:** does the same, and also manages accounts and sends the waivers of all reports.

### Make the first admin

Use one of these ways:

- **From `.env`:** Enter `ADMIN_EMAIL`, `ADMIN_NAME`, and `ADMIN_PASSWORD`. Start the app. The app makes the admin only if the database has no accounts. Then delete `ADMIN_PASSWORD` from `.env`.
- **With a command:** Run `make admin`. It asks for the email, name, and password.

### Add leaders

1. Sign in as an admin. Select "Users".
2. Complete the "Add a user" form. Select "Add user".
3. The page shows a link. Send it to the leader. The app does not email this link.
4. The leader opens the link and chooses a password. The app then signs the leader in.

The link works one time and expires after 7 days. Anyone who has the link can set the password, so send it only to the leader.
To make a new link, select "Reset password". A change to `SECRET_KEY` stops all links.

On the "Users" page, an admin can also do these tasks:

- **Find a user:** Search for a name or email address, or filter by role, status, and the last time that the user was active.
- **Reset a password:** The app makes a new link.
- **Change a role:** The new role works at once.
- **Disable or enable an account:** A disabled account cannot sign in. It loses access at once. Its reports stay.

A password change or reset signs the account out of all other browsers. Saved drafts stay.

### See who is active

The "Users" page shows when each person last used the app, and their last sign-in. People stay signed in for 30 days after each visit,
so "Last active" is usually the better date. It can be up to one hour old.
"No record" means that the person did not use the app after this feature was added.

To disable inactive accounts automatically, set `DISABLE_INACTIVE_DAYS` in `.env`, for example `DISABLE_INACTIVE_DAYS=365`.
The minimum is 30. Without this setting, the app does not disable accounts.

- The app checks on the first visit of each day. The audit log shows each account that it disables.
- The days count from the last visit. With no record, they count from the day that the account or this feature was added.
- The app never disables an admin in this way.
- If an admin enables the account again, the days start again.

### If an admin forgets the password

Another admin can reset it on the "Users" page. If no other admin exists, run this on the server:

    flask --app app set-password

## Activity ID

Each report must have the ID of its activity on `activities.outdoors.org`, such as `act00021248`.
The ID is the last part of the web address. A leader can paste the full address, and the app keeps only the ID.

- The app checks the form of the ID. It does not check that the activity exists.
- Reports from before this question have no ID. To add one, edit the report.
- The search on the "Reports" page finds the ID. The CSV file has it in the column "Activity ID", after "Activity title".

## Waivers

After a leader submits a report, the next page asks for the signed waiver. A person can choose several files at once.
The app saves them and sends them in one email. If a person adds files later, the app sends them in a new email.
The leader and all admins can also upload a file or select "Resend" on the page of the report, at any time.
"Resend" works after a failure and after a success. The report lists and the CSV file show if a waiver was uploaded and sent.

The leader and all admins can also select "Delete" next to an upload. They must enter a reason.
This deletes all files of that upload from the app. The audit log keeps the reason.
You cannot undo it. It does not delete an email that was sent, or the copies in old backups.

To configure email, add these lines to `.env`. Then restart the app.

| Setting | Meaning |
|---|---|
| `SMTP_HOST` | The email server, for example `smtp.gmail.com`. Without it, the app saves files but cannot send them |
| `SMTP_PORT` | Optional. The default is `587` |
| `SMTP_USER`, `SMTP_PASSWORD` | The sign-in for the email server. Gmail needs an "app password" |
| `MAIL_FROM` | Optional. The sender address. The default is `SMTP_USER` |
| `WAIVER_EMAIL` | Optional. Who gets the waivers. The default is `activityreport@amcdv.org` |
| `SMTP_SECURITY` | Optional. `starttls`, `ssl`, or `none`. The default is `ssl` for port 465 and `starttls` for all others. Use `none` only for tests |

The files are in the database, so each backup has them. They contain signatures. Keep the backups private.

## Statistics

Data Coordinators and Admins select "Statistics" under "Analytics" in the header. Select a year. The page shows activities, participants, and miles
for that year, in total and by committee, region, and month. It also shows the number of canceled activities.

- A report belongs to the year of its activity start date.
- Activities do not include canceled activities.
- Miles add only the miles that leaders typed. Some activities use a recognition distance and have no miles.
  The page shows how many activities have miles, and a dash where a row has none.
- Region "Other" is one row. The text that leaders typed for it is in the CSV file.
- The counts are in `stats.py`. To add a table, add a key to `groups` in `summarize` and a line to `tables` in `templates/stats.html`.

## Participants

Data Coordinators and Admins select "Participants" under "Analytics". The page shows the activities and miles of each person,
for the selected year and for all years ("Lifetime"). Enter a name to search.
The search uses the names on all pages.

- Each person gets the miles of the activity. Here a recognition distance counts, for example 15 miles for a half day of trail work.
- Only reports with participant names count. The reports from the old website do not have names, so lifetime totals start in 2026.
- The app finds a person by name. The order of the words does not matter. A spelling mistake makes a second person,
  and two people with the same name are one row. The app ignores names with the word "Illegible".

## Sort the submitted reports

The last submitted report is first. To sort by date, select "Start date" in the table heading. Select it again to change the direction.
The sort stays when you use the filters or open a report. The CSV file uses the same order.
The search, the filters, and the CSV file use the reports on all pages.

## Filter the long lists

The submitted reports, participants, users, and audit log have filters. The list changes when you type or select, with no new page.
The server finds the rows, so a search looks at all pages of the list. Without JavaScript, select the button, for example "Show reports".

To change the number of rows, select "Rows on each page". The list of users has no pages.
The sizes are in `PAGE_SIZES` in `filters.py`.

## Edit a submitted report

Leaders edit their own reports. Data Coordinators and Admins edit all reports.
The statistics, the CSV file, and the pages of the report show the change at once.

- **One report:** Open the report. Select "Edit" next to "Answers". You can change all answers.
  The app checks only the answers that you change, because old reports can break newer rules.

Only Data Coordinators and Admins can do these:

- **Miles of one participant:** Open the report. Select "Edit" next to "Participant miles". Enter miles for a person
  with a different distance, or 0 for no miles. This changes the statistics of that person, not the miles of the activity.
- **Name of one participant in all reports:** Select "Participants". Search for the person. Select "Correct".
  The page shows similar names and the reports that change. If the correct name exists, the two rows become one.

The table `report_edits` keeps the old answers, the time, and the person. An email that was already sent does not change.

## Audit log

Admins select "Audit log" under "Admin tools". The page shows who did what, newest first. It shows these events:

- An edit of a submitted report, with the old and new answers. This includes corrected names and miles.
- A deleted waiver: the reason, the file names, who uploaded it, and if it was sent. The log does not keep the files.
- A download of the CSV file: the number of reports, and the filters.
- A new user, a changed role, and a disabled or enabled account.
- A password reset by an admin, and a password that a person changed. The log never has a password.

"Server" means the app itself, or a command on the server such as `flask create-admin`.
Edits of reports are there from the first edit. All other events start on the day that this page went live.
The log does not show sign-ins or the command that loads old reports.
The app only adds events. A person with access to the database file can change them.

To add an event, add its name to `EVENTS` in `audit.py`. Then call `_log` in `db.py` in the same change.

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

## Load the old Google Form reports

Do this one time for each real database. The file `docs/existing-reports/seed.sql` has the old reports and the leader accounts.
It is private and is not in git. Get it from the person who has it.

1. Start the app and make the first admin (see "Accounts").
2. Run: `flask --app app seed docs/existing-reports/seed.sql`

In a container, run this for step 2:

    docker compose exec -T app flask seed - < docs/existing-reports/seed.sql

The command makes a backup first. If there is an error, it adds nothing. If you run it again, it skips what exists. It adds participant names to old reports that do not have them.
The leaders cannot sign in yet. Select "Reset password" on the "Users" page to make a link for each leader.

## Put it on a server

The server must have:

- Python 3.11 or newer
- HTTPS
- A disk that keeps files after a restart. Some free hosts delete files. Do not use them.

Install the packages with `pip install -r requirements.txt`. Make the `.env` file. Set `HTTPS_ONLY=yes`. Then start the app with:

    waitress-serve --port=8080 --call app:create_app

Do not use `make run` or `flask run` on a real server.

The app shows times, such as "Last saved" on the My reports page, in US Eastern time. To use a different time zone, set `TIME_ZONE` in `.env`, for example `TIME_ZONE=America/Chicago`.

## Run it in a container

You need Docker or Podman, with Compose. You do not need Python.

1. Make the `.env` file (see "Run it on your computer").
2. Start the app: `docker compose up -d --build`
3. Open `http://127.0.0.1:8080`. To use a different port, put `PORT=9000` before the command.

| Command | What it does |
|---|---|
| `docker compose logs app` | Shows the messages from the app |
| `docker compose exec app flask create-admin` | Adds an admin account |
| `docker compose exec app flask set-password` | Sets a new password for an account |
| `docker compose exec app flask backup` | Makes a backup in the `backups` volume |
| `docker compose cp app:/app/backups/. ./backups/` | Copies the backups to this computer (first run `mkdir -p backups`) |
| `docker compose down` | Stops the app. The reports stay |

- The reports are in a volume named `data`, not in the `data/` folder. A new volume starts empty.
- **`docker compose down -v` deletes all reports and backups.**
- After a change to the code or `options.toml`, run `docker compose up -d --build` again.
- After a change to `.env`, run `docker compose up -d --force-recreate`.
- Cloudflare can replace email addresses with "[email protected]". The "Users" and "Audit log" pages send `Cache-Control: no-transform`, which stops that.
- On a real server, put an HTTPS proxy (for example Caddy) in front of port 8080. The proxy must send the original `Host` header, or password links are wrong. Set `HTTPS_ONLY=yes` in `.env`. With this setting, sign-in does not work on plain `http://`.

## Change the database

The table layout is in the numbered files in `migrations/`. The app runs each new file at startup.

1. Add a file with the next number, for example `migrations/009_name.sql`.
2. Write the SQL change in it.
3. Restart the app.

Never edit a file that ran on a real database. Make a backup before you restart the app.
Write the change in `CHANGELOG.md`, under "Before you update".

## Problems and feature requests

The bottom of each page has the links "Report a problem" and "Request a feature". They work without an account.
Each page shows who to email and what to write. The default address is `systemadmin@amcdv.org`.
To change it, set `FEEDBACK_EMAIL` in `.env`, for example `FEEDBACK_EMAIL=help@example.org`. Then restart the app.

## Automatic checks on GitHub

GitHub runs three checks on each pull request, and after each merge into `main`. The steps are in `.github/workflows/`.

- **Tests:** runs `make test` and `make lint`.
- **E2E tests:** runs `make e2e-test`. These tests do full tasks in Chromium, and they test `static/app.js`.
- **Security:** looks for known vulnerabilities in the Python packages. It also runs each Monday.

Put a test in `e2e_tests/` only if it needs a browser. Put all other tests in `tests/`, because they are faster.

To stop a merge when a check fails, `main` needs a rule on GitHub. An owner of the repository makes it one time:

1. Open "Settings", "Rules", "Rulesets". Select "New branch ruleset".
2. Enter a name. Set "Enforcement status" to "Active". Under "Target branches", add the default branch.
3. Select "Require a pull request before merging". Set the approvals to 0 if one person does all the work.
4. Select "Require status checks to pass". Add the checks "Tests", "E2E tests", and "Security". They are in the list after their first run.
5. Save the rule.

With this rule, nobody can push to `main` directly. Each change needs a pull request.

Make a second rule to protect the releases. Select "New tag ruleset" and add the pattern `v*`.
Select "Restrict updates" and "Restrict deletions". Do not select "Restrict creations", because the workflow "Release" makes the tags.

### Security settings on GitHub

An owner of the repository turns these on one time, in "Settings", "Advanced Security":

- **Dependabot alerts** and **Dependabot security updates:** tell you about packages with known vulnerabilities.
- **Code scanning:** select "Set up", then "Default". CodeQL then looks for unsafe code.
- **Secret scanning** and **Push protection:** look for passwords and keys in the code.

To stop a merge when CodeQL finds a problem, add "Require code scanning results" to the rule for `main`.

Dependabot also opens pull requests for new versions each week. The settings are in `.github/dependabot.yml`.

### If the check "Security" fails

1. Read the log. It shows the package, the vulnerability, and the version that corrects it.
2. Increase the minimum version of the package in the requirements file. Run the tests. Open a pull request.
3. After the merge, make a release and update the server. The server keeps the old package until you do this.

## Versions

A version is the year, the month, and the number of the release in that month. For example, `2027.01.2` is the second release of January 2027.
The version is `VERSION` in `app.py`. After sign-in, people see it at the bottom of each page. The app also prints it when it starts.
Give the version when you report a problem. `CHANGELOG.md` lists the changes in each version.

The database has its own number: the last file in `migrations/` that ran. You do not set it.

### Make a release

1. Make a branch for the release from `main`.
2. Set `VERSION` in `app.py`.
3. In `CHANGELOG.md`, add the version at the top with the date, for example `## 2027.01.2 (January 20, 2027)`. List the changes.
4. If the update needs a new setting, changes the database, or changes the CSV columns, add "Before you update".
5. Run `make test`, `make e2e-test`, and `make lint`.
6. Commit the two files. Open a pull request. Merge it into `main` after the checks pass.
7. On GitHub, open "Actions". Select "Release", then "Run workflow". Keep the branch `main`.

The workflow reads the version from `app.py` and runs the tests again. Then it makes the tag, for example `v2027.01.2`,
and a GitHub release with the text from `CHANGELOG.md`. It does not update the server.
It stops if the tag exists, if the changelog has no date for the version, or if a test fails.

Never move or reuse a tag. If a release has an error, make a new release.

### Update the server

Run tags on the server, not `main`. Commit changes to `options.toml` before the release, not on the server.

1. Read "Before you update" in `CHANGELOG.md` for each version after yours.
2. Make a backup and copy it to a different computer (see "Back up the reports").
3. Get the version: `git fetch --tags`, then `git checkout v2027.01.2`.
4. In a container, run `docker compose up -d --build`. Without a container, install the packages again and restart the app.
5. Sign in. Check the version at the bottom of the page.

### Go back to an old version

If the new version did not change the database, check out the old tag and do step 4 of "Update the server".

If it changed the database, the old version does not start. It shows "The database is newer than the app".
You must also restore the backup from before the update. **This deletes all reports and changes since that backup.**
Make a backup of the new database first, so that you can find them later.

1. Stop the app.
2. Check out the old tag.
3. Restore the old backup (see "Back up the reports").
4. Start the app. In a container, use `docker compose up -d --build`.

In a container, use these commands for steps 1 and 3. Use the name of your backup file:

    docker compose stop app
    docker compose run --rm app cp backups/reports-2027-01-20-090000.db data/reports.db

## What each file does

| File | Purpose |
|---|---|
| `app.py` | Starts the app, reads the settings, and has the command-line commands |
| `auth.py` | Sign in, sign out, password links, change password, and who may open which page |
| `report.py` | Pages for leaders, and the edit page for all roles |
| `filters.py` | Search, filters, and sort order for the list of submitted reports |
| `admin.py` | Pages for Data Coordinators and Admins: all reports, statistics, CSV file. Accounts and the audit log are only for Admins |
| `audit.py` | The events of the audit log, and its search and filters |
| `waiver.py` | Waiver files: upload, email, resend, and delete |
| `feedback.py` | Pages that tell people how to report a problem or request a feature |
| `stats.py` | The counts for the statistics and participants pages |
| `fields.py` | The questions and the rules for each answer |
| `db.py` | All database code |
| `migrations/` | The database layout, as numbered SQL files |
| `options.toml` | Drop-down lists |
| `templates/` | Page HTML |
| `static/` | Colors (`tokens.css`), layout (`app.css`), script (`app.js`) |
| `tests/` | Automatic checks |
| `e2e_tests/` | End-to-end (E2E) tests in a real browser |
| `Makefile` | Short commands |
| `.github/` | The checks on each pull request, the workflow "Release", and the settings of Dependabot |
| `tools/release_notes.py` | Checks that a version is ready for release. The workflow "Release" uses it |
| `Dockerfile`, `compose.yaml` | Run the app in a container |
| `CHANGELOG.md` | The changes in each version |

## Add a question

Example: add "Weather" to the details step.

1. In `fields.py`, add `("weather", "Weather", "details"),` to `FIELDS`.
2. In `templates/details_fields.html`, add `{{ f.text("weather", "Weather", data, errors) }}`.
3. If the answer is required, add `need("weather", "Enter the weather.")` in `validate`.
4. Run `make test`.

The database does not need a change.

## Before real use

- Check the lists and the paddling default distance in `options.toml`.
- Check the fonts and support colors with AMC brand staff.
- Test with a keyboard, a screen reader, and a phone.
- Choose who owns the server, the admin accounts, and the backups.

## Known limits

- The app does not send a receipt email. It shows a record number.
- Waiver files are PDF, JPG, or PNG. One upload has 10 MB or less in total. A report has 10 files or fewer. A person can delete a full upload, but not one file of it.
- "Sent" means that the email server accepted the email. The app does not know if the email arrived.
- Leaders cannot reset their own forgotten password. An admin must send a new link.
- Too many wrong passwords (10 in 10 minutes) block that email address for a while. The count is in memory. It resets when the app restarts. Someone can also use this to block a real leader for a short time.
- An admin cannot disable their own account or change their own role.
- A browser holds one unfinished report at a time. Do not use two tabs.
- Unfinished drafts stay in the database.
- Distance accepts one decimal only (style guide rule). A leader must round 2.25 to 2.3.
- The fonts load from Google Fonts. If they do not load, the browser uses its own fonts.

## Design rules

The rules are in `docs/design/STYLEGUIDE.md`.
