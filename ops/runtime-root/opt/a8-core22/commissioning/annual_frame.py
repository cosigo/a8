
"""Core22 provisional annual model. No external runtime feed."""
import json
import hashlib
from pathlib import Path
from bisect import bisect_right
from functools import lru_cache
from commissioning import disciplined_clock as dc

ANCHOR = Path("/var/lib/a8-core22/annual-coordinate-anchor-v1.json")
MODEL = Path("/opt/a8-core22/models/annual-coordinate-v1.json")
ANCHOR_SHA = "6e88ee59edc7fcc3fc9d4b11443fd8a6f404edf25f03e5ca9a44cc7ce07defa6"
MODEL_SHA = "a7789e9ec6c4364f9e6be7984e5907a72ef63fb3ab18e1112d1027a37b88e91f"

@lru_cache(maxsize=1)
def coordinates():
    raw = MODEL.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MODEL_SHA:
        raise RuntimeError("ANNUAL_MODEL_SEAL_FAILURE")
    m = json.loads(raw)
    x = [dc.frac(p["progress512"]) for p in m["samples"]]
    y = [dc.frac(p["annualAdvance512"]) for p in m["samples"]]
    if not (x[0] == y[0] == 0 and x[-1] == y[-1] == 512):
        raise RuntimeError("ANNUAL_CLOSURE_FAILURE")
    if any(b <= a for a,b in zip(x,x[1:])):
        raise RuntimeError("ANNUAL_PROGRESS_ORDER_FAILURE")
    if any(b <= a for a,b in zip(y,y[1:])):
        raise RuntimeError("ANNUAL_ANGLE_ORDER_FAILURE")
    return x,y

def evaluate(a,d):
    delta = d-dc.frac(a["disciplinedRawAnchor"])

    if delta < 0:
        raise RuntimeError("RAW_BEFORE_ANNUAL_ANCHOR")

    period = dc.frac(a["annualRecurrenceDisciplinedRaw"])
    progress = (dc.frac(a["progress512Anchor"])+delta*512/period)%512

    xs,ys = coordinates()
    i = bisect_right(xs,progress)-1

    advance = ys[i]+(
        (progress-xs[i])*(ys[i+1]-ys[i])
        /(xs[i+1]-xs[i])
    )

    angle = (384+advance)%512

    return {
        "status": "PROJECTING",
        "natureAnnualAngle512Exact": dc.exact(angle),
        "natureAnnualAngle512Continuous": float(angle),
        "natureAnnualAngleOctal": f"{int(angle):03o}₈",
        "uniformProgress512Exact": dc.exact(progress),
        "annualRecurrenceDisciplinedRaw": dc.exact(period)
    }

def status(cc):
    out = {
        "schema": "A8-CORE22-ANNUAL-FRAME-V1",
        "status": "HOLD",
        "absoluteSolPhaseQualified": False,
        "productionAuthority": "NONE",
        "automaticRetune": False,
        "usesExternalRuntimeFeed": False
    }
    try:
        if cc["status"] != "PROJECTING":
            raise RuntimeError("CARRIER_HOLD")

        raw = ANCHOR.read_bytes()
        if hashlib.sha256(raw).hexdigest() != ANCHOR_SHA:
            raise RuntimeError("ANNUAL_ANCHOR_SEAL_FAILURE")

        a = json.loads(raw)

        if cc["carrierSegment"] != a["carrierSegment"]:
            raise RuntimeError("CARRIER_SEGMENT_CHANGED")

        if a["rateReferenceSHA256"] != dc.ANCHOR_SHA:
            raise RuntimeError("RATE_REFERENCE_CHANGED")

        out.update(evaluate(a,dc.frac(cc["disciplinedRawExact"])))
        out["reportSequence"] = cc["reportSequence"]

    except Exception as exc:
        out["reason"] = str(exc)

    return out
