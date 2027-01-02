# AMC data entry style guide

Version 1.2. This guide applies to data entry tools for AMC staff and volunteers.

**Status of the source.** The core colors and lime were sampled from screenshots of outdoors.org. Gelica and Benton Sans are the fonts in the 2025 Year in Review. The support colors are proposals. Confirm them with AMC brand staff before release.

**How to use this guide.** Each rule has an ID. Use the ID in review comments and in `CHECKLIST.md`. Use the values in `tokens/tokens.css` and `tokens/tokens.json`. Do not type color, size, or font values by hand.

## 1. Principles

1. **Keep data correct.** Check input while the user types. Show each error next to its field.
2. **Be fast for experts.** Let users do each task with the keyboard.
3. **Show every state.** Show if data is saved, unsaved, or in error.
4. **Protect the work.** Save drafts often. Ask for confirmation before the app deletes data.
5. **Look like AMC.** Use olive, gold, and bone. Use soft serif headings and calm, plain words.

## 2. Color rules

| ID | Rule |
|---|---|
| COL-01 | Use only colors from `tokens.css`. |
| COL-02 | Body text uses Olive 900 on White, Bone 200, or Bone 50. |
| COL-03 | Text contrast is 4.5 : 1 or more. Large text (24 px and up) is 3 : 1 or more. Use the pairs in `tokens.json` > `approved-text-pairs`. |
| COL-04 | Never use Gold 500 as text on a light background. Use Gold 700. |
| COL-05 | Control borders have 3 : 1 contrast or more. Use `--amc-border`. |
| COL-06 | Never use color alone to show a status. Add an icon and a word. |
| COL-07 | Use olive for the main action. Use lime for a second-level action. Use gold for the one top call to action, emphasis, and selection. |
| COL-08 | Colors that the user must distinguish differ in lightness, not only in hue. |
| COL-09 | The page background is Bone 200. Cards, fields, and tables are White. |
| COL-10 | Use only Olive 900 text on Lime 500. |
| COL-11 | On Olive 900 sections, headings are Gold 500. Body text is Bone 50. Do not put form fields in these sections. The body of a form section is White, so its fields are correct. |

## 3. Type rules

| ID | Rule |
|---|---|
| TYP-01 | Page, section, and item headings use Gelica 600 (stand-in: Young Serif). Body text uses Benton Sans (stand-in: Libre Franklin). Data uses IBM Plex Mono. |
| TYP-02 | Use the type scale in `tokens.json`. Do not use text smaller than 14 px. |
| TYP-03 | Align numbers to the right in tables. Use tabular figures. |
| TYP-04 | Use sentence case for labels, buttons, and titles. Do not use all capital letters for more than three words. |
| TYP-05 | Keep a line of text under 75 characters. |
| TYP-06 | Show record IDs, codes, and coordinates in the mono font. |
| TYP-07 | Titles on olive bands and bars use the body font: 20 px for bands, 16 px for expanding sections. |

## 4. Space and layout rules

| ID | Rule |
|---|---|
| LAY-01 | Use the 4 px space scale. Field to field gap is 16 px. Group to group gap is 32 px. |
| LAY-02 | A screen has an app bar, a step list, a form area, a summary, and an action bar. |
| LAY-03 | The form area is 720 px wide or less. Use one column of fields. Use two columns only for short, linked fields. |
| LAY-04 | Layouts work from 320 px width to 1440 px width with no sideways page scroll. |
| LAY-05 | Under 640 px: one column, steps become a drop-down, summary moves below the form. |
| LAY-06 | The action bar stays in view. The main action is on the right. |
| LAY-07 | Wide tables scroll sideways inside their own box. |
| LAY-08 | The header bar is Bone 300 with Olive 900 text. |
| LAY-09 | Put the Delaware Valley Chapter badge at the left of the header bar. Use 52 px (48 px under 640 px). Alt text: “AMC Delaware Valley Chapter”. Do not recolor or stretch it. |
| LAY-10 | Cards have square corners and no border. |
| LAY-11 | Group related fields in a form section: an Olive 900 band, a Gold 500 title, and a White body. |
| LAY-12 | Show read-only values with a bold label above each value. Use one to three columns. |
| LAY-13 | Use an expanding section for help that not all users need. Use `details` and `summary`. Never hide an error or a required field in it. |
| LAY-14 | On an olive band, the focus ring is a 2 px olive gap and a 3 px gold ring. |

## 5. Control rules

| ID | Rule |
|---|---|
| CTL-01 | Each control is 44 px high and 44 px wide or more. |
| CTL-02 | Each screen has one main action. Make it a primary or accent button. |
| CTL-03 | Put the label above the field. Never use a placeholder as a label. |
| CTL-04 | Link every label to its field with `for` and `id`. |
| CTL-05 | Mark optional fields with the word “optional”. Do not use stars. |
| CTL-06 | Group related checkboxes or radio buttons in a `fieldset` with a `legend`. |
| CTL-07 | Use a checkbox to choose many items, a radio button to choose one, and a switch for a setting that takes effect at once. |
| CTL-08 | Use native elements (`button`, `a`, `input`, `select`). Do not add `role` or `onClick` to a `div` or `span`. |
| CTL-09 | An icon-only button has an accessible name (`aria-label`). |
| CTL-10 | Every focusable element shows the focus ring (`--amc-focus-ring`). Never remove it. |
| CTL-11 | Do not disable the Submit button with no reason. Show what is missing. |
| CTL-12 | A destructive button says exactly what it does, for example “Delete 2 records”. Do not use “OK” or “Yes”. |

## 6. Feedback and state rules

| ID | Rule |
|---|---|
| FBK-01 | Check a field when the user leaves it. Do not show an error while the user types for the first time. |
| FBK-02 | An invalid field has `aria-invalid="true"` and `aria-describedby` that points to its message. |
| FBK-03 | Show an error summary at the top after a failed submit. Each item links to its field. Move focus to the summary. |
| FBK-04 | Keep the data that the user typed. Never clear a field after an error. |
| FBK-05 | Status messages use `role="status"`. Errors use `role="alert"`. |
| FBK-06 | Show the save state in the app bar at all times: saved, unsaved changes, saving, could not save. |
| FBK-07 | Save a draft every 30 seconds and when the user changes step. Warn before the user leaves with unsaved changes. |
| FBK-08 | A toast stays 8 seconds and offers Undo for results that can be undone. A toast never holds the only copy of an error. |
| FBK-09 | A confirm dialog names the action and the item. The safe choice is first and receives focus. |

## 7. Table rules

| ID | Rule |
|---|---|
| TBL-01 | Keep the table header visible. Give the table a caption or an accessible name. |
| TBL-02 | Selected rows use Olive 100. The row that the user edits uses Gold 100. |
| TBL-03 | Edit a row in place. Show Save and Cancel in the same row. |
| TBL-04 | Show an error in the cell and in the row. Use an icon and text. |
| TBL-05 | Each row checkbox has an accessible name that includes the record ID. |
| TBL-06 | The table header row is Olive 900 with Bone 50 text. In this row, use the focus ring from LAY-14. |

## 8. Data conventions

| Item | Format | Example |
|---|---|---|
| Date | MM/DD/YYYY | 11/14/2026 |
| Time | 12-hour clock with AM or PM, local time | 8:30 AM |
| Hours | Decimal, steps of 0.25, unit shown | 6.5 hours |
| Distance | Miles, one decimal | 2.4 miles |
| Coordinates | Decimal degrees, latitude first | 44.2706, -71.3033 |
| Record ID | Made by the system. Read-only. | REC-2026-004817 |
| Empty value | Dash. Never 0 for “no data”. | — |
| Names | Store full names. Show first initial and last name in lists. | M. Okafor |

## 9. Writing rules (ASD-STE100)

| ID | Rule |
|---|---|
| WRT-01 | Write one instruction in each sentence. |
| WRT-02 | Use 20 words or fewer in an instruction. Use 25 words or fewer in other text. |
| WRT-03 | Start an instruction with a verb: “Enter”, “Select”, “Check”. |
| WRT-04 | Use the active voice. |
| WRT-05 | Use one word for one meaning. Use “record” everywhere. Do not change to “entry” or “item”. |
| WRT-06 | Use short, common words. Do not use slang, idioms, or jokes. Do not use “please” in instructions. |
| WRT-07 | Say what happened. Then say what to do. Do not blame the user. |

| Where | Avoid | Use |
|---|---|---|
| Field error | Invalid input detected in the date field. | Enter the date as MM/DD/YYYY. |
| Required field | This field cannot be left blank! | Enter the number of hours. |
| Success | Your submission has been successfully processed. | Record saved. |
| Save failure | Oops! Something went wrong. | The record did not save. Check your connection. Then select “Retry”. |
| Help text | Please make sure to provide the appropriate trail designation. | Use the name on the trail sign. |
| Button | Submit | Submit record |
| Destructive button | Yes | Delete 2 records |

## 10. Accessibility rules

Each screen meets WCAG 2.2 level AA.

| ID | Rule |
|---|---|
| ACC-01 | A user does every task with the keyboard. Tab order follows the visual order. |
| ACC-02 | Keyboard map: Tab and Shift+Tab move focus. Enter activates a button and saves an edited row. Space toggles a checkbox, radio button, or switch. Arrow keys move in lists and radio groups. Esc closes a menu or dialog and cancels a row edit. |
| ACC-03 | The page works at 200% zoom and at 320 px width. |
| ACC-04 | Motion is short. It stops when the user sets “reduce motion”. |
| ACC-05 | SVG icons that only decorate have `aria-hidden="true"`. |
| ACC-06 | Each page has a `lang` attribute and a title. |

## 11. Where to find examples

- `components/`: copy-ready HTML for each component and state.
- `mocks/`: the original design boards, as HTML and PNG, for people.
