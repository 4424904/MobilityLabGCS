#!/usr/bin/env python3
"""v1.3.3 layout report: reads every <res>_<config>/layout.log written by layout_check.sh and
writes results.json + README.md. A state fails when it has
  overlaps   two visible texts that cover each other
  clipped    a text cut by its container by more than 4 % (scroll views excepted)
  offscreen  a text outside the window
  panels     two tagged panels (top-bar parts, map search / HUD / ACACT strip / tool strip, toast) that overlap
and a configuration fails on QML errors, binding loops, a driver wait that timed out or a top bar
the planner could not fit (overflow). Elided texts are listed for review, not failed.
usage: layout_report.py <dir with config folders> [--before]"""
import json, os, re, sys, glob

root = sys.argv[1]
before = "--before" in sys.argv
rows, issues, summary = [], [], {}
EXPECTED_STATES = None

for d in sorted(glob.glob(os.path.join(root, "*x*_*"))):
    if not os.path.isdir(d):
        continue
    cfg = os.path.basename(d)
    log = os.path.join(d, "layout.log")
    lines = open(log, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(log) else []
    probes, bars, errs, timeouts = [], [], [], []
    for l in lines:
        m = re.search(r"MLLAYOUT probe (\{.*\})", l)
        if m:
            try:
                probes.append(json.loads(m.group(1)))
            except Exception as e:
                errs.append("unparsable probe: %s" % e)
            continue
        m = re.search(r"MLLAYOUT bar (\{.*\})", l)
        if m:
            try:
                bars.append(json.loads(m.group(1)))
            except Exception:
                pass
            continue
        if "wait timed out" in l:
            timeouts.append(l.split("MLLAYOUT ", 1)[-1][:120])
        if re.search(r"Binding loop|binding loop|TypeError|ReferenceError|qml.*Error", l) and "MLLAYOUT" not in l:
            errs.append(re.sub(r"^\s*[0-9.]+\s*", "", l)[:220])
    overflow = [b for b in bars if b.get("cfg", {}).get("overflow")]
    cfg_fail = bool(errs) or bool(timeouts) or bool(overflow) or (not before and not probes)
    st = {"states": len(probes), "fail_states": 0, "errors": sorted(set(errs))[:20], "timeouts": timeouts,
          "bar_overflow": [{"w": b["w"], "level": b["cfg"].get("level")} for b in overflow][:5],
          "bar_levels": sorted({(b["w"], b["cfg"].get("level"), b["cfg"].get("rows"), b["cfg"].get("tabs")) for b in bars})[-12:]}
    for p in probes:
        bad = p["nOverlaps"] + len(p["clipped"]) + len(p["offscreen"]) + len(p["panels"])
        rows.append({"cfg": cfg, "tag": p["tag"], "w": p["w"], "h": p["h"], "u": round(p["u"], 3), "veh": p["vehicles"],
                     "overlaps": p["nOverlaps"], "clipped": len(p["clipped"]), "offscreen": len(p["offscreen"]),
                     "panels": len(p["panels"]), "elided": len(p["elided"]), "ok": bad == 0})
        if bad:
            st["fail_states"] += 1
            issues.append({"cfg": cfg, "tag": p["tag"], "w": p["w"], "h": p["h"], "overlaps": p["overlaps"][:8],
                           "clipped": p["clipped"][:8], "offscreen": p["offscreen"][:8], "panels": p["panels"][:8]})
    st["ok"] = not cfg_fail and st["fail_states"] == 0
    summary[cfg] = st

json.dump({"summary": summary, "rows": rows, "issues": issues}, open(os.path.join(root, "results.json"), "w"), ensure_ascii=False, indent=1)

out = ["# Layout check (v1.3.3)", "",
       "Each configuration ran the console through 1–4 demo vehicles × STANDARD/ADVANCED × 한국어/English, the mission-start "
       "confirm, an ACACT warning and live window resizing, and checked every visible text in the window for overlap, "
       "clipping and leaving the window, and the main panels for overlap. Screenshots: `<config>/<state>.jpg`, top bar `<state>_bar.png`.", "",
       "| configuration | states | failing states | QML errors | driver timeouts | bar overflow | result |", "|---|---|---|---|---|---|---|"]
for cfg, st in summary.items():
    out.append(f"| {cfg} | {st['states']} | {st['fail_states']} | {len(st['errors'])} | {len(st['timeouts'])} | {len(st['bar_overflow'])} | {'PASS' if st['ok'] else 'FAIL'} |")
total_ok = all(st["ok"] for st in summary.values()) and bool(summary)
out += ["", f"**{'ALL PASS' if total_ok else 'FAILURES'}** — {sum(st['states'] for st in summary.values())} states in {len(summary)} configurations", ""]
if issues:
    out += ["## Issues", ""]
    for i in issues[:120]:
        out.append(f"### {i['cfg']} · {i['tag']} ({i['w']}×{i['h']})")
        for o in i["overlaps"]:
            out.append(f"- overlap: “{o['a']}” ({o['ao']} {o['ar']}) × “{o['b']}” ({o['bo']} {o['br']}) area {o['area']}")
        for o in i["clipped"]:
            out.append(f"- clipped {o['lost']}%: “{o['t']}” ({o['o']} {o['r']})")
        for o in i["offscreen"]:
            out.append(f"- off-screen: “{o['t']}” ({o['o']} {o['r']})")
        for o in i["panels"]:
            out.append(f"- panels: {o['a']} {o['ar']} × {o['b']} {o['br']}")
        out.append("")
errs = [(c, e) for c, st in summary.items() for e in st["errors"]]
if errs:
    out += ["## QML errors", ""] + [f"- {c}: `{e}`" for c, e in errs[:60]] + [""]
tos = [(c, t) for c, st in summary.items() for t in st["timeouts"]]
if tos:
    out += ["## Driver waits that timed out", ""] + [f"- {c}: {t}" for c, t in tos] + [""]
open(os.path.join(root, "README.md"), "w").write("\n".join(out) + "\n")
print("\n".join(out[:40]))
sys.exit(0 if (total_ok or before) else 1)
