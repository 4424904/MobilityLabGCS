#!/usr/bin/env python3
"""Hide upstream settings pages that point at the base project's own help and community (Help).
Run from the QGC checkout root (ci_prepare.sh)."""
import json, sys
p = "src/AppSettings/pages/SettingsPages.json"
d = json.load(open(p, encoding="utf-8"))
n = 0
for page in d.get("pages", []):
    if page.get("qml") == "HelpSettings.qml":
        page["visible"] = "false"
        n += 1
json.dump(d, open(p, "w", encoding="utf-8"), indent=4, ensure_ascii=False)
print(f"settings pages hidden: {n}")
sys.exit(0 if n else 1)
