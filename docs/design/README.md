# AMC data entry design package

Version 1.2, December 2026. A design library and style guide for AMC data entry tools.

**Source note.** The core colors (olive `#293318`, gold `#E0BC24`, bone `#EADFCE`, lime `#A7B238`) were sampled from a screenshot of outdoors.org. The support and status colors are proposals. Confirm them with AMC brand staff before release. The logo is the AMC Delaware Valley Chapter badge in `assets/`.

**Fonts.** Headings use Gelica and body text uses Benton Sans. Both need a license, so they are not in this package. To use it, add the web project from your Adobe Fonts account (or a self-hosted license) to the app. The CSS already names both fonts first. Without them, Young Serif and Libre Franklin show.

## What is in this package

| Path | For | What it is |
|---|---|---|
| `STYLEGUIDE.md` | Agents and people | All rules, with IDs |
| `CHECKLIST.md` | Agents and people | Review steps and report format |
| `AGENTS.md` | Agents | Short instructions to copy into a project (`AGENTS.md` or `CLAUDE.md`) |
| `tokens/tokens.json` | Agents and tools | Every design value, as data |
| `tokens/tokens.css` | Code | The same values as CSS variables |
| `components/` | Code and agents | Copy-ready HTML and CSS for each component |
| `tools/check_amc.py` | Agents and CI | Basic automated checks |
| `HANDOFF.md` | Agents and people | Context, decisions, open items, and how to continue in a new session. Read this first. |
| `mocks/` | People | The original design boards as HTML and PNG |
| `mocks/activity-report/` | People | The six AMC-DV activity report screens as HTML and PNG |
| `assets/amc-dv-badge.png` | People and code | The AMC Delaware Valley Chapter badge, used in the header of all screens |
| `design-file-source/` | Backup | Source of the Claude Design canvas (needs the Design runtime to open) |

## Add it to a project

1. Copy this folder into the project as `design/`.
2. Copy the text of `AGENTS.md` into the project's `AGENTS.md` or `CLAUDE.md`.
3. Import `design/tokens/tokens.css` in the app.
4. Optional: run `python3 design/tools/check_amc.py src/` in CI.

## The mocks

`mocks/` holds the six boards from the Claude Design file:

1. Overview and color
2. Type, space, and layout
3. Buttons and form controls
4. Feedback and data display
5. Record entry form (a full sample screen)
6. Writing and accessibility

Open the `.html` files in a browser. The `.png` files are full-page pictures for quick review. The HTML files load the fonts from Google Fonts. Without a network connection, a fallback font shows and the spacing may differ a little.

The mocks are the visual source for the rules. If a mock and `STYLEGUIDE.md` disagree, the style guide and the tokens are correct.
