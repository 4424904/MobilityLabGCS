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

    # ---- voice timing: mode change seen → announced (said / played) -----------------------------------
    lat = []
    lines = log.splitlines()
    for i, l in enumerate(lines):
        mm = re.match(r"\s*([0-9.]+) .*MLVOICE mode .+? -> .+? @ (\d+) (mode_\w+)", l)
        if not mm:
            continue
        t0, key = float(mm.group(1)), "%s@%s" % (mm.group(3), mm.group(2))
        for l2 in lines[i + 1:i + 400]:
            m2 = re.match(r"\s*([0-9.]+) .*MLVOICE (play|say|replace|stale|drop) (\S+)", l2)
            if m2 and m2.group(3).startswith(key):
                if m2.group(2) in ("play", "say"):
                    lat.append(round(float(m2.group(1)) - t0, 2))
                break
    m["voice_mode_latency_s"] = {"n": len(lat), "max": max(lat) if lat else None, "median": sorted(lat)[len(lat) // 2] if lat else None}
    m["voice_plays"] = len(re.findall(r"MLVOICE play ", log))
    m["voice_stale_dropped"] = len(re.findall(r"MLVOICE stale ", log))
    m["voice_replaced"] = len(re.findall(r"MLVOICE replace ", log))
    m["voice_interrupts"] = len(re.findall(r"MLVOICE interrupt", log))
    m["voice_errors"] = re.findall(r"MLVOICE error.*", log)[:5]
    c["voice_mode_prompt"] = bool(lat) and max(lat) < 6.5 and not m["voice_errors"]
    # the announcements must come from the voice pack through a real audio output (not the system TTS fallback)
    pk = re.search(r"MLVOICE pack (\S+) clips (\d+)", log)
    m["voice_pack"] = "%s (%s clips)" % (pk.group(1), pk.group(2)) if pk else None
    c["voice_pack_audio"] = bool(pk) and pk.group(1) != "system" and int(pk.group(2)) > 0 and m["voice_plays"] >= 10

    # ---- map follow (v1.3.2): first fix once per vehicle connection, GPS loss → untrusted → trusted ------
    m["map_first_fix"] = len(re.findall(r"MLMAP first fix", log))
    m["map_untrusted_nogps"] = len(re.findall(r"MLMAP position untrusted \(nogps\)", log))
    m["map_trusted"] = len(re.findall(r"MLMAP position trusted", log))
    m["map_first_fix_bad_coord"] = len(re.findall(r"MLMAP first fix \d+ (?:0\.0000|-0\.0000)\d* (?:0\.0000|-0\.0000)", log))
    c["map_first_fix"] = m["map_first_fix"] >= 1 and m["map_first_fix_bad_coord"] == 0
    # the GCS must have seen the GPS fix go (gps lock < 2); if the simulator did not drop the fix this is a
    # simulator limitation, recorded as such and not as a pass
    m["gcs_saw_gps_loss"] = bool(re.search(r"MLVOICE queue gps_bad", log)) or m["map_untrusted_nogps"] >= 1
    c["map_gps_loss_handled"] = m["map_untrusted_nogps"] >= 1 and m["map_trusted"] >= 2
    m["second_vehicle_connected"] = len(re.findall(r"MLVOICE queue connected@2", log))
    c["multi_vehicle_join_leave"] = m["second_vehicle_connected"] >= 1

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
