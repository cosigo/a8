#!/usr/bin/env python3

import os
import json
import hmac
from fractions import Fraction
from datetime import datetime, timezone
from collections import deque
from threading import Condition
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ganymede
import civil
import jovian_family

HOST = "127.0.0.1"
PORT = 18032

STATE = "/var/lib/a8-core21/latest-cd.json"
GANYMEDE_STATE = "/var/lib/a8-core21/ganymede-natural.json"
JOVIAN_FAMILY_STATE = "/var/lib/a8-core21/jovian-family.json"

GANYMEDE = ganymede.load_natural(GANYMEDE_STATE)
JOVIAN_FAMILY = jovian_family.load(JOVIAN_FAMILY_STATE)
CIVIL_HANDOFF = civil.load_handoff()
TOKEN = os.environ["A8_CORE21_TOKEN"].strip()

latest = None

try:
    with open(STATE, "r", encoding="utf-8") as f:
        latest = json.load(f)
except FileNotFoundError:
    pass



EDGE_STREAM_SCHEMA = "A8-CORE21-CLOCK-EDGE-STREAM-V1"
EDGE_SCHEMA = "A8-CORE21-CLOCK-EDGE-V1"

edge_condition = Condition()
edge_sequence = 0
edge_last_total = None
edge_buffer = deque(maxlen=512)


def core21_civil_edge_candidate(state):
    c = civil.calculate(
        state,
        CIVIL_HANDOFF,
    )

    day = int(c["dayCount"])
    phase = int(c["dayPhase17"])

    total = (
        day
        * civil.STATES_PER_DAY
        + phase
    )

    return {
        "totalState": total,
        "dayCount": day,
        "dayPhase17": phase,
    }


def publish_core21_civil_edge(state):
    global edge_sequence
    global edge_last_total

    candidate = core21_civil_edge_candidate(
        state
    )

    total = candidate["totalState"]

    with edge_condition:
        if edge_last_total is None:
            edge_last_total = total
            return

        delta = total - edge_last_total

        if delta <= 0:
            return

        edge_sequence += 1

        event = {
            "schema":
                EDGE_SCHEMA,

            "sequence":
                edge_sequence,

            "runId":
                str(state["runId"]),

            "carrierSegment":
                int(
                    state[
                        "carrierDiscipline"
                    ][
                        "segmentNumber"
                    ]
                ),

            "deltaStates":
                str(delta),

            "totalState":
                str(total),

            "dayCount":
                str(
                    candidate[
                        "dayCount"
                    ]
                ),

            "dayPhase17":
                str(
                    candidate[
                        "dayPhase17"
                    ]
                ),

            "clockAuthority":
                "GANYMEDE",

            "naturalRecurrenceRaw":
                "18866420",

            "normalization":
                "NONE",

            "browserTimingAuthority":
                False,

            "usesHostTimeForPace":
                False,

            "usesUTCForPace":
                False,

            "definingPathTouched":
                False,
        }

        edge_last_total = total
        edge_buffer.append(event)
        edge_condition.notify_all()


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def save_state(obj):
    tmp = STATE + ".tmp"

    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())

    os.replace(tmp, STATE)

    fd = os.open(
        os.path.dirname(STATE),
        os.O_DIRECTORY
    )

    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verify_cd(p):
    if p.get("source") != "A8_GHOST":
        raise ValueError("SOURCE_NOT_A8_GHOST")

    run_id = str(p["run_id"])
    sequence = int(p["sequence"])
    raw = int(p["raw_count"])

    d = p["disciplined_raw"]
    c = p["carrier_discipline"]

    if c.get("schema") != "A8-GHOST-CARRIER-DISCIPLINE-V2":
        raise ValueError("CARRIER_SCHEMA_MISMATCH")

    if d.get("schema") != "A8-GHOST-DISCIPLINED-RAW-V2":
        raise ValueError("DISCIPLINED_SCHEMA_MISMATCH")

    if c.get("authority") != "NONE":
        raise ValueError("CARRIER_AUTHORITY_NOT_NONE")

    if str(c.get("runId")) != run_id:
        raise ValueError("RUN_ID_MISMATCH")

    p0 = int(c["physicalAnchorRaw"])

    if raw < p0:
        raise ValueError("PHYSICAL_RAW_REGRESSION")

    anchor = c["disciplinedAnchor"]

    d0_num = int(anchor["numerator"])
    d0_den = int(anchor["denominator"])

    if d0_den <= 0:
        raise ValueError("INVALID_DISCIPLINED_ANCHOR")

    ratio = c["ratio"]

    num = int(ratio["numerator"])
    den = int(ratio["denominator"])

    if num <= 0 or den <= 0:
        raise ValueError("INVALID_DISCIPLINE_RATIO")

    physical_delta = raw - p0

    expected = (
        Fraction(d0_num, d0_den)
        +
        Fraction(
            physical_delta * num,
            den
        )
    )

    supplied = Fraction(
        int(d["numerator"]),
        int(d["denominator"])
    )

    if supplied != expected:
        raise ValueError(
            "DISCIPLINED_COORDINATE_MISMATCH"
        )

    if int(d["physicalDelta"]) != physical_delta:
        raise ValueError("PHYSICAL_DELTA_MISMATCH")

    if int(d["floorRaw"]) != (
        expected.numerator //
        expected.denominator
    ):
        raise ValueError("FLOOR_RAW_MISMATCH")

    if int(d["remainder"]) != (
        expected.numerator %
        expected.denominator
    ):
        raise ValueError("REMAINDER_MISMATCH")

    if (
        str(c["ratio"]["numerator"]) != str(num)
        or
        str(c["ratio"]["denominator"]) != str(den)
    ):
        raise ValueError("RATIO_METADATA_MISMATCH")

    for key in (
        "writesArduino",
        "writesRecorder",
        "writesCore20",
        "writesJovianGovernor",
        "usesUTC",
        "usesHostTimeForPace",
    ):
        if c.get(key) is not False:
            raise ValueError(
                "FORBIDDEN_CARRIER_FLAG:" + key
            )

    return {
        "runId": run_id,
        "sequence": sequence,
        "physicalRaw": raw,
        "disciplinedRaw": {
            "numerator":
                str(expected.numerator),
            "denominator":
                str(expected.denominator),
            "floorRaw":
                str(
                    expected.numerator //
                    expected.denominator
                )
        },
        "carrierDiscipline": c
    }


def authorized(req):
    got = req.headers.get(
        "Authorization",
        ""
    )

    expected = "Bearer " + TOKEN

    return hmac.compare_digest(
        got,
        expected
    )


class Handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        pass

    def send_json(self, code, obj):
        body = (
            json.dumps(
                obj,
                indent=2,
                sort_keys=True
            )
            + "\n"
        ).encode()

        self.send_response(code)
        self.send_header(
            "Content-Type",
            "application/json"
        )
        self.send_header(
            "Cache-Control",
            "no-store"
        )
        self.send_header(
            "Content-Length",
            str(len(body))
        )
        self.end_headers()
        self.wfile.write(body)

    def send_edge_stream(self):
        global edge_sequence

        with edge_condition:
            cursor = edge_sequence

        self.send_response(200)

        self.send_header(
            "Content-Type",
            "text/event-stream"
        )

        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.send_header(
            "Connection",
            "keep-alive"
        )

        self.send_header(
            "X-Accel-Buffering",
            "no"
        )

        self.end_headers()

        ready = {
            "schema":
                EDGE_STREAM_SCHEMA,

            "authority":
                "CORE21_GANYMEDE_DAY_PHASE17",

            "browserTimingAuthority":
                False,

            "usesHostTimeForPace":
                False,

            "usesUTCForPace":
                False,
        }

        try:
            self.wfile.write(
                (
                    "event: ready\n"
                    "data: "
                    + json.dumps(
                        ready,
                        separators=(",", ":")
                    )
                    + "\n\n"
                ).encode()
            )

            self.wfile.flush()

            while True:
                with edge_condition:
                    edge_condition.wait(
                        timeout=15.0
                    )

                    pending = [
                        e
                        for e in edge_buffer
                        if e["sequence"] > cursor
                    ]

                if not pending:
                    self.wfile.write(
                        b": keepalive\n\n"
                    )
                    self.wfile.flush()
                    continue

                for event in pending:
                    self.wfile.write(
                        (
                            "event: a8-edge\n"
                            "data: "
                            + json.dumps(
                                event,
                                separators=(",", ":")
                            )
                            + "\n\n"
                        ).encode()
                    )

                    self.wfile.flush()

                    cursor = event[
                        "sequence"
                    ]

        except (
            BrokenPipeError,
            ConnectionResetError,
            OSError,
        ):
            return


    def instrument_calibration(self):
        """Report calibration evidence only; never modify running coordinates."""
        import hashlib as _hashlib
        import json as _json
        from pathlib import Path as _Path

        files = {
            'contract': (
                '/etc/a8-core21/instrument-calibration-contract-v1.json',
                'a00c57333f72597cf7bd442f3d9dcb2bea5d62d481a4e4eba67c15758452b779'),
            'standard': (
                '/opt/a8-core-template/reference/natural-instrument-calibration-standard-v1.json',
                '2531b631e91f729b2465801d597141e8b2e20b156971b96baba765800afd9d54'),
            'handoff': (
                '/var/lib/a8-core21/jovian-sky-handoff.json',
                '7a53d3efd8bed626e458ced92495d6b85e08aeeb7b52223e8cade4e2de01e15f'),
            'evaluator': (
                '/opt/a8-core21/jovian_sky.py',
                '1675ffa827c39c8d63ee2c59fe4356218438b04aa0420538a66d0456b699c7d0'),
            'model': (
                '/var/lib/a8-core21/jovian-sky/a8-moons-continuous-v2.json',
                '23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6'),
        }
        report = {
            'schema': 'A8-CORE21-INSTRUMENT-CALIBRATION-STATUS-V1',
            'core': 'CORE21',
            'naturalRuler': 'GANYMEDE',
            'role': 'READ_ONLY_INTEGRITY_WITNESS',
            'integrity': 'UNVERIFIED',
            'absoluteAstronomicalQualification': 'NOT_ESTABLISHED_BY_THIS_CHECK',
            'changesCalibration': False,
            'changesClock': False,
            'changesCarrier': False,
            'automaticRetune': False,
        }
        try:
            observed = {}
            for label, (path, expected) in files.items():
                actual = _hashlib.sha256(_Path(path).read_bytes()).hexdigest()
                observed[label] = 'VERIFIED' if actual == expected else 'MISMATCH'
            report['fileIntegrity'] = observed
            if any(v != 'VERIFIED' for v in observed.values()):
                report['integrity'] = 'FAILED'
                return report
            contract = _json.loads(_Path(files['contract'][0]).read_text())
            guards = (
                contract.get('schema') == 'A8-CORE21-INSTRUMENT-CALIBRATION-CONTRACT-V1',
                contract.get('core') == 'CORE21',
                contract.get('selectedJovianRuler') == 'GANYMEDE',
                contract.get('standardSHA256') == files['standard'][1],
                contract.get('fourMoonModelSHA256') == files['model'][1],
                contract.get('positionEvaluatorSHA256') == files['evaluator'][1],
                contract.get('existingHandoff', {}).get('sha256') == files['handoff'][1],
                contract.get('physicalToNaturalMapping', {}).get('source') == 'EXISTING_CORE21_HANDOFF',
                contract.get('physicalToNaturalMapping', {}).get('automaticRetune') is False,
                contract.get('physicalToNaturalMapping', {}).get('reuseCore20Calibration') is False,
                contract.get('physicalToNaturalMapping', {}).get('newOriginRaw') is None,
                contract.get('operatorApprovedCalibrationChange') is False,
                all(contract.get(k) is False for k in (
                    'modifiesCarrier', 'modifiesClock', 'modifiesHandoff',
                    'modifiesPhase', 'modifiesRate')),
            )
            if not all(guards):
                report['integrity'] = 'FAILED_CONTRACT_SEMANTICS'
                return report
            report['integrity'] = 'VERIFIED'
            report['mappingReference'] = 'EXISTING_CORE21_HANDOFF'
            report['recordQualification'] = contract.get('qualification')
            report['standardizedRecordStatus'] = contract.get('standardizedRecordStatus')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report['integrity'] = 'UNAVAILABLE'
            report['errorType'] = type(exc).__name__
        return report

    def do_GET(self):
        global latest

        if self.path == "/api/core21/edges":
            self.send_edge_stream()
            return

        if self.path != "/api/core21/status":
            self.send_error(404)
            return

        if latest is None:
            self.send_json(200, {
                "schema":
                    "A8-CORE21-STATUS-V1",
                "status":
                    "WAITING_FOR_C_D",
                "authority":
                    "GANYMEDE",
                "core21Role":
                    "GANYMEDE_CIVIL_CLOCK",
                "ganymede":
                    ganymede.status(GANYMEDE),
                "instrumentCalibration":
                    self.instrument_calibration(),
                "writesCore20":
                    False
            })
            return

        out = dict(latest)
        out["ganymede"] = ganymede.status(
            GANYMEDE,
            out.get("disciplinedRaw")
        )
        out["ganymede"]["authorityGateRole"] = (
            "DIAGNOSTIC_ONLY_NOT_AUTHORITY_GATE"
        )
        out["naturalAuthority"] = {
            "body": "GANYMEDE",
            "recurrenceRaw": "18866420",
            "normalization": "NONE",
        }
        out["jovianFamily"] = jovian_family.status(
            JOVIAN_FAMILY,
            out.get("disciplinedRaw")
        )
        out["civilClock"] = civil.calculate(
            out,
            CIVIL_HANDOFF,
        )
        out["status"] = (
            "CORE21_GANYMEDE_CLOCK_RUNNING"
        )
        out["authority"] = "GANYMEDE"
        out["core21Role"] = (
            "GANYMEDE_CIVIL_CLOCK"
        )
        out["instrumentCalibration"] = self.instrument_calibration()
        self.send_json(200, out)

    def do_POST(self):
        global latest

        if self.path != "/api/core21/cd/ingest":
            self.send_error(404)
            return

        if not authorized(self):
            self.send_json(401, {
                "ok": False,
                "error": "UNAUTHORIZED"
            })
            return

        try:
            n = int(
                self.headers.get(
                    "Content-Length",
                    "0"
                )
            )

            if n <= 0 or n > 65536:
                raise ValueError(
                    "INVALID_BODY_LENGTH"
                )

            payload = json.loads(
                self.rfile.read(n)
            )

            verified = verify_cd(payload)

            if latest is not None:
                old_run = latest.get("runId")
                old_seq = int(
                    latest.get(
                        "sequence",
                        -1
                    )
                )

                if verified["runId"] != old_run:
                    self.send_json(409, {
                        "ok": False,
                        "error":
                            "NEW_C_D_RUN_REQUIRES_CORE21_HANDOFF",
                        "currentRunId":
                            old_run,
                        "incomingRunId":
                            verified["runId"]
                    })
                    return

                if verified["sequence"] <= old_seq:
                    self.send_json(200, {
                        "ok": True,
                        "accepted": False,
                        "reason":
                            "DUPLICATE_OR_OLD",
                        "sequence":
                            verified["sequence"]
                    })
                    return

            latest = {
                "schema":
                    "A8-CORE21-STATUS-V1",

                "status":
                    "CORE21_GANYMEDE_CLOCK_RUNNING",

                "authority":
                    "GANYMEDE",

                "core21Role":
                    "GANYMEDE_CIVIL_CLOCK",

                "runId":
                    verified["runId"],

                "sequence":
                    verified["sequence"],

                "physicalRaw":
                    verified["physicalRaw"],

                "disciplinedRaw":
                    verified["disciplinedRaw"],

                "carrierDiscipline":
                    verified["carrierDiscipline"],

                "ganymede":
                    ganymede.status(
                        GANYMEDE,
                        verified["disciplinedRaw"]
                    ),

                "safety": {
                    "writesCore20": False,
                    "writesArduino": False,
                    "usesUTCForPace": False,
                    "usesHostTimeForPace": False
                },

                "receiptUtcEvidenceOnly":
                    now_utc()
            }

            latest["naturalAuthority"] = {
                "body": "GANYMEDE",
                "recurrenceRaw": "18866420",
                "normalization": "NONE",
            }

            latest["ganymede"][
                "authorityGateRole"
            ] = (
                "DIAGNOSTIC_ONLY_NOT_AUTHORITY_GATE"
            )

            latest["jovianFamily"] = jovian_family.status(
                JOVIAN_FAMILY,
                latest.get("disciplinedRaw")
            )
            latest["civilClock"] = civil.calculate(
                latest,
                CIVIL_HANDOFF,
            )

            save_state(latest)

            try:
                publish_core21_civil_edge(latest)
            except Exception as edge_error:
                print(
                    "CORE21 EDGE PUBLISHER ERROR · "
                    + repr(edge_error),
                    flush=True,
                )

            self.send_json(200, {
                "ok": True,
                "accepted": True,
                "runId":
                    latest["runId"],
                "sequence":
                    latest["sequence"],
                "physicalRaw":
                    latest["physicalRaw"],
                "disciplineVerified":
                    True,
                "naturalAuthority":
                    "GANYMEDE",
                "core21ClockRunning":
                    True
            })

        except Exception as exc:
            self.send_json(400, {
                "ok": False,
                "error": str(exc)
            })


server = ThreadingHTTPServer(
    (HOST, PORT),
    Handler
)

print(
    f"A8 CORE21 INTAKE · {HOST}:{PORT}",
    flush=True
)

server.serve_forever()
