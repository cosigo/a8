#!/usr/bin/env python3
"""A8 CE Epoch-9 A/B operating contract candidate: strictly read-only.

No network requests except loopback GET. No writes to system state, no POST,
no restarts, no clock/rate/epoch/calendar operations. This does not grant
stage, review, seal, commit, or rollback authority.
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

SCHEMA = "A8-CE-AB-EPOCH9-OPERATING-CANDIDATE-V1"
EPOCH = "9"
BASE = "http://127.0.0.1:"
FEEDER_ACTUATION = Path("/etc/a8-core20/ab-feeder-actuation.json")
SAFETY_FLAGS = (
    "usesUTC", "usesHostTimeForPace", "writesArduino",
    "writesCore20", "writesReporter", "changesSourceEpoch",
)


def fetch_json(port, path):
    url = f"{BASE}{port}{path}"
    try:
        with urlopen(url, timeout=4) as response:
            if response.status != 200:
                return None, f"HTTP {response.status}"
            item = json.load(response)
        return item if isinstance(item, dict) else None, None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def read_actuation():
    try:
        with FEEDER_ACTUATION.open("r", encoding="utf-8") as f:
            x = json.load(f)
        return x if isinstance(x, dict) else None, None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def decimal_integer(value):
    if isinstance(value, bool) or value is None:
        return None
    s = str(value)
    if not s.isdigit():
        return None
    return int(s)


def get_path(d, *path):
    for key in path:
        if not isinstance(d, dict):
            return None
        d = d.get(key)
    return d


def snapshot():
    gearbox, ge = fetch_json(28789, "/health")
    cache, ce = fetch_json(28790, "/snapshot")
    clock_json, ke = fetch_json(18020, "/api/core20/clock")
    feeder, fe = read_actuation()
    return {
        "gearbox": gearbox, "cache": cache,
        "clock": get_path(clock_json, "clock"), "feeder": feeder,
        "readErrors": {
            k: v for k, v in (
                ("gearbox", ge), ("cache", ce),
                ("clock", ke), ("feeder", fe),
            ) if v is not None
        },
    }


def assess(first, second):
    checks = {}
    def ck(name, value):
        checks[name] = bool(value)

    g1, g2 = first["gearbox"] or {}, second["gearbox"] or {}
    s1, s2 = g1.get("source") or {}, g2.get("source") or {}
    car1, car2 = s1.get("carrierDiscipline") or {}, s2.get("carrierDiscipline") or {}
    disc1, disc2 = s1.get("disciplinedRaw") or {}, s2.get("disciplinedRaw") or {}
    c1, c2 = first["cache"] or {}, second["cache"] or {}
    k1, k2 = first["clock"] or {}, second["clock"] or {}
    f1, f2 = first["feeder"] or {}, second["feeder"] or {}

    ck("readableEvidence", not first["readErrors"] and not second["readErrors"]
       and all(isinstance(x, dict) and bool(x) for x in (g1,g2,c1,c2,k1,k2,f1,f2)))
    ck("gearboxReady", g1.get("status") == g2.get("status") == "READY")
    ck("liveSourceEpoch9", str(s1.get("SOURCE_EPOCH")) == str(s2.get("SOURCE_EPOCH")) == EPOCH)
    ck("liveSourceActive", s1.get("STATUS") == s2.get("STATUS") == "ACTIVE")
    ck("cacheEpoch9", str(c1.get("SOURCE_EPOCH")) == str(c2.get("SOURCE_EPOCH")) == EPOCH)
    ck("cacheActive", c1.get("STATUS") == c2.get("STATUS") == "ACTIVE")
    ck("core20ClockRunning", k1.get("status") == k2.get("status") == "CORE20_CLOCK_RUNNING")
    ck("core20AlignmentEpoch9",
       str(get_path(k1,"alignment","externalPhysicalSourceEpoch")) ==
       str(get_path(k2,"alignment","externalPhysicalSourceEpoch")) == EPOCH)
    ck("carrierSchema", car1.get("schema") == car2.get("schema") == "A8-AB-CARRIER-DISCIPLINE-V1")
    ck("carrierActiveTrial", car1.get("status") == car2.get("status") == "ACTIVE_TRIAL")
    ck("disciplinedRawActiveTrial", disc1.get("status") == disc2.get("status") == "ACTIVE_TRIAL")
    ck("carrierOscillatorOnly", car1.get("role") == car2.get("role") == "OSCILLATOR_COMPENSATION_ONLY")
    ck("carrierNoAuthority", car1.get("authority") == car2.get("authority") == "NONE")
    ck("carrierNoAutomaticReanchor", car1.get("automaticReanchor") is False and
       car2.get("automaticReanchor") is False)
    ck("carrierSafetyFlagsFalse", all(
       get_path(car,"safety", key) is False for car in (car1,car2) for key in SAFETY_FLAGS))

    seg1 = decimal_integer(car1.get("segmentNumber"))
    seg2 = decimal_integer(car2.get("segmentNumber"))
    ck("segmentValidAndStable", seg1 is not None and seg1 == seg2)
    for i,car in enumerate((car1,car2),1):
        ratio = car.get("ratio") or {}
        n = decimal_integer(ratio.get("numerator"))
        d = decimal_integer(ratio.get("denominator"))
        ck(f"carrierRatioValidSample{i}", n is not None and d is not None and n > 0 and d > 0)

    ck("feederSchema", f1.get("schema") == f2.get("schema") == "A8-AB-FEEDER-ACTUATION-V1")
    ck("feederActive", f1.get("status") == f2.get("status") == "ACTIVE")
    ck("feederEpoch9", str(f1.get("physicalSourceEpoch")) ==
       str(f2.get("physicalSourceEpoch")) == EPOCH)
    ck("feederNoPhaseJump", f1.get("phaseJump") is False and f2.get("phaseJump") is False)
    ck("feederNoRawRewrite", f1.get("rawRewrite") is False and f2.get("rawRewrite") is False)

    def advanced(a,b):
        x,y = decimal_integer(a),decimal_integer(b)
        return x is not None and y is not None and y > x

    ck("gearboxSourceAdvancing", advanced(s1.get("RAW_COUNT"),s2.get("RAW_COUNT")))
    ck("cacheSourceAdvancing", advanced(c1.get("RAW_COUNT"),c2.get("RAW_COUNT")))
    ck("core20ClockRawAdvancing", advanced(k1.get("currentClockRawPulse"),k2.get("currentClockRawPulse")))
    p1 = decimal_integer(k1.get("dayPhase17"))
    p2 = decimal_integer(k2.get("dayPhase17"))
    d1 = decimal_integer(k1.get("dayCount"))
    d2 = decimal_integer(k2.get("dayCount"))
    ck("core20PhaseAdvancing", None not in (d1,d2,p1,p2) and
       (d2,p2) > (d1,p1) and 0 <= p1 < 131072 and 0 <= p2 < 131072)

    # Core20's clock RAW and the gearbox physical RAW occupy different domains.
    # Cache and direct source may carry a preserved offset; never force equality.
    evidence = {
       "sourceEpoch": s2.get("SOURCE_EPOCH"),
       "gearboxStatus": g2.get("status"),
       "gearboxSourceRawBefore": s1.get("RAW_COUNT"),
       "gearboxSourceRawAfter": s2.get("RAW_COUNT"),
       "cacheRawBefore": c1.get("RAW_COUNT"),
       "cacheRawAfter": c2.get("RAW_COUNT"),
       "carrierSegment": car2.get("segmentNumber"),
       "feederEpoch": f2.get("physicalSourceEpoch"),
       "core20AlignmentEpoch": get_path(k2,"alignment","externalPhysicalSourceEpoch"),
       "core20DayCount": k2.get("dayCount"),
       "core20DayPhase17": k2.get("dayPhase17"),
       "core20ClockRawBefore": k1.get("currentClockRawPulse"),
       "core20ClockRawAfter": k2.get("currentClockRawPulse"),
    }
    return checks,evidence


def main():
    first = snapshot()
    time.sleep(8)
    second = snapshot()
    checks,evidence = assess(first,second)
    passed = all(checks.values())
    result = {
      "schema": SCHEMA,
      "status": "OBSERVATION_PASS" if passed else "OBSERVATION_HOLD",
      "observedAtUtcEvidenceOnly": datetime.now(timezone.utc).isoformat(),
      "historicalReference": {
        "epoch": "8",
        "role": "SEALED_REFERENCE_ONLY",
        "note": "Existing CE Epoch-8 control checks remain unchanged",
      },
      "operatingEpoch": EPOCH,
      "checks": checks,
      "evidence": evidence,
      "readErrors": {
        "sample1": first["readErrors"],
        "sample2": second["readErrors"],
      },
      "controlPolicy": {
        "candidateOnly": True,
        "ceCanonical": True,
        "stageEnabled": False,
        "reviewEnabled": False,
        "sealEnabled": False,
        "commitEnabled": False,
        "rollbackAuthorized": False,
        "writesClock": False,
        "writesCalendar": False,
        "writesPhysicalRaw": False,
        "changesSourceEpoch": False,
        "reanchorsMoon": False,
      },
      "unresolvedOtherBanks": ["C/D", "JovianGovernor"],
    }
    print("===== A8 · CE EPOCH-9 SHADOW CONTRACT =====")
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'HOLD'} · {name}")
    print("===== EPOCH-9 CANDIDATE REPORT =====")
    print(json.dumps(result, indent=2, sort_keys=True))
    print("CE UNCHANGED · EPOCH-8 UNCHANGED · ALL CONTROLS DISABLED")
    return 0 if passed else 2


if __name__ == "__main__":
    sys.exit(main())
