#!/usr/bin/env python3
"""v1.3.1 field-style SITL check → sitl-field.json (see tools/ci_sitl.sh run_field).

  field_check.py --out OUT --app-log LOG [--app-log LOG2 ...]

Compares the flight modes the FC reported (field-*-modes.json, written by field_sitl.py) with the GCS voice
log, counts vehicle connections / disconnections and editing cycles, reads the GCS memory samples and the
crash-record self-test, and decides the checks."""
import argparse
import glob
import json
import os
import re

PX4_ID = {"POSCTL": "mode_position", "ALTCTL": "mode_althold", "MANUAL": "mode_manual", "STABILIZED": "mode_stab",
          "ACRO": "mode_acro", "OFFBOARD": "mode_offboard", "AUTO.LOITER": "mode_hold", "AUTO.TAKEOFF": "mode_takeoff",
          "AUTO.MISSION": "mode_mission", "AUTO.RTL": "mode_return", "AUTO.LAND": "mode_land"}
AP_ID = {"STABILIZE": "mode_stab", "ALT_HOLD": "mode_althold", "LOITER": "mode_loiter", "POSHOLD": "mode_poshold",
         "GUIDED": "mode_guided", "BRAKE": "mode_brake", "AUTO": "mode_auto", "LAND": "mode_land", "RTL": "mode_return",
         "SMART_RTL": "mode_smartrtl", "ACRO": "mode_acro", "SPORT": "mode_sport", "DRIFT": "mode_drift", "CIRCLE": "mode_orbit"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--app-log", action="append", default=[])
    ap.add_argument("--px4-window", default="")      # "t0 t1" unix times of the PX4 mode sequence
    ap.add_argument("--ap-window", default="")
    a = ap.parse_args()
    log = ""
    for f in a.app_log:
        try:
            log += open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            pass
    c, m, notes = {}, {}, []

    # ---- flight-mode voice -------------------------------------------------------------------
    voiced = re.findall(r"MLVOICE mode (.+?) -> (.+?) @ (\d+) (mode_\w+)", log)
    same = re.findall(r"MLVOICE mode same (.+?) @ (\d+)", log)
    m["voice_mode_lines"] = len(voiced)
    m["voice_mode_same"] = len(same)
    voiced_ids = [v[3] for v in voiced]
    for fw, table in (("px4", PX4_ID), ("ap", AP_ID)):
        p = os.path.join(a.out, "field-%s-modes.json" % fw)
        if not os.path.exists(p):
            notes.append("%s driver result missing" % fw)
            c["%s_mode_voice" % fw] = False
            continue
        r = json.load(open(p))
        rep = [x[1] for x in r.get("reported", [])]
        changes = rep[1:]                                  # the first report after connecting is not a change
        expect = [table.get(x, "mode_other") for x in changes]
        m["%s_fc_modes" % fw] = rep
        m["%s_expected_voice" % fw] = expect
        # every mode change the FC reported has its announcement (in order, as a subsequence of the voice log)
        it = iter(voiced_ids)
        missing = [e for e in expect if not any(v == e for v in it)]
        m["%s_missing_voice" % fw] = missing
        c["%s_mode_voice" % fw] = bool(r.get("heartbeat")) and len(expect) >= (8 if fw == "px4" else 6) and not missing
        # a repeated command for the mode the FC is already in must not be announced again
        req = r.get("requested", [])
        # (counted by the firmware's own mode name: PX4 "Position", ArduCopter "Stabilize")
        if fw == "px4":
            c["px4_repeat_not_announced"] = sum(1 for v in voiced if v[1] == "Position") <= expect.count("mode_position")
        else:
            c["ap_repeat_not_announced"] = sum(1 for v in voiced if v[1] == "Stabilize") <= expect.count("mode_stab")
        m["%s_requested" % fw] = req

    # ---- connections ---------------------------------------------------------------------------
    m["voice_connected"] = len(re.findall(r"MLVOICE queue connected", log))
    m["voice_disconnected"] = len(re.findall(r"MLVOICE queue disconnected", log))
    m["voice_link_lost"] = len(re.findall(r"MLVOICE queue link_lost", log))
    m["voice_link_back"] = len(re.findall(r"MLVOICE queue link_back", log))
    m["operator_disconnects"] = len(re.findall(r"MLFIELD disconnect vehicle", log))
    c["vehicle_reconnects"] = m["voice_connected"] >= 4 and m["voice_disconnected"] >= 2
    c["link_loss_recovered"] = m["voice_link_back"] >= 2

    # ---- operator side while vehicles come and go --------------------------------------------------
    m["edit_cycles"] = len(re.findall(r"MLFIELD cycle \d+ fly view", log))
    m["edit_ops"] = len(re.findall(r"MLFIELD op ", log))
    m["edit_errors"] = re.findall(r"MLFIELD op \w+ ERROR .*", log)[:10]
    m["qml_errors"] = len(re.findall(r"(TypeError|ReferenceError|Cannot read property)", log))
    m["autosaves"] = len(re.findall(r"MLPLAN autosave", log))
    c["edit_cycles"] = m["edit_cycles"] >= 10 and not m["edit_errors"]
    c["autosave_written"] = m["autosaves"] >= 3

    # ---- process and memory ------------------------------------------------------------------------
    alive = open(os.path.join(a.out, "field-alive.txt")).read().strip() if os.path.exists(os.path.join(a.out, "field-alive.txt")) else ""
    m["alive"] = alive
    c["gcs_ran_through"] = alive == "alive"
    rss = []
    p = os.path.join(a.out, "field-rss.txt")
    if os.path.exists(p):
        for line in open(p):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                rss.append((float(parts[0]), int(parts[1]) / 1024.0))
    if rss:
        t0 = rss[0][0]
        base = [r for t, r in rss if t - t0 >= 300] or [rss[-1][1]]
        m["rss_mb_start"] = round(rss[0][1], 1)
        m["rss_mb_at_5min"] = round(base[0], 1)
        m["rss_mb_end"] = round(rss[-1][1], 1)
        m["rss_mb_max"] = round(max(r for _, r in rss), 1)
        m["minutes"] = round((rss[-1][0] - t0) / 60.0, 1)
        m["rss_growth_after_5min_mb"] = round(rss[-1][1] - base[0], 1)
        c["memory_stable"] = m["rss_growth_after_5min_mb"] < 300
    else:
        c["memory_stable"] = False
        notes.append("no memory samples")
    crashes = glob.glob(os.path.join(a.out, "field-logs", "crash-*.txt"))
    m["crash_records_during_run"] = [os.path.basename(x) for x in crashes if "selftest" not in x]

    # ---- crash recorder (Linux): deliberate crash, record, next start reports it --------------------
    st = os.path.join(a.out, "field-crash-selftest.txt")
    txt = open(st, encoding="utf-8", errors="replace").read() if os.path.exists(st) else ""
    c["crash_record_linux"] = "SIGSEGV" in txt and "stack:" in txt and txt.count("\n") > 6
    nxt = os.path.join(a.out, "field-after-crash-app.log")
    nl = open(nxt, encoding="utf-8", errors="replace").read() if os.path.exists(nxt) else ""
    c["crash_reported_next_start"] = "MLCRASH previous run did not end normally" in nl and "crash-" in nl
    m["crash_record_head"] = txt.splitlines()[:6]

    res = {"case": "field", "checks": c, "metrics": m, "notes": notes}
    json.dump(res, open(os.path.join(a.out, "sitl-field.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0 if all(c.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
