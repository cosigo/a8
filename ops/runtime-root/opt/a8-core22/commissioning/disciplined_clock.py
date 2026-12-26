
"""Core22 disciplined commissioning clock.

No oscillator compensation, external time, or consumer authority.
"""
import hashlib
import json
import threading
from fractions import Fraction
from pathlib import Path
from urllib.request import urlopen

URL = "http://127.0.0.1:28789/health"
ANCHOR = Path(
    "/var/lib/a8-core22/commissioning-disciplined-anchor-v1.json"
)
ANCHOR_SHA = "52bbb92491422724a02c7935a28cb92c9be99ecf0bb5d4795e0500dc99762783"
DAY = 131072

_lock = threading.Lock()
_last = None
_hold = None

def frac(obj):
    return Fraction(
        int(obj["numerator"]),
        int(obj["denominator"])
    )

def exact(x):
    x = Fraction(x)
    return {
        "numerator": str(x.numerator),
        "denominator": str(x.denominator)
    }

def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)

def validate_stream_source(s):
    d = s["disciplinedRaw"]
    c = s["carrierDiscipline"]

    require(s["STATUS"] == "ACTIVE",
            "PHYSICAL_SOURCE_HOLD")
    require(d["status"] == "ACTIVE_TRIAL",
            "DISCIPLINED_SOURCE_HOLD")
    require(c["status"] == "ACTIVE_TRIAL",
            "CARRIER_DISCIPLINE_HOLD")
    require(c["role"] == "OSCILLATOR_COMPENSATION_ONLY",
            "CARRIER_ROLE_MISMATCH")
    require(c["authority"] == "NONE",
            "CARRIER_AUTHORITY_MISMATCH")
    require(c["automaticReanchor"] is False,
            "AUTOMATIC_REANCHOR_NOT_ALLOWED")
    require(d["coordinate"] ==
            "A_B_OSCILLATOR_COMPENSATED_PHYSICAL_RAW",
            "COORDINATE_MISMATCH")

    epoch = int(s["SOURCE_EPOCH"])
    require(epoch == int(c["physicalSourceEpoch"]),
            "SOURCE_EPOCH_MISMATCH")

    physical = int(s["RAW_COUNT"])
    delta = physical - int(c["physicalAnchorRaw"])
    require(delta >= 0, "PHYSICAL_BEFORE_GEARBOX_ANCHOR")

    # Verify the existing gearbox arithmetic.
    # Do not apply its ratio again to the clock.
    observed = frac(d)
    expected = (
        frac(c["disciplinedAnchor"])
        + delta * frac(c["ratio"])
    )
    require(observed == expected,
            "GEARBOX_INTEGRITY_FAILURE")

    return {
        "epoch": epoch,
        "segment": int(c["segmentNumber"]),
        "sequence": int(s["REPORT_SEQUENCE"]),
        "physical": physical,
        "disciplined": observed,
        "ratio": frac(c["ratio"])
    }


def _carrier_receiver():

    from commissioning import carrier_stream

    return carrier_stream.shared(validate_stream_source)

def snapshot():

    return _carrier_receiver().get()

def stream_generation():

    return _carrier_receiver().generation()

def wait_for_stream_change(version,timeout=0.25):

    _carrier_receiver().wait_change(version,timeout)


def project(anchor, sample):
    require(sample["epoch"] == anchor["sourceEpoch"],
            "EPOCH_CHANGE_REQUIRES_REVIEW")
    require(sample["segment"] == anchor["segment"],
            "SEGMENT_CHANGE_REQUIRES_REVIEW")
    require(sample["ratio"] == frac(anchor["gearboxRatio"]),
            "GEARBOX_RATIO_CHANGED")

    delta = sample["disciplined"] - frac(
        anchor["disciplinedAnchor"]
    )
    require(delta >= 0, "DISCIPLINED_RAW_REGRESSION")

    total = (
        frac(anchor["civilStatesAnchor"])
        + delta * frac(anchor["statesPerDisciplinedRaw"])
    )

    whole = total.numerator // total.denominator
    day, phase = divmod(whole, DAY)
    sub = total - whole

    h, rem = divmod(phase, 4096)
    m, s = divmod(rem, 64)

    return {
        "dayCount": str(day),
        "dayPhase17": str(phase),
        "nativeTime": f"{h:02o}:{m:02o}:{s:02o}₈",
        "decimalTime": f"{h:02d}:{m:02d}:{s:02d}",
        "exactTotalStates": exact(total),
        "substateNumerator": str(sub.numerator),
        "substateDenominator": str(sub.denominator),
        "disciplinedRawExact": exact(sample["disciplined"]),
        "reportSequence": str(sample["sequence"]),
        "carrierSegment": sample["segment"]
    }

def status(checkpoint, intake_active):
    global _last, _hold

    out = {
        "schema": "A8-CORE22-COMMISSIONING-CLOCK-V1",
        "status": "HOLD",
        "qualification": "PROVISIONAL_NOT_QUALIFIED",
        "clockAuthority": "NONE",
        "consumerAuthority": "NONE",
        "ruler": "EUROPA",
        "rateDomain": "AB_DISCIPLINED_RAW",
        "additionalOscillatorCompensation": "1/1"
    }

    with _lock:
        try:
            require(intake_active and
                    checkpoint["status"] == "OBSERVING",
                    "CORE22_INTAKE_PAUSED")

            require(_hold is None, _hold or "")

            data = ANCHOR.read_bytes()
            require(hashlib.sha256(data).hexdigest()
                    == ANCHOR_SHA, "ANCHOR_SEAL_FAILURE")

            anchor = json.loads(data)
            sample = snapshot()
            result = project(anchor, sample)

            if _last is not None:
                if (sample["sequence"] < _last["sequence"]
                    or sample["physical"] < _last["physical"]
                    or sample["disciplined"] < _last["disciplined"]):
                    _hold = "CARRIER_REGRESSION_REQUIRES_REVIEW"
                    raise RuntimeError(_hold)

            _last = sample

            out.update(result)
            out.update({
                "status": "PROJECTING",
                "core22Raw": str(checkpoint["core22Raw"]),
                "provenance": "CORE21_ONE_TIME_COMMISSIONING_WITNESS"
            })

        except Exception as exc:
            out["reason"] = str(exc)

    return out
