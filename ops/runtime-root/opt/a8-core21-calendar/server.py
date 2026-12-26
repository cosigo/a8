#!/usr/bin/env python3

import json
import os
import sys
import urllib.request

from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)

PORT = int(
    os.environ.get(
        "A8_CORE21_CALENDAR_PORT",
        "18033",
    )
)

CONTRACT_PATH = os.environ.get(
    "A8_CORE21_CALENDAR_CONTRACT",
    "/etc/a8-core21-calendar/calendar-v1.json",
)

CORE21_URL = (
    "http://127.0.0.1:18032"
    "/api/core21/status"
)


def read_json(path):
    with open(
        path,
        "r",
        encoding="utf-8",
    ) as f:
        return json.load(f)


def fetch_json(url):
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
        },
    )

    with urllib.request.urlopen(
        req,
        timeout=3,
    ) as r:
        return json.loads(
            r.read().decode("utf-8")
        )


def year_length(cycle):
    return 366 if cycle == 3 else 365


def advance_calendar(
    anchor_day,
    anchor_cycle,
    delta,
):
    if delta < 0:
        raise RuntimeError(
            "CORE21_DAYCOUNT_REGRESSED_BEFORE_"
            "SEALED_CALENDAR_ANCHOR"
        )

    day = int(anchor_day)
    cycle = int(anchor_cycle)
    remaining = int(delta)

    while remaining > 0:
        length = year_length(cycle)
        room = length - day

        if remaining <= room:
            day += remaining
            remaining = 0
        else:
            remaining -= room + 1
            cycle = (cycle + 1) % 4
            day = 1

    return day, cycle


def validate_core21(x):
    if x.get("authority") != "GANYMEDE":
        raise RuntimeError(
            "CORE21_GANYMEDE_AUTHORITY_REQUIRED"
        )

    civil = x.get("civilClock") or {}

    if not str(
        civil.get("status", "")
    ).startswith(
        "CORE21_GANYMEDE_CLOCK_RUNNING"
    ):
        raise RuntimeError(
            "CORE21_CIVIL_CLOCK_NOT_RUNNING"
        )

    natural = (
        civil.get("naturalAuthority")
        or {}
    )

    if (
        natural.get("body") != "GANYMEDE"
        or str(
            natural.get("recurrenceRaw")
        ) != "18866420"
        or natural.get("normalization")
        != "NONE"
    ):
        raise RuntimeError(
            "CORE21_NATURAL_AUTHORITY_MISMATCH"
        )

    return civil


def build_calendar():
    contract = read_json(
        CONTRACT_PATH
    )

    if (
        contract.get("schema")
        != "A8-CORE21-CALENDAR-CONTRACT-V1"
        or contract.get("status")
        != "ACTIVE"
    ):
        raise RuntimeError(
            "CORE21_CALENDAR_CONTRACT_INVALID"
        )

    core21 = fetch_json(
        CORE21_URL
    )

    civil = validate_core21(
        core21
    )

    anchor = (
        contract.get("anchor")
        or {}
    )

    source_epoch = str(
        contract["sourceEpoch"]
    )

    core_day_count = int(
        civil["dayCount"]
    )

    anchor_core_day = int(
        anchor["coreDayCount"]
    )

    delta = (
        core_day_count
        - anchor_core_day
    )

    year_day, cycle = (
        advance_calendar(
            anchor["yearDay"],
            anchor["yearCycle4"],
            delta,
        )
    )

    length = year_length(cycle)

    cycle_label = [
        "A",
        "B",
        "C",
        "D",
    ][cycle]

    is_leap = (
        cycle == 3
    )

    region = (
        "STRUCTURED"
        if year_day <= 360
        else "WILSON"
    )

    wilson_day = (
        None
        if year_day <= 360
        else year_day - 360
    )

    year_day_octal = (
        format(year_day, "o")
        + "₈"
    )

    anchor_cycle = int(
        anchor["yearCycle4"]
    )

    anchor_length = (
        year_length(
            anchor_cycle
        )
    )

    carrier = (
        civil.get("carrier")
        or {}
    )

    policy = (
        contract.get("policy")
        or {}
    )

    calendar = {
        "schema":
            "A8-CORE21-CALENDAR-V2",

        "status":
            "CALENDAR_RUNNING_FROM_CORE21_COUNT",

        "anchored": True,

        "sourceEpoch":
            source_epoch,

        "yearDay":
            year_day,

        "yearDayOctal":
            year_day_octal,

        "yearCycle4":
            cycle,

        "yearCycleLabel":
            cycle_label,

        "yearLength":
            length,

        "isLeapYear":
            is_leap,

        "calendarRegion":
            region,

        "wilsonDay":
            wilson_day,

        "coreDayCount":
            str(core_day_count),

        "countedDaysSinceAnchor":
            str(delta),

        "anchor": {
            "schema":
                "A8-CORE21-CALENDAR-ANCHOR-V2",

            "sourceEpoch":
                source_epoch,

            "yearDay":
                int(anchor["yearDay"]),

            "yearDayOctal":
                str(
                    anchor[
                        "yearDayOctal"
                    ]
                ),

            "yearCycle4":
                anchor_cycle,

            "yearCycleLabel":
                str(
                    anchor[
                        "yearCycleLabel"
                    ]
                ),

            "yearLength":
                anchor_length,

            "isLeapYear":
                anchor_cycle == 3,

            "anchorCoreDayCount":
                str(anchor_core_day),

            "yearAnglePhase27AtAnchor":
                None,

            "yearAnglePhase27OctalAtAnchor":
                None,

            "authority":
                str(
                    anchor[
                        "authority"
                    ]
                ),

            "runningAdvance":
                "CORE21_INTEGER_CIVIL_DAY_COUNT_ONLY",

            "restoredFromCheckpoint":
                True,

            "checkpointMigration":
                (
                    "CORE20_NATIVE_CALENDAR_"
                    "CHECKPOINT_DAY18_YEAR284_"
                    "CYCLE_B_MIRRORED_TO_"
                    "CORE21_SHARED_CIVIL_"
                    "DAYCOUNT"
                ),

            "lostElapsedTimeRecovered":
                False,

            "outageDayInference":
                False,

            "angleMayAdvanceCalendarDay":
                False,

            "jplMayAdvanceCalendarDay":
                False,

            "utcMayAdvanceCalendarDay":
                False,

            "browserMayAdvanceCalendarDay":
                False,
        },

        "authority":
            contract["authority"],

        "runningAdvance":
            policy[
                "runningAdvance"
            ],

        "leapAdvance":
            policy[
                "leapAdvance"
            ],

        "yearAngleRole":
            policy[
                "yearAngleRole"
            ],

        "naturalAuthority": {
            "body": "GANYMEDE",
            "recurrenceRaw":
                "18866420",
            "normalization":
                "NONE",
        },

        "carrier": {
            "bank":
                carrier.get("bank"),

            "runId":
                carrier.get("runId"),

            "physicalRaw":
                carrier.get(
                    "physicalRaw"
                ),

            "disciplineRole":
                carrier.get(
                    "disciplineRole"
                ),
        },

        "persistence": {
            "schema":
                "A8-CORE21-CALENDAR-"
                "PERSISTENCE-V1",

            "mode":
                "SEALED_NATIVE_ANCHOR_"
                "PLUS_CORE21_INTEGER_"
                "DAYCOUNT",

            "checkpointLoaded":
                True,

            "checkpointSourceEpoch":
                source_epoch,

            "checkpointYearDay":
                int(
                    anchor["yearDay"]
                ),

            "checkpointYearDayOctal":
                str(
                    anchor[
                        "yearDayOctal"
                    ]
                ),

            "checkpointYearCycle4":
                anchor_cycle,

            "checkpointYearCycleLabel":
                str(
                    anchor[
                        "yearCycleLabel"
                    ]
                ),

            "checkpointYearLength":
                anchor_length,

            "checkpointIsLeapYear":
                anchor_cycle == 3,

            "checkpointObservedCoreDayCount":
                str(anchor_core_day),

            "checkpointReason":
                "SEALED_PARALLEL_CORE21_"
                "CALENDAR_ANCHOR",

            "restorationStatus":
                "CALENDAR_RESTORED_FROM_"
                "NATIVE_CORE21_CHECKPOINT",

            "lostElapsedTimeRecovered":
                False,

            "outageDayInference":
                False,

            "usesUTC":
                False,

            "usesJPL":
                False,

            "usesYearAngle":
                False,

            "usesBrowserTime":
                False,

            "usesHostTime":
                False,

            "usesLegacySeconds":
                False,

            "usesNetworkCadence":
                False,
        },

        "angleMayAdvanceCalendarDay":
            False,

        "jplMayAdvanceCalendarDay":
            False,

        "utcMayAdvanceCalendarDay":
            False,

        "browserMayAdvanceCalendarDay":
            False,
    }

    return {
        "ok": True,
        "calendar": calendar,
    }


def build_runtime():
    core21 = fetch_json(
        CORE21_URL
    )

    civil = validate_core21(
        core21
    )

    return {
        "ok": True,
        "runtime": {
            "schema":
                "A8-CORE21-CALENDAR-"
                "RUNTIME-V1",

            "status":
                "RUNNING",

            "clockStatus":
                civil.get("status"),

            "clockEdgePublisher":
                "CORE21_GANYMEDE_"
                "DAY_PHASE17_EDGE",

            "pulseGeneratorOwner":
                "EXTERNAL_PHYSICAL_SOURCE",

            "naturalAuthority":
                "GANYMEDE",

            "naturalRecurrenceRaw":
                "18866420",

            "normalization":
                "NONE",

            "browserPulseGenerator":
                False,

            "browserVisibilityAffectsClock":
                False,

            "browserPacketTimingAffectsClock":
                False,

            "usesHostTimeForPace":
                False,

            "usesUTCForPace":
                False,
        },
    }


def build_year_angle_stub():
    contract = read_json(
        CONTRACT_PATH
    )

    return {
        "ok": True,
        "yearAngle": {
            "schema":
                "A8-CORE21-YEAR-ANGLE-"
                "PRESENTATION-V1",

            "status":
                "CORE21_USES_SHARED_"
                "ANNUAL_FRAME_V1",

            "sourceEpoch":
                contract[
                    "sourceEpoch"
                ],

            "aligned":
                False,

            "ongoingAuthority":
                "A8_ANNUAL_FRAME_V1",

            "usesJplAfterAlignment":
                False,

            "usesUtcAfterAlignment":
                False,

            "usesNetworkCadence":
                False,
        },
    }


class Handler(
    BaseHTTPRequestHandler
):

    server_version = (
        "A8Core21Calendar/1"
    )

    def log_message(
        self,
        fmt,
        *args,
    ):
        return

    def send_json(
        self,
        status,
        obj,
    ):
        data = json.dumps(
            obj,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        self.send_response(
            status
        )

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8",
        )

        self.send_header(
            "Cache-Control",
            "no-store",
        )

        self.send_header(
            "Content-Length",
            str(len(data)),
        )

        self.end_headers()

        self.wfile.write(
            data
        )

    def do_GET(self):
        try:
            if self.path in ("/api/core21/clock", "/api/core21/jovian"):
                import consumer_api
                status, payload = consumer_api.dispatch(
                    self.path, fetch_json(CORE21_URL)
                )
                self.send_json(status, payload)
                return

            elif self.path in ("/calendar", "/api/core21/calendar"):
                payload = (
                    build_calendar()
                )

            elif self.path in ("/runtime", "/api/core21/runtime"):
                payload = (
                    build_runtime()
                )

            elif self.path == "/year-angle":
                payload = (
                    build_year_angle_stub()
                )

            elif self.path == "/health":
                payload = {
                    "ok": True,
                    "schema":
                        "A8-CORE21-"
                        "CALENDAR-HEALTH-V1",
                    "status":
                        "RUNNING",
                }

            else:
                self.send_json(
                    404,
                    {
                        "ok": False,
                        "error":
                            "NOT_FOUND",
                    },
                )
                return

            self.send_json(
                200,
                payload,
            )

        except Exception as exc:
            self.send_json(
                503,
                {
                    "ok": False,
                    "error":
                        str(exc),
                },
            )

    def do_POST(self):
        self.send_json(
            405,
            {
                "ok": False,
                "error":
                    "METHOD_NOT_ALLOWED",
            },
        )

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST


if __name__ == "__main__":

    if "--once" in sys.argv:
        print(
            json.dumps(
                build_calendar(),
                ensure_ascii=False,
                indent=2,
            )
        )
        raise SystemExit(0)

    server = ThreadingHTTPServer(
        (
            "127.0.0.1",
            PORT,
        ),
        Handler,
    )

    server.serve_forever()
