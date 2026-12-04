#!/usr/bin/env python3
"""Fill English-only entries of QGC's Korean translations with custom/i18n/ko_overrides.json and
(v1.3.4) custom/i18n/ko_full.json, in both translations/qgc_source_ko_KR.ts (C++/QML strings) and
translations/qgc_json_ko_KR.ts (settings, vehicle setup and mission command texts from JSON).

Run from the QGC source root before configuring (tools/ci_prepare.sh does this).
Left alone: firmware-plugin contexts (flight-mode names keep matching the autopilot documentation
and the voice announcements) and the generic QObject context (map provider names there are also
the keys of saved settings and the tile cache). Entries that already have Korean are not changed.
   usage: apply_ko.py [overrides.json ...]
"""
import html
import json
import os
import re
import sys

TS_FILES = ["translations/qgc_source_ko_KR.ts", "translations/qgc_json_ko_KR.ts"]
OVR = sys.argv[1:] or ["mlgcs/custom/i18n/ko_full.json", "mlgcs/custom/i18n/ko_overrides.json"]

EXCLUDE = re.compile(r"^(QObject$|.*FirmwarePlugin$)")
HANGUL = re.compile("[가-힣]")

overrides = {}
for path in OVR:   # later files win (ko_overrides.json: hand-checked operational wording)
    try:
        overrides.update({k: v for k, v in json.load(open(path, encoding="utf-8")).items() if not k.startswith("_")})
    except FileNotFoundError:
        print(f"apply_ko: {path} not found, skipped")

# (v1.3.6) wrong Korean in QGC's own translation: replaced even though it already has Korean
FIX_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom", "i18n", "ko_fixes.json")
try:
    fixes = {k: v for k, v in json.load(open(FIX_PATH, encoding="utf-8")).items() if not k.startswith("_")}
except FileNotFoundError:
    fixes = {}
overrides.update(fixes)

count = 0


def fix_context(match):
    global count
    block = match.group(0)
    name = re.search(r"<name>(.*?)</name>", block, re.S).group(1)
    if EXCLUDE.match(name):
        return block

    def fix_message(m):
        global count
        msg = m.group(0)
        src = re.search(r"<source>(.*?)</source>", msg, re.S)
        tr = re.search(r"<translation([^>]*)>(.*?)</translation>|<translation([^>]*)/>", msg, re.S)
        if not src or not tr or "numerusform" in msg:
            return msg
        source = html.unescape(src.group(1))
        current = html.unescape(tr.group(2) or "")
        if source not in overrides or (HANGUL.search(current) and source not in fixes):
            return msg
        count += 1
        new = "<translation>" + html.escape(overrides[source], quote=False) + "</translation>"
        return msg[:tr.start()] + new + msg[tr.end():]

    return re.sub(r"<message[^>]*>.*?</message>", fix_message, block, flags=re.S)


for TS in TS_FILES:
    count = 0
    text = open(TS, encoding="utf-8").read()
    text = re.sub(r"<context>.*?</context>", fix_context, text, flags=re.S)
    open(TS, "w", encoding="utf-8").write(text)
    print(f"apply_ko: {count} Korean strings filled in {TS}")
