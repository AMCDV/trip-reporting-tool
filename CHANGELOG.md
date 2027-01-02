# Changelog

This file lists the changes in each version, newest first. It is for admins and Data Coordinators.
A version is the year, the month, and the number of the release in that month, for example `2027.01.1`.

Each version has the section "Before you update" if an update needs more than the usual steps.
It lists new settings in `.env`, changes to the database, and changes to the columns of the CSV file.

## 2027.01.1 (not released)

The first version for real use. It replaces the Google Form.

- Leaders sign in, submit trip reports, edit their own reports, and upload signed waivers.
- Data Coordinators read and edit all reports, see statistics and participant miles, and download the CSV file.
- Admins manage accounts and read the audit log.
- The app can disable inactive accounts. This is off until you set `DISABLE_INACTIVE_DAYS` in `.env`.
- The bottom of each page has links to report a problem and to request a feature. The emails go to `systemadmin@amcdv.org`.
  To change the address, set `FEEDBACK_EMAIL` in `.env`.
- After sign-in, the bottom of each page shows the version of the app. The startup message also shows it.
- The app does not start if a newer version changed the database.
