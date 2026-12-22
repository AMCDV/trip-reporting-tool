# AMC design rules for agents

## When you build or change UI

1. Read `STYLEGUIDE.md` before you write UI code.
2. Import `tokens/tokens.css`. Use its CSS variables for every color, font, size, space, and radius. Do not type values by hand.
3. Start from `components/` when you build a button, field, alert, tag, table, dialog, or app shell. Copy the markup and classes.
4. Write all user-facing text to the writing rules in section 9 of the style guide.

## When you review UI

1. Run `python3 tools/check_amc.py <changed files>`.
2. Follow `CHECKLIST.md`. Report each rule as pass, fail, or not checked.
3. Quote the rule ID (for example `CTL-10`) in each finding.

## Hard rules

- Never use Gold 500 as text on a light background. Use Gold 700.
- Use only Olive 900 text on Lime 500.
- Put the Delaware Valley Chapter badge in the header bar (LAY-09).
- Group related fields in form sections (LAY-11). Do not hide errors in expanding sections (LAY-13).
- Never remove the focus ring.
- Never use a placeholder as a label.
- Never use color alone to show a status.
- Use `button`, `a`, `input`, `select` and `textarea`. Do not add `onclick` or `role="button"` to a `div` or `span`.
- Controls are 44 px high and 44 px wide or more.

## If the guide has no rule

Use the five principles in the style guide, section 1. If a choice changes a rule or a token, tell the user. Do not change the tokens yourself.
