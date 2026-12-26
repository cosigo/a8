#!/usr/bin/env python3
"""Core22 status: local read-only observation, no controls."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import hashlib, json, subprocess, importlib.util
from fractions import Fraction

ROOT = Path("/var/lib/a8-core22")
BIRTH = ROOT / "physical-birth-v1.json"
CHECKPOINT = ROOT / "intake-checkpoint-v1.json"
EXPECTED = "2a1fc90d21c7d377e1fb015f3b57628a250a8d6db024ea513ed9f4ba39d5cd34"


WHEEL = Path("/etc/a8-core22/natural-wheel-v2.json")
WHEEL_SHA = "2b74546110057aff1034ec3d80dec73acb694d983ae5fc9eb26cfb7f70b4bd9a"
MODEL = Path("/opt/a8-core22/models/a8-moons-continuous-20261220-v2.json")
MODEL_SHA = "23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6"

def six_reference_status():
    if hashlib.sha256(WHEEL.read_bytes()).hexdigest() != WHEEL_SHA:
        raise RuntimeError("SIX_REFERENCE_WHEEL_INTEGRITY_FAILURE")
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA:
        raise RuntimeError("FOUR_MOON_MODEL_INTEGRITY_FAILURE")

    registry = json.loads(WHEEL.read_text())
    sources = registry["naturalReferences"]
    names = ("IO", "EUROPA", "GANYMEDE", "CALLISTO",
             "SOL", "MINTAKA")

    if set(sources) != set(names):
        raise RuntimeError("SIX_REFERENCE_SET_FAILURE")
    if registry["selection"]["initialJovianRuler"] != "EUROPA":
        raise RuntimeError("INITIAL_RULER_INTEGRITY_FAILURE")

    return {
        "schema": "A8-CORE22-SIX-REFERENCE-STATUS-V1",
        "wheelIntegrity": "VERIFIED",
        "modelIntegrity": "VERIFIED",
        "wheelSha256": WHEEL_SHA,
        "modelSha256": MODEL_SHA,
        "selectedJovianRuler": "EUROPA",
        "selectionControl": "LOCKED",
        "referenceStates": {
            name: {
                "category": sources[name]["category"],
                "role": sources[name]["role"],
                "registryStatus": "SEALED",
                "liveQualification": (
                    "EXACT_COORDINATE_MATH_QUALIFIED_"
                    "LIVE_CORE22_MAPPING_PENDING"
                    if name in ("IO", "EUROPA", "GANYMEDE", "CALLISTO")
                    else "EXISTING_REFERENCE_ENGINE_NOT_YET_PORTED"
                )
            }
            for name in names
        },
        "sunReturn": "NOT_YET_QUALIFIED_ON_CORE22",
        "mintakaRotation": "NOT_YET_QUALIFIED_ON_CORE22",
        "shipSlipRole": "DOWNSTREAM_DIAGNOSTIC_NOT_AUTHORITY",
        "annualFrameRole": "INDEPENDENT_REFERENCE",
        "naturalCoordinateCarrierSeam": "NOT_SEALED",
        "nativeClock": "NOT_INITIALIZED",
        "productionAuthority": "NONE"
    }


# Read-only commissioning projection; never production clock authority.
COMMISSIONING_ROOT = Path("/opt/a8-core22/commissioning")
COMMISSIONING_HASHES = {
    "core22_europa_forward_v1.py": "0f50ccce80c811d12e2747881771a12351e9ddd41f812f75f444db8ede49cc32",
    "core22_europa_provisional_rate_v1.json": "6c006d8d3af0e3a4370c763e45c2eff80ce2d4b1ab4eb3f36a14ea82b3469752",
    "core22-europa-phase-candidate-v1.json": "ad88871efb61a50efabf91c79bfeaa48d514143becaa6c5760c7c3773a0aa56d",
}

def commissioning_clock(checkpoint, intake_active):
    base = {
        "schema": "A8-CORE22-COMMISSIONING-CLOCK-V1",
        "status": "HOLD",
        "qualification": "PROVISIONAL_NOT_QUALIFIED",
        "clockAuthority": "NONE",
        "consumerAuthority": "NONE",
        "ruler": "EUROPA",
        "nativeTime": None,
        "dayCount": None,
        "dayPhase17": None,
    }
    try:
        if (not intake_active or checkpoint.get("status") != "OBSERVING"
                or int(checkpoint["sourceEpoch"]) != 9):
            raise ValueError("INTAKE_OR_SOURCE_EPOCH_HOLD")
        for name, expected in COMMISSIONING_HASHES.items():
            p = COMMISSIONING_ROOT / name
            if hashlib.sha256(p.read_bytes()).hexdigest() != expected:
                raise ValueError("COMMISSIONING_FILE_INTEGRITY_FAILURE:" + name)
        rate = json.loads((COMMISSIONING_ROOT /
            "core22_europa_provisional_rate_v1.json").read_text())
        anchor = json.loads((COMMISSIONING_ROOT /
            "core22-europa-phase-candidate-v1.json").read_text())
        if (rate["schema"] != "A8-CORE22-EUROPA-PROVISIONAL-RATE-V1"
                or anchor["schema"] != "A8-CORE22-EUROPA-GREENWICH-CANDIDATE-V1"
                or rate["naturalRuler"] != "EUROPA"
                or anchor["naturalRuler"] != "EUROPA"
                or str(anchor["naturalRecurrenceRaw"]) != "9344598"
                or str(rate["naturalRecurrenceRaw"]) != "9344598"
                or anchor["meridian"] != "EARTH_MERIDIAN_000"
                or anchor["automaticReanchor"] is not False
                or rate["productionEligible"] is not False
                or anchor["productionEligible"] is not False
                or rate["consumerAuthority"] != "NONE"
                or anchor["consumerAuthority"] != "NONE"
                or anchor["rate"]["sha256"] != COMMISSIONING_HASHES[
                    "core22_europa_provisional_rate_v1.json"]
                or anchor["forwardEngineSha256"] != COMMISSIONING_HASHES[
                    "core22_europa_forward_v1.py"]
                or rate["statesPerPhysicalEdge"]["numerator"] != anchor["rate"]["numerator"]
                or rate["statesPerPhysicalEdge"]["denominator"] != anchor["rate"]["denominator"]):
            raise ValueError("COMMISSIONING_PROVENANCE_MISMATCH")
        spec = importlib.util.spec_from_file_location(
            "a8_core22_commissioning_exact_forward",
            COMMISSIONING_ROOT / "core22_europa_forward_v1.py")
        engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine)
        fraction = Fraction(
            int(rate["statesPerPhysicalEdge"]["numerator"]),
            int(rate["statesPerPhysicalEdge"]["denominator"]))
        day, phase, sub = engine.project(anchor, int(checkpoint["core22Raw"]), fraction)
        base.update({
            "status": "PROJECTING",
            "nativeTime": engine.native(phase),
            "decimalTime": f"{phase // 4096:02d}:{(phase % 4096) // 64:02d}:{phase % 64:02d}",
            "dayCount": str(day),
            "dayPhase17": str(phase),
            "core22Raw": str(checkpoint["core22Raw"]),
            "substateNumerator": str(sub.numerator),
            "substateDenominator": str(sub.denominator),
            "provenance": "CORE21_ONE_TIME_PHASE_AND_CORE20_RATE_COMPARISON",
        })
    except Exception as exc:
        base["reason"] = str(exc)
    return base


def clock_snapshot():
    result = {
        "schema": "A8-CORE22-STATUS-V1",
        "core": "CORE22",
        "naturalAuthority": "EUROPA",
        "naturalRecurrenceRaw": "9344598",
        "clockStatus": "NOT_INITIALIZED",
        "dayCount": None,
        "dayPhase17": None,
        "annualFrameStatus": "REFERENCE_ONLY",
        "controls": "LOCKED",
        "consumerAuthority": "NONE"
    }

    if hashlib.sha256(BIRTH.read_bytes()).hexdigest() != EXPECTED:
        raise RuntimeError("BIRTH_INTEGRITY_FAILURE")

    b = json.loads(BIRTH.read_text())
    c = json.loads(CHECKPOINT.read_text())

    origin = b["physicalSource"]
    if (c.get("birthSha256") != EXPECTED
        or c.get("sourceEpoch") != origin["sourceEpoch"]
        or c.get("birthPhysicalRaw") != int(origin["birthPhysicalRaw"])
        or c.get("core22Raw") !=
            c.get("lastPhysicalRaw", -1) - int(origin["birthPhysicalRaw"])):
        raise RuntimeError("CHECKPOINT_INTEGRITY_FAILURE")

    proc = subprocess.run(
        ["systemctl", "is-active", "a8-core22-intake.service"],
        capture_output=True, text=True, timeout=3
    )
    active = proc.stdout.strip() == "active"

    result.update({
        "intakeServiceActive": active,
        "intakeStatus": c["status"],
        "physicalLineageSegment": c.get("carrierSegment"),
        "actualPhysicalRaw": str(c.get("lastActualPhysicalRaw","")),

        "physicalSourceEpoch": c["sourceEpoch"],
        "birthPhysicalRaw": str(origin["birthPhysicalRaw"]),
        "physicalRaw": str(c["lastPhysicalRaw"]),
        "core22Raw": str(c["core22Raw"]),
        "reportSequence": str(c["lastSequence"]),
        "continuity": (
            "OBSERVING" if active and c["status"] == "OBSERVING"
            else "NOT_OBSERVING"
        )
    })
    from commissioning import disciplined_clock
    result["commissioningClock"] = disciplined_clock.status(c, active)

    return result


def status():

    result = clock_snapshot()
    result["sixReferenceWheel"] = six_reference_status()

    from commissioning import jovian_sky
    result["jovianSky"] = jovian_sky.status(
        result["commissioningClock"]
    )
    if result["jovianSky"]["status"] == "PROJECTING":
        result["sixReferenceWheel"][
            "naturalCoordinateCarrierSeam"
        ] = "PROVISIONAL_ORIGIN_TRANSFER"
        for name in ("IO", "EUROPA", "GANYMEDE", "CALLISTO"):
            result["sixReferenceWheel"]["referenceStates"][name][
                "liveQualification"
            ] = "PROJECTING_ABSOLUTE_PHASE_UNQUALIFIED"

    from commissioning import annual_frame
    result["annualFrame"] = annual_frame.status(
        result["commissioningClock"]
    )
    if result["annualFrame"]["status"] == "PROJECTING":
        result["annualFrameStatus"] = "PROVISIONAL_PROJECTION"

    from commissioning import rotation_orbit
    result["solMintaka"] = rotation_orbit.status(
        result["commissioningClock"],
        result["annualFrame"]
    )

    from commissioning import calendar_engine
    result["calendar"] = calendar_engine.status(
        result["commissioningClock"]
    )
    import ce_register
    result["ceRecoveryReview"]=ce_register.status(result)
    return result

class Handler(BaseHTTPRequestHandler):
    def respond(self, code, obj):
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/core22/edges":
            from edge_stream import serve_edges
            return serve_edges(self, clock_snapshot)

        from consumer_api import ROUTES, dispatch

        if self.path != "/api/core22/status" and self.path not in ROUTES:
            return self.respond(404, {"error": "NOT_FOUND"})

        try:
            snapshot = status()

            if self.path == "/api/core22/status":
                return self.respond(200, snapshot)

            http_status, payload = dispatch(self.path, snapshot)
            return self.respond(http_status, payload)
        except Exception as e:
            self.respond(503, {
                "schema": "A8-CORE22-STATUS-V1",
                "core": "CORE22",
                "intakeStatus": "HOLD",
                "clockStatus": "NOT_INITIALIZED",
                "controls": "LOCKED",
                "error": str(e)
            })

    def do_POST(self):
        self.respond(405, {"error": "READ_ONLY"})

    def do_PUT(self):
        self.respond(405, {"error": "READ_ONLY"})

    def do_DELETE(self):
        self.respond(405, {"error": "READ_ONLY"})

    def log_message(self, *args):
        pass

ThreadingHTTPServer(("127.0.0.1", 18034), Handler).serve_forever()
