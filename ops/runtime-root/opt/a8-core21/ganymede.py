#!/usr/bin/env python3

import json
from fractions import Fraction


EXPECTED_SCHEMA = (
    "A8-CORE21-GANYMEDE-NATURAL-V1"
)

EXPECTED_HANDOFF_SCHEMA = (
    "A8-CORE21-C_D-GANYMEDE-HANDOFF-V1"
)

EXPECTED_RECURRENCE = 18866420

HANDOFF_PATH = (
    "/var/lib/a8-core21/"
    "cd-ganymede-handoff.json"
)


def load_natural(path):
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)

    if d.get("schema") != EXPECTED_SCHEMA:
        raise RuntimeError(
            "GANYMEDE_NATURAL_SCHEMA_MISMATCH"
        )

    if d.get("body") != "GANYMEDE":
        raise RuntimeError(
            "GANYMEDE_NATURAL_BODY_MISMATCH"
        )

    if d.get("role") != "NATURAL_RULER":
        raise RuntimeError(
            "GANYMEDE_NATURAL_ROLE_MISMATCH"
        )

    if int(d.get("recurrenceRaw")) != EXPECTED_RECURRENCE:
        raise RuntimeError(
            "GANYMEDE_RECURRENCE_MISMATCH"
        )

    if d.get("normalization") != "NONE":
        raise RuntimeError(
            "GANYMEDE_NORMALIZATION_NOT_NONE"
        )

    if d.get("naturalAuthority") != "GANYMEDE":
        raise RuntimeError(
            "GANYMEDE_AUTHORITY_MISMATCH"
        )

    return d


def load_handoff():
    with open(
        HANDOFF_PATH,
        "r",
        encoding="utf-8"
    ) as f:
        h = json.load(f)

    if h.get("schema") != EXPECTED_HANDOFF_SCHEMA:
        raise RuntimeError(
            "GANYMEDE_HANDOFF_SCHEMA_MISMATCH"
        )

    n = h["naturalRuler"]

    if n.get("body") != "GANYMEDE":
        raise RuntimeError(
            "GANYMEDE_HANDOFF_BODY_MISMATCH"
        )

    if int(n["recurrenceRaw"]) != EXPECTED_RECURRENCE:
        raise RuntimeError(
            "GANYMEDE_HANDOFF_RECURRENCE_MISMATCH"
        )

    if n.get("normalization") != "NONE":
        raise RuntimeError(
            "GANYMEDE_HANDOFF_NORMALIZATION_MISMATCH"
        )

    return h


def fobj(x):
    x = Fraction(x)

    return {
        "numerator": str(x.numerator),
        "denominator": str(x.denominator),
        "text": (
            str(x.numerator)
            if x.denominator == 1
            else
            f"{x.numerator}/{x.denominator}"
        )
    }


def wheel(mapped, ruler):
    mapped = Fraction(mapped)

    whole = mapped // ruler
    pos = mapped - whole * ruler

    phase512 = (
        pos * Fraction(512, ruler)
    )

    phase9 = (
        phase512.numerator
        // phase512.denominator
    )

    return {
        "mappedRawExact":
            fobj(mapped),

        "completedWholeWheels":
            str(whole),

        "positionRawExact":
            fobj(pos),

        "position512Exact":
            fobj(phase512),

        "phase9":
            int(phase9),

        "phase9Octal":
            format(
                int(phase9),
                "03o"
            ) + "₈"
    }


def relative_wheel(
    disciplined,
    recurrence
):
    d = Fraction(
        int(disciplined["numerator"]),
        int(disciplined["denominator"])
    )

    out = wheel(
        d,
        recurrence
    )

    out.update({
        "status":
            "CARRIER_COORDINATE_DIAGNOSTIC",

        "coordinate":
            "C_D_OSCILLATOR_COMPENSATED_PHYSICAL_RAW",

        "isGanymedePhase":
            False
    })

    return out


def anchored_wheel(
    disciplined,
    recurrence,
    handoff
):
    d = Fraction(
        int(disciplined["numerator"]),
        int(disciplined["denominator"])
    )

    c = handoff["carrier"]
    t = handoff["ganymedeTransfer"]

    d0 = Fraction(
        int(c["disciplinedRaw"]["numerator"]),
        int(c["disciplinedRaw"]["denominator"])
    )

    g0 = Fraction(
        int(t["positionRawExact"]["numerator"]),
        int(t["positionRawExact"]["denominator"])
    )

    mapped = (
        g0
        + (d - d0)
    )

    out = wheel(
        mapped,
        recurrence
    )

    out.update({
        "status":
            "HISTORICAL_GANYMEDE_PHASE_TRANSFER_DIAGNOSTIC_ONLY",

        "body":
            "GANYMEDE",

        "normalization":
            "NONE",

        "phaseOrigin":
            handoff[
                "sourceModel"
            ]["phaseOrigin"],

        "absoluteMoonPhaseQualified":
            handoff[
                "sourceModel"
            ][
                "absoluteMoonPhaseQualified"
            ],

        "transferSequence":
            c["sequence"],

        "transferPhysicalRaw":
            c["physicalRaw"],

        "coordinateScale":
            "LEGACY_1_TO_1_TRANSFER_DIAGNOSTIC_NOT_CLOCK_RATE",

        "isGanymedeOperationalPhase":
            False
    })

    return out


def status(
    natural,
    disciplined=None
):
    recurrence = int(
        natural["recurrenceRaw"]
    )

    handoff = load_handoff()

    out = {
        "schema":
            "A8-CORE21-GANYMEDE-STATUS-V1",

        "body":
            "GANYMEDE",

        "role":
            "NATURAL_RULER",

        "recurrenceRaw":
            str(recurrence),

        "normalization":
            "NONE",

        "naturalAuthority":
            "GANYMEDE",

        "phaseAnchorStatus":
            "ESTABLISHED_FROM_EXISTING_JOVIAN_MODEL",

        "carrierQualification":
            "C_D_CARRIER_ACTIVE_OSCILLATOR_COMPENSATED",

        "core21AuthorityStatus":
            "GANYMEDE_AUTHORITY_ACTIVE",

        "core21ClockEnabled":
            True,

        "sourceModel": {
            "periodModel":
                handoff[
                    "sourceModel"
                ]["periodModel"],

            "selectedOperatingBodyAtTransfer":
                handoff[
                    "sourceModel"
                ][
                    "selectedOperatingBody"
                ],

            "ganymedeLaneRoleAtTransfer":
                handoff[
                    "sourceModel"
                ][
                    "ganymedeLaneRole"
                ],

            "phaseOrigin":
                handoff[
                    "sourceModel"
                ]["phaseOrigin"],

            "absoluteMoonPhaseQualified":
                handoff[
                    "sourceModel"
                ][
                    "absoluteMoonPhaseQualified"
                ]
        },

        "relativeCarrierWheel":
            None,

        "ganymedeWheel":
            None
    }

    if disciplined is not None:
        out[
            "relativeCarrierWheel"
        ] = relative_wheel(
            disciplined,
            recurrence
        )

        out[
            "ganymedeWheel"
        ] = anchored_wheel(
            disciplined,
            recurrence,
            handoff
        )

    return out
