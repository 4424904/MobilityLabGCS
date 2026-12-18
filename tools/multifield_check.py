#!/usr/bin/env python3
"""Pass/fail of one ci_multifield.sh phase, from the GCS log only (what the GCS decided, said and showed).

    multifield_check.py <phase> <out-dir>
Prints one line per check (PASS / FAIL / INFO) and exits 1 when a check failed.
"""
import json
import re
import sys
from pathlib import Path

ph, out = sys.argv[1], Path(sys.argv[2])
log = (out / f"{ph}-app.log").read_text(errors="replace").splitlines()
fails = 0
checks = {}


def res(ok, text):
    global fails
    print(("PASS " if ok else "FAIL ") + text)
    checks[text[:60]] = bool(ok)
    if not ok:
        fails += 1


def idx(pattern, start=0):
    rx = re.compile(pattern)
    for i in range(start, len(log)):
        if rx.search(log[i]):
            return i
    return -1


def count(pattern, a=0, b=None):
    rx = re.compile(pattern)
    return sum(1 for line in log[a:b] if rx.search(line))


# voice: "MLVOICE queue <id>@<sysid>" = announced (not held back), "MLVOICE say|play <id>@<sysid>" = spoken
def queued(pid, s, a=0, b=None):
    return count(rf"MLVOICE queue {pid}@{s}\b", a, b)


def spoken(pid, s, a=0, b=None):
    return count(rf"MLVOICE (say|play) {pid}@{s}\b", a, b)


qml_err = [line for line in log if re.search(r"(TypeError|ReferenceError|qml:.*[Ee]rror|Unable to assign)", line) and "MobilityLab" in line]
for line in qml_err[:10]:
    print("     " + line.strip()[:220])

if ph == "field4":
    for s in (1, 2, 3, 4):
        res(queued("connected", s) >= 1, f"UAV {s} connected (its own link)")
    links = [line for line in log if "MLLINK links" in line]
    print("INFO links: " + (links[-1].split("MLLINK links", 1)[1].split(" - ")[0].strip() if links else "(none)"))
    res(count(r"MLDUP sysid") == 0, "no same-ID report for four different IDs")
    cut = idx(r"MLVOICE queue link_lost@1\b")
    res(cut > 0, "UAV 1 telemetry cut detected (link_lost@1)")
    end = cut if cut > 0 else None
    # UAV 2: from its transmitter's first ON (before that PX4 rightly reports the RC missing)
    on2 = idx(r"MLVOICE queue rc_back@2\b")
    res(on2 > 0, "UAV 2: RC present once its transmitter is on")
    a2 = on2 + 1 if on2 > 0 else 0
    n_lost, n_back = queued("rc_lost", 2, a2, end), queued("rc_back", 2, a2, end)
    res(n_lost == 3, f"UAV 2 transmitter OFF x3 -> RC-lost alert raised each time (got {n_lost})")
    res(spoken("rc_lost", 2, a2, end) == n_lost and n_lost > 0, f"... and each one spoken (spoken {spoken('rc_lost', 2, a2, end)})")
    res(n_back == 3, f"UAV 2 transmitter ON x3 -> RC-restored announced each time (got {n_back})")
    # UAV 1/3/4: PX4 reports "RC missing" until its transmitter stand-in starts (that alert is right); after their
    # RC came on, no RC alert while only UAV 2's transmitter switched
    on_at = {s: idx(rf"MLVOICE queue rc_back@{s}\b") for s in (1, 3, 4)}
    for s in (1, 3, 4):
        res(on_at[s] > 0, f"UAV {s}: RC reported present once its transmitter is on (rc_back@{s})")
    others = sum(queued("rc_lost", s, on_at[s], end) for s in (1, 3, 4) if on_at[s] > 0)
    res(others == 0, f"no RC alert for UAV 1/3/4 while UAV 2's transmitter switched (got {others})")
    res(count(r"MLVOICE queue link_lost@[234]\b", 0, end) == 0, "no telemetry alert for any vehicle while only RC switched")
    if cut > 0:
        back = idx(r"MLVOICE queue link_back@1\b", cut)
        res(back > 0, "UAV 1 telemetry restored announced (link_back@1)")
        b = back if back > 0 else None
        res(count(r"MLVOICE queue (link_lost|rc_lost)@[234]\b", cut, b) == 0, "UAV 1 telemetry cut: no alert for UAV 2/3/4")
        res(count(r"MLVOICE queue rc_lost@1\b", cut, b) == 0, "UAV 1 telemetry cut is not reported as an RC loss")
        rst = idx(r"MLVOICE queue link_lost@2\b", b or cut)
        res(rst > 0, "UAV 2 FC restart seen as UAV 2 telemetry loss")
        if rst > 0:
            res(count(r"MLVOICE queue (link_lost|rc_lost)@[134]\b", rst, idx(r"MLVOICE queue (link_back|connected)@2\b", rst)) == 0,
                "UAV 2 restart: no alert for UAV 1/3/4")
            res(idx(r"MLVOICE queue (link_back|connected)@2\b", rst) > 0, "UAV 2 back after its restart")
    # v1.3.16 guided transmitter check on UAV 4 (transmitter OFF 65-75 s by the stand-in)
    ck0, ck1 = idx(r"MLRCCHECK 4 off-request"), idx(r"MLRCCHECK 4 (pass|fail)")
    res(ck1 > 0 and "pass" in log[ck1], "transmitter check UAV 4: passed" + (f" ({log[ck1].split('MLRCCHECK', 1)[1].split(' - ')[0].strip()})" if ck1 > 0 else ""))
    for pid in ("rc_check_off", "rc_check_on", "rc_check_ok"):
        res(queued(pid, 4) >= 1, f"transmitter check voice {pid}@4")
    if ck0 > 0 and ck1 > 0:
        res(queued("rc_lost", 4, ck0, ck1) == 0, "no RC-lost alarm voice for UAV 4 during its own check")
    pl = [line for line in log if "MLPARAMS " in line]
    if pl:
        try:
            tab = json.loads(pl[-1].split("MLPARAMS ", 1)[1].split(" - ")[0].strip().rstrip("'\""))
            ids = next((r for r in tab["rows"] if r["name"] == "MAV_SYS_ID"), None)
            print("INFO parameter table: vehicles", [v["sysid"] for v in tab["vehicles"]], "diffCount", tab["diffCount"],
                  "MAV_SYS_ID", ids["values"] if ids else None)
            res(ids is not None and sorted(ids["values"]) == ["1", "2", "3", "4"] and not ids["differs"], "parameter table: four different vehicle IDs read from the FCs")
            res(tab["diffCount"] == 0, f"parameter table: identical SITL settings show no difference ({tab['diffCount']})")
        except Exception as e:  # noqa: BLE001
            res(False, f"parameter table JSON readable ({e})")
    else:
        res(False, "parameter table logged")
    sel = idx(r"MLTARGET 3\b")
    res(sel > 0, "operator moved the command target to UAV 3")
    kept = idx(r"MLLINK vehicle 4 removed")
    gone4 = idx(r"MLVOICE queue disconnected@4\b") if kept < 0 else kept
    res(gone4 > 0, "UAV 4 link closed (radio unplugged) -> UAV 4 removed")
    if gone4 > 0 and sel > 0:
        stop = idx(r"MLLINK command target 3 removed")
        # the target as it stands for the operator: QGC's own reset right after a removal ("(QGC after a removal)") is
        # what the GCS corrects, and the last one belongs to UAV 3's own removal (checked next)
        tg = [int(m.group(1)) for line in log[gone4:stop if stop > 0 else None] if "after a removal" not in line
              for m in [re.search(r"MLTARGET (\d+)", line)] if m]
        # no change at all also means it stayed (QGC does not always move the target on another vehicle's removal)
        res(not tg or tg[-1] == 3, f"command target stayed on UAV 3 after UAV 4 went away (target changes {tg})")
        res(idx(r"MLLINK vehicle 4 removed - command target kept on 3") > 0 or all(t == 3 for t in tg), "... restored by the GCS where QGC had moved it (or never moved)")
    lost_t = idx(r"MLLINK command target 3 removed")
    res(lost_t > 0, "UAV 3 (the target) removed -> target change detected")
    if lost_t > 0:
        res(idx(r"MLVOICE queue (target_changed@3|tgt3|alert:tgt3)", lost_t) > 0 or idx(r"MLVOICE queue alert:tgt3", lost_t) > 0, "target change announced by voice")
elif ph == "wifi2":
    def conninfo(sid, last=False):
        rows = [line for line in log if re.search(rf"MLCONNINFO {sid} ", line)]
        if not rows:
            return None
        txt = rows[-1 if last else 0].split(f"MLCONNINFO {sid} ", 1)[1]
        try:
            return json.JSONDecoder().raw_decode(txt)[0]
        except Exception as e:  # noqa: BLE001
            print("INFO conninfo parse:", e, txt[:120])
            return None
    # before any vehicle: another ground-control program + nothing on UDP
    c0 = conninfo(0)
    keys0 = [p["key"] for p in (c0 or {}).get("problems", [])]
    print("INFO problems before vehicles:", keys0)
    res(idx(r"MLCONNPROG .*QGroundControl") > 0, "another ground-control program found (QGroundControl)")
    res("otherGcs" in keys0, "... listed as a connection problem")
    res(idx(r"MLVOICE queue (other_gcs|alert:ogcs)") > 0, "... announced by voice")
    res("udpNoData" in keys0, "nothing on UDP 14550 -> 'no vehicle data over Wi-Fi/network' with the checks to do")
    # both vehicles on one UDP link, announced as Wi-Fi
    for sid in (1, 2):
        res(queued("conn_wifi", sid) >= 1, f"UAV {sid} connected -> 'connected over Wi-Fi' announced")
    res(count(r"MLDUP sysid") == 0, "no same-ID report (IDs 1 and 2)")
    v1, v2 = conninfo(1), conninfo(2)
    for sid, c, port in ((1, v1, 14599), (2, v2, 14599)):      # both behind the one bridge
        veh = (c or {}).get("vehicle", {})
        r = (veh.get("routes") or [{}])[0]
        print(f"INFO UAV {sid} route", {k: r.get(k) for k in ("kind", "addr", "link", "detail")}, "firmware", veh.get("firmware"))
        res(r.get("kind") == "wifi" and r.get("addr") == f"127.0.0.1:{port}", f"UAV {sid}: route Wi-Fi via the bridge 127.0.0.1:{port}")
        eq = {e["key"]: e for e in veh.get("equipment", [])}
        print(f"INFO UAV {sid} equipment", {k: (e["state"], e["detail"]) for k, e in eq.items()})
        res(eq.get("gyro", {}).get("state") == "ok" and eq.get("gps", {}).get("state") == "ok" and "3D" in eq.get("gps", {}).get("detail", ""),
            f"UAV {sid}: FC equipment read (gyro ok, GPS ok 3D)")
        res(eq.get("rc", {}).get("state") == "ok", f"UAV {sid}: RC receiver ok while its transmitter is on")
    if v1 and v2:
        l1 = v1["vehicle"]["routes"][0]["link"]; l2 = v2["vehicle"]["routes"][0]["link"]
        res(l1 == l2, f"both vehicles on the same link ({l1})")
        links = [l for l in v1.get("links", []) if l["name"] == l1]
        snd = links[0]["senders"] if links else []
        res(len(snd) == 1 and sorted(snd[0]["sysids"]) == [1, 2], f"that link: one sender carrying both vehicles {[(x['addr'], x['sysids']) for x in snd]}")
    # UAV 2 drops three times
    u = idx(r"MLCONNUNSTABLE 2 ")
    res(u > 0, "UAV 2 telemetry dropping again and again -> 'unstable' reported")
    res(u > 0 and (idx(r"MLVOICE queue (conn_unstable@2|alert:unst2)", u) > 0 or idx(r"MLVOICE queue (conn_unstable@2|alert:unst2)") > 0), "... announced once by voice")
    res(count(r"MLVOICE queue (conn_unstable@2|alert:unst2)") <= 1, f"... not repeated ({count(r'MLVOICE queue (conn_unstable@2|alert:unst2)')})")
    res(idx(r"MLCONNUNSTABLE 1 ") < 0, "UAV 1 not reported unstable")
    e2 = conninfo(2, last=True)
    if e2:
        print("INFO UAV 2 at the end: drops", e2["vehicle"].get("drops"), "problems", [p["key"] for p in e2.get("problems", [])])
        res(e2["vehicle"].get("drops", 0) >= 3, "UAV 2 drops counted (>= 3 in 2 min)")
        res("otherGcs" not in [p["key"] for p in e2.get("problems", [])], "QGroundControl closed -> problem cleared")
elif ph == "tpl2":
    rows = [line for line in log if "MLTPL t2_parallel " in line]
    pv = {}
    if rows:
        try:
            pv = json.JSONDecoder().raw_decode(rows[0].split("MLTPL t2_parallel ", 1)[1])[0]
        except Exception as e:  # noqa: BLE001
            print("INFO preview parse:", e)
    vs = pv.get("vehicles", [])
    print("INFO preview ok", pv.get("ok"), "errors", pv.get("errors"), "warnings", pv.get("warnings"),
          [(v["sysid"], v["alt"], v["lengthM"], v["seconds"]) for v in vs])
    res(pv.get("ok") is True and len(vs) == 2, "example mission 'side-by-side lines' (x0.5) for 2 vehicles: preview ok")
    res(sorted(v["alt"] for v in vs) == [10, 13], "each vehicle on its own altitude layer (10 m, 13 m)")
    res(any("가까워집니다" in w for w in pv.get("warnings", [])), "paths 7.5 m apart reported with their altitude separation")
    for sid in (1, 2):
        res(idx(rf"MLMISSION vehicle {sid} ok") > 0, f"UAV {sid}: mission sent and read back")
    res(idx(r"MLMISSION done t2_parallel ok") > 0, "all sent -> 'example mission ready'")
    res(idx(r"MLVOICE queue tpl_ready") > 0, "... announced by voice")
    st = idx(r"MLTPLSTART 1,2")
    res(st > 0, "mission started with the panel's start command")
    for sid in (1, 2):
        res(queued("takeoff", sid, st) >= 1, f"UAV {sid} took off")
        res(queued("landed", sid, st) >= 1, f"UAV {sid} landed where it took off (mission ends with a landing)")
    res(idx(r"MLASSIST status 1 .*배터리") > 0, "status read-out for UAV 1 (battery, altitude, satellites, position)")
    res(idx(r"MLVOICE queue status@1") > 0, "... spoken")
    res(idx(r"MLASSIST brief ") > 0 and idx(r"MLVOICE queue brief@0") > 0, "battery briefing spoken")
    pr = idx(r"MLASSIST prox 1 2 ")
    res(pr > 0, "flying side by side 7.5 m apart, 3 m in height -> spacing warning")
    res(idx(r"MLVOICE queue prox1-2@0", max(pr, 0)) > 0, "... spoken ('주의. 기체 간격 좁음 …')")
    print("INFO", [line.split(" - ")[0][-110:] for line in log if "MLASSIST" in line][:6])
elif ph == "form2":
    import math
    rows = [line for line in log if "MLTPL f2_square " in line]
    pv = {}
    if rows:
        try:
            pv = json.JSONDecoder().raw_decode(rows[0].split("MLTPL f2_square ", 1)[1])[0]
        except Exception as e:  # noqa: BLE001
            print("INFO preview parse:", e)
    print("INFO formation preview ok", pv.get("ok"), "formation s", pv.get("formationSeconds"), "warnings", pv.get("warnings"), "notes", pv.get("notes"))
    res(pv.get("ok") is True and pv.get("timed") is True, "formation example 'square' for 2 vehicles: preview ok, timed")
    for sid in (1, 2):
        res(idx(rf"MLMISSION vehicle {sid} ok") > 0, f"UAV {sid}: formation mission (with per-leg speeds) sent and read back")
    st = idx(r"MLTPLSTART 1,2")
    for sid in (1, 2):
        res(queued("takeoff", sid, st) >= 1 and queued("landed", sid, st) >= 1, f"UAV {sid} took off and landed")
    go = [line for line in log if "MLFORMATION go " in line and "refused" not in line]
    res(len(go) == 1, f"both waited at their start points and were released together ([편대 출발]) ({len(go)})")
    def tsec(line):
        mm = re.match(r"\s*([\d.]+)", line)
        return float(mm.group(1)) if mm else -1
    t_go = tsec(go[0]) if go else -1
    fs = float(pv.get("formationSeconds") or 0)
    pos = {}
    for line in log:
        mm = re.search(r"MLPOS (\d+) ([-\d.]+) ([-\d.]+) ([-\d.]+)", line)
        if mm:
            pos.setdefault(int(mm.group(1)), []).append((tsec(line), float(mm.group(2)), float(mm.group(3)), float(mm.group(4))))
    a, b = pos.get(1, []), pos.get(2, [])
    d = []
    for p1, p2 in zip(a, b):
        if t_go > 0 and t_go + 3 <= p1[0] <= t_go + fs - 2:
            dn = (p1[1] - p2[1]) * 111320
            de = (p1[2] - p2[2]) * 111320 * math.cos(math.radians(p1[1]))
            d.append(math.hypot(dn, de))
    print("INFO formation spacing after release", len(d), [round(x, 1) for x in d])
    inside = [x for x in d if 7 <= x <= 13]
    res(len(d) >= 30, f"positions sampled during the formation ({len(d)})")
    res(len(d) > 0 and len(inside) >= 0.8 * len(d), f"kept 10 m apart ±3 m ({len(inside)}/{len(d)} samples)")
    res(len(d) > 0 and min(d) >= 6, f"never closer than 6 m horizontally in formation (min {min(d) if d else 0:.1f} m)")
elif ph in ("dup2", "dupser", "dup1", "dupsync"):
    kind = "oneLink" if ph == "dup1" else "twoLinks"
    d = idx(r"MLDUP sysid 1 " + kind)
    res(d > 0, f"same ID 1 from two FCs reported ({kind})")
    if d > 0:
        print("INFO " + log[d].strip()[:200])
        res(idx(r"MLVOICE queue (dup_id|check_vehicle)@1\b", d) > 0 or idx(r"MLVOICE queue alert:dup1", d) > 0, "same-ID alert spoken for vehicle 1")
    any_d = [line for line in log if "MLDUP sysid" in line]
    res(all(("sysid 1 " in line) for line in any_d), "no same-ID report for another ID")

res(len(qml_err) == 0, f"no QML errors from MobilityLab files ({len(qml_err)})")
print(f"== {ph}: {'PASS' if fails == 0 else str(fails) + ' FAIL'}")
(out / f"sitl-multi-{ph}.json").write_text(json.dumps({"case": f"multi-{ph}", "ok": fails == 0, "checks": checks, "metrics": {}}, ensure_ascii=False))
sys.exit(1 if fails else 0)
