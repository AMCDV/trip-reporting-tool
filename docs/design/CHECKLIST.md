# AMC data entry compliance checklist

Use this checklist to review a screen, a component, or a pull request against `STYLEGUIDE.md`.

## How to run a review

1. Run the automated checks: `python3 tools/check_amc.py <files or folders>`.
2. Do each manual check below. Open the screen. Use the keyboard.
3. Write the report in the format at the end of this file.

## Automated checks (`tools/check_amc.py`)

| Check | Rule | What the tool finds |
|---|---|---|
| A1 | COL-01 | A hex color that is not in `tokens/tokens.json` |
| A2 | TYP-02 | A `font-size` under 14 px |
| A3 | CTL-10 | `outline: none` or `outline: 0` with no `box-shadow` on the same selector or element |
| A4 | CTL-08 | A `div` or `span` with `onclick` or `role="button"` |
| A5 | CTL-03, CTL-04 | An `input`, `select`, or `textarea` with no `id` that a `label for` uses, and no `aria-label` |
| A6 | ACC-06 | An HTML file with no `lang` attribute or no `title` |
| A7 | COL-03 | A pair of `color` and `background` in one inline style that is not in `approved-text-pairs` and has contrast under 4.5 : 1 |

The tool does not replace the manual checks. It finds only what it can read in the source.

## Manual checks

| ID | Check | How to check |
|---|---|---|
| M1 | COL-04, COL-06 | No gold text on a light background. Each status has an icon and a word. |
| M2 | CTL-01 | Each control is 44 × 44 px or larger. |
| M3 | CTL-02 | The screen has one main action. |
| M4 | CTL-11 | No button is disabled without a visible reason. |
| M5 | CTL-12 | Each destructive button names its action and item. |
| M6 | FBK-01 to FBK-04 | Enter a bad value, leave the field, and submit. Check the message, the summary, the focus, and the kept data. |
| M7 | FBK-06, FBK-07 | The save state shows at all times. A draft is saved. A warning shows before the user leaves with unsaved changes. |
| M8 | ACC-01, ACC-02 | Do the full task with the keyboard only. Focus is always visible and in a logical order. |
| M9 | ACC-03, LAY-04 | At 320 px width and at 200% zoom, no content is lost and the page does not scroll sideways. |
| M10 | LAY-05 | Under 640 px, the layout is one column. |
| M11 | TBL-01 to TBL-05 | The table follows the table rules. |
| M12 | WRT-01 to WRT-07 | Read all text. Instructions are short, active, and use one word for one meaning. |
| M13 | Data conventions | Dates, times, hours, distances, and IDs use the formats in section 8 of the style guide. |
| M14 | Screen reader | A screen reader reads each label, error, and status in the right order. |

## Report format

```
Screen or file: <name>
Result: PASS | FAIL

Failures
- <Rule ID> <file>:<line or element> — <what is wrong> — <how to fix it>

Not checked
- <check ID> — <reason>
```

Report each rule as pass, fail, or not checked. Do not report a rule as pass if you did not check it.
