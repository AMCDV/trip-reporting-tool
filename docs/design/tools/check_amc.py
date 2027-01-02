#!/usr/bin/env python3
"""Basic AMC style checks for HTML and CSS files.

Usage: python3 tools/check_amc.py <file or folder> [...]
The exit code is 1 if the tool reports a finding.
This tool reads source text only. It does not replace the manual checks in CHECKLIST.md.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS = json.loads((ROOT / "tokens" / "tokens.json").read_text())

def collect_hex():
    found = set()
    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, str):
            for m in re.findall(r"#[0-9A-Fa-f]{6}\b", node):
                found.add(m.upper())
    walk(TOKENS["color"])
    found.add("#FFFFFF")
    return found

ALLOWED = collect_hex()
APPROVED = {(p["text"].upper(), p["background"].upper()) for p in TOKENS["approved-text-pairs"]}

def lum(h):
    h = h.lstrip("#")
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

def ratio(a, b):
    x, y = sorted([lum(a), lum(b)], reverse=True)
    return (x + 0.05) / (y + 0.05)

def line_of(text, pos):
    return text.count("\n", 0, pos) + 1

def check(path):
    text = path.read_text(errors="replace")
    out = []
    is_tokens = path.name in ("tokens.css", "tokens.json")

    if not is_tokens:  # A1
        for m in re.finditer(r"#[0-9A-Fa-f]{6}\b", text):
            if m.group(0).upper() not in ALLOWED:
                out.append(("COL-01", line_of(text, m.start()), f"Color {m.group(0)} is not a token."))

    for m in re.finditer(r"font-size\s*:\s*(\d+(?:\.\d+)?)px", text):  # A2
        if float(m.group(1)) < 14:
            out.append(("TYP-02", line_of(text, m.start()), f"Font size {m.group(1)} px is under 14 px."))

    for m in re.finditer(r"outline\s*:\s*(none|0)\b[^;}]*;?([^}]*)", text):  # A3
        if "box-shadow" not in m.group(0):
            out.append(("CTL-10", line_of(text, m.start()), "Outline is removed with no replacement focus style."))

    if path.suffix in (".html", ".htm"):
        for m in re.finditer(r"<(div|span)\b[^>]*(onclick|role=\"button\")", text, re.I):  # A4
            out.append(("CTL-08", line_of(text, m.start()), f"<{m.group(1)}> is used as a button. Use <button>."))

        labels_for = set(re.findall(r"<label\b[^>]*\bfor=\"([^\"]+)\"", text))
        for m in re.finditer(r"<(input|select|textarea)\b([^>]*)>", text, re.I):  # A5
            attrs = m.group(2)
            if re.search(r"type=\"(hidden|checkbox|radio)\"", attrs) and "aria-label" in attrs:
                continue
            if re.search(r"type=\"hidden\"", attrs):
                continue
            idm = re.search(r"\bid=\"([^\"]+)\"", attrs)
            if "aria-label" in attrs or "aria-labelledby" in attrs:
                continue
            if idm and idm.group(1) in labels_for:
                continue
            # a checkbox or radio inside a <label> is acceptable
            before = text[:m.start()]
            if before.rfind("<label") > before.rfind("</label>"):
                continue
            out.append(("CTL-03/04", line_of(text, m.start()), f"<{m.group(1)}> has no label."))

        if not re.search(r"<html[^>]*\blang=", text, re.I) or not re.search(r"<title>[^<]+</title>", text, re.I):  # A6
            out.append(("ACC-06", 1, "Missing lang attribute or title."))

        for m in re.finditer(r"style=\"([^\"]*)\"", text):  # A7
            st = m.group(1)
            c = re.search(r"(?<![-\w])color\s*:\s*(#[0-9A-Fa-f]{6})", st)
            b = re.search(r"background(?:-color)?\s*:\s*(#[0-9A-Fa-f]{6})", st)
            if c and b:
                pair = (c.group(1).upper(), b.group(1).upper())
                if pair not in APPROVED and ratio(*pair) < 4.5:
                    out.append(("COL-03", line_of(text, m.start()), f"Contrast {ratio(*pair):.2f} : 1 for {pair[0]} on {pair[1]}."))
    return out

def files(args):
    for a in args:
        p = Path(a)
        if p.is_dir():
            yield from (f for f in sorted(p.rglob("*")) if f.suffix in (".html", ".htm", ".css") and "tokens" not in f.parts)
        elif p.is_file():
            yield p

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    total = 0
    for f in files(sys.argv[1:]):
        for rule, line, msg in check(f):
            print(f"{f}:{line}: {rule}: {msg}")
            total += 1
    print(f"{total} finding(s).")
    sys.exit(1 if total else 0)

main()
