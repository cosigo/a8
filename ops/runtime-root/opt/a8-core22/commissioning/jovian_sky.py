
"""Core22 read-only Jovian coordinate projection."""
import json
import hashlib
from pathlib import Path
from fractions import Fraction
from functools import lru_cache

import four_moon
from commissioning import disciplined_clock as dc

ANCHOR = Path("/var/lib/a8-core22/jovian-coordinate-anchor-v1.json")
ANCHOR_SHA = "4c19ea4d9764cb0789e9ec60f3e8bbce1f53dfff12c4e94e579ea434e6307d82"

@lru_cache(maxsize=1)
def model():
    return four_moon.load()

def calculate(a, cc):
    if cc["carrierSegment"] != a["carrierSegment"]:
        raise RuntimeError("CARRIER_SEGMENT_CHANGED")
    if a["clockAnchorSha256"] != dc.ANCHOR_SHA:
        raise RuntimeError("CLOCK_ANCHOR_CHANGED")
    if a["modelSha256"] != four_moon.MODEL_SHA:
        raise RuntimeError("MODEL_SEAL_CHANGED")

    d = dc.frac(cc["disciplinedRawExact"])
    delta = d - dc.frac(a["disciplinedRawAnchor"])

    if delta < 0:
        raise RuntimeError("RAW_BEFORE_COORDINATE_ANCHOR")

    m = dc.frac(a["modelRawAnchor"]) + delta

    lanes = {}
    for name in four_moon.MOONS:
        p = four_moon.evaluate(
            name, model()["bodies"][name], m
        )
        p["xA8"] = format(float(Fraction(p["xExact"])), ".6f")
        p["yA8"] = format(float(Fraction(p["yExact"])), ".6f")
        lanes[name] = p

    return {
        "status": "PROJECTING",
        "modelRawExact": dc.exact(m),
        "modelRawDecimal": format(float(m), ".6f"),
        "modelSha256": a["modelSha256"],
        "scale": "1/1",
        "reportSequence": cc["reportSequence"],
        "lanes": lanes
    }

def status(cc):
    out = {
        "schema": "A8-CORE22-JOVIAN-SKY-V1",
        "status": "HOLD",
        "naturalAuthority": "EUROPA",
        "absoluteMoonPhaseQualified": False,
        "productionAuthority": "NONE",
        "automaticReanchor": False
    }
    try:
        if cc["status"] != "PROJECTING":
            raise RuntimeError("DISCIPLINED_PROGRESSION_HOLD")

        data = ANCHOR.read_bytes()
        if hashlib.sha256(data).hexdigest() != ANCHOR_SHA:
            raise RuntimeError("COORDINATE_ANCHOR_SEAL_FAILURE")

        out.update(calculate(json.loads(data), cc))
    except Exception as exc:
        out["reason"] = str(exc)
    return out
