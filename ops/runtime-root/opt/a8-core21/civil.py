#!/usr/bin/env python3

import json
from fractions import Fraction


HANDOFF_PATH = (
    "/var/lib/a8-core21/civil-handoff.json"
)

STATES_PER_DAY = 131072
STATES_PER_HOUR = 4096
STATES_PER_MINUTE = 64


def _fraction(obj):
    return Fraction(
        int(obj["numerator"]),
        int(obj["denominator"]),
    )


def load_handoff(path=HANDOFF_PATH):
    with open(
        path,
        "r",
        encoding="utf-8",
    ) as f:
        h = json.load(f)

    if (
        h.get("schema")
        != "A8-CORE21-GANYMEDE-CIVIL-HANDOFF-V1"
    ):
        raise RuntimeError(
            "CORE21_CIVIL_HANDOFF_SCHEMA_MISMATCH"
        )

    if h.get("status") != "ESTABLISHED":
        raise RuntimeError(
            "CORE21_CIVIL_HANDOFF_NOT_ESTABLISHED"
        )

    natural = (
        h.get("naturalAuthority")
        or {}
    )

    if natural.get("body") != "GANYMEDE":
        raise RuntimeError(
            "CORE21_NATURAL_AUTHORITY_NOT_GANYMEDE"
        )

    if (
        str(natural.get("recurrenceRaw"))
        != "18866420"
    ):
        raise RuntimeError(
            "CORE21_GANYMEDE_RECURRENCE_MISMATCH"
        )

    return h


def calculate(latest, handoff=None):
    if handoff is None:
        handoff = load_handoff()

    carrier = (
        handoff.get("carrier")
        or {}
    )

    if (
        str(latest.get("runId"))
        != str(carrier.get("runId"))
    ):
        raise RuntimeError(
            "CORE21_C_D_RUN_MISMATCH"
        )

    discipline = (
        latest.get("carrierDiscipline")
        or {}
    )

    if (
        discipline.get("role")
        != "OSCILLATOR_COMPENSATION_ONLY"
    ):
        raise RuntimeError(
            "CORE21_C_D_DISCIPLINE_ROLE_INVALID"
        )

    live_ratio = (
        discipline.get("ratio")
        or {}
    )

    # The handoff disciplineRatio records the carrier scale that
    # existed when the civil phase anchor was established.
    #
    # It is provenance, not a permanent slope constraint.
    #
    # Later manually sealed carrier segments may change oscillator
    # compensation while preserving the disciplined coordinate
    # exactly at the segment seam.  Civil time therefore follows
    # the continuous disciplined coordinate, not equality with the
    # historical handoff ratio.

    current = _fraction(
        latest["disciplinedRaw"]
    )

    anchor = _fraction(
        handoff["civilAnchor"]["disciplinedRaw"]
    )

    if current < anchor:
        raise RuntimeError(
            "CORE21_DISCIPLINED_RAW_BEFORE_CIVIL_ANCHOR"
        )

    elapsed_raw = (
        current - anchor
    )

    sun_return = _fraction(
        handoff[
            "sunReturn"
        ][
            "rawPerSunReturn"
        ]
    )

    elapsed_states = (
        elapsed_raw
        * STATES_PER_DAY
        / sun_return
    )

    whole_states = (
        elapsed_states.numerator
        //
        elapsed_states.denominator
    )

    substate = (
        elapsed_states
        - whole_states
    )

    anchor_day = int(
        handoff[
            "civilAnchor"
        ][
            "dayCount"
        ]
    )

    anchor_phase = int(
        handoff[
            "civilAnchor"
        ][
            "dayPhase17"
        ]
    )

    anchor_total = (
        anchor_day
        * STATES_PER_DAY
        + anchor_phase
    )

    total = (
        anchor_total
        + whole_states
    )

    day_count, phase17 = divmod(
        total,
        STATES_PER_DAY,
    )

    hour, rem = divmod(
        phase17,
        STATES_PER_HOUR,
    )

    minute, second = divmod(
        rem,
        STATES_PER_MINUTE,
    )

    return {
        "schema":
            "A8-CORE21-CIVIL-CLOCK-V1",

        "status":
            "CORE21_GANYMEDE_CLOCK_RUNNING_CALCULATION",

        "naturalAuthority": {
            "body": "GANYMEDE",
            "recurrenceRaw": "18866420",
            "normalization": "NONE",
        },

        "carrier": {
            "bank": "ARDUINO_C_D",
            "runId": str(
                latest["runId"]
            ),
            "physicalRaw": str(
                latest["physicalRaw"]
            ),
            "disciplineRole":
                "OSCILLATOR_COMPENSATION_ONLY",
            "disciplineRatio":
                dict(live_ratio),
            "disciplinedRaw":
                dict(
                    latest[
                        "disciplinedRaw"
                    ]
                ),
        },

        "civilAnchor": {
            "disciplinedRaw":
                dict(
                    handoff[
                        "civilAnchor"
                    ][
                        "disciplinedRaw"
                    ]
                ),
            "dayCount":
                str(anchor_day),
            "dayPhase17":
                str(anchor_phase),

            "phaseReference":
                str(
                    handoff[
                        "civilAnchor"
                    ][
                        "phaseReference"
                    ]
                ),

            "phaseRole":
                str(
                    handoff[
                        "civilAnchor"
                    ][
                        "phaseRole"
                    ]
                ),

            "phaseCorrectionStates":
                str(
                    handoff[
                        "civilAnchor"
                    ][
                        "phaseCorrectionStates"
                    ]
                ),

            "phasePreviousDayPhase17":
                str(
                    handoff[
                        "civilAnchor"
                    ][
                        "phasePreviousDayPhase17"
                    ]
                ),

            "phaseProvenance":
                str(
                    handoff[
                        "civilAnchor"
                    ][
                        "phaseProvenance"
                    ]
                ),
        },

        "elapsedDisciplinedRawExact": {
            "numerator":
                str(elapsed_raw.numerator),
            "denominator":
                str(elapsed_raw.denominator),
        },

        "elapsedStatesExact": {
            "numerator":
                str(elapsed_states.numerator),
            "denominator":
                str(elapsed_states.denominator),
        },

        "elapsedWholeStates":
            str(whole_states),

        "exactSubstate": {
            "numerator":
                str(substate.numerator),
            "denominator":
                str(substate.denominator),
        },

        "dayCount":
            str(day_count),

        "dayPhase17":
            str(phase17),

        "dayPhase17Binary":
            format(
                phase17,
                "017b",
            ),

        "clock": {
            "hourDecimal":
                str(hour),
            "minuteDecimal":
                str(minute),
            "secondDecimal":
                str(second),
            "decimal":
                f"{hour:02d}:{minute:02d}:{second:02d}",
            "hourOctal":
                format(hour, "02o"),
            "minuteOctal":
                format(minute, "02o"),
            "secondOctal":
                format(second, "02o"),
            "octal":
                (
                    f"{hour:02o}:"
                    f"{minute:02o}:"
                    f"{second:02o}₈"
                ),
        },

        "rate": {
            "rawPerSunReturn": {
                "numerator":
                    str(
                        sun_return.numerator
                    ),
                "denominator":
                    str(
                        sun_return.denominator
                    ),
            },
            "statesPerDay":
                str(STATES_PER_DAY),
        },

        "authorityBoundary": {
            "ganymedeDefinesRuler": True,
            "carrierDefinesRuler": False,
            "oscillatorCompensationOnly": True,
            "usesAB": False,
            "usesUTCForPace": False,
            "usesHostTimeForPace": False,
            "uses254Over255": False,
        },
    }
