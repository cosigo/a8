#!/usr/bin/env python3

import json
from fractions import Fraction
import jovian_sky

SCHEMA = "A8-CORE21-JOVIAN-FAMILY-V1"


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        x = json.load(f)

    if x.get("schema") != SCHEMA:
        raise RuntimeError(
            "CORE21_JOVIAN_FAMILY_SCHEMA_MISMATCH"
        )

    if (
        x["naturalAuthority"]["body"]
        != "GANYMEDE"
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_AUTHORITY_NOT_GANYMEDE"
        )

    if (
        x["naturalAuthority"]["recurrenceRaw"]
        != "18866420"
    ):
        raise RuntimeError(
            "CORE21_GANYMEDE_RECURRENCE_MISMATCH"
        )

    if (
        x["naturalAuthority"]["normalization"]
        != "NONE"
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_NORMALIZATION_NOT_NONE"
        )

    return x


def frac(obj):
    return Fraction(
        int(obj["numerator"]),
        int(obj["denominator"]),
    )


def exact(x):
    return {
        "numerator": str(x.numerator),
        "denominator": str(x.denominator),
        "text":
            f"{x.numerator}/{x.denominator}",
    }


def lane(body, cfg, d):
    period = int(cfg["recurrenceRaw"])

    whole = (
        d.numerator
        //
        (d.denominator * period)
    )

    position = (
        d
        - Fraction(
            whole * period,
            1
        )
    )

    phase512 = (
        position
        * Fraction(512, period)
    )

    phase9 = (
        phase512.numerator
        //
        phase512.denominator
    ) % 512

    return {
        "body": body,
        "role": cfg["role"],
        "recurrenceRaw": str(period),

        "coordinate":
            "C_D_OSCILLATOR_COMPENSATED_PHYSICAL_RAW",

        "coordinateScale":
            "1/1",

        "completedWholeWheels":
            str(whole),

        "positionRawExact":
            exact(position),

        "position512Exact":
            exact(phase512),

        "phase9":
            phase9,

        "phase9Octal":
            format(phase9, "03o") + "₈",

        "absoluteMoonPhaseQualified":
            False,

        "phaseRole":
            "CARRIER_RELATIVE_RECURRENCE_DIAGNOSTIC",

        "mappedEvidence":
            bool(
                cfg.get(
                    "mappedEvidence",
                    False
                )
            ),
    }


def status(state, disciplined_raw=None):
    out = {
        "schema": SCHEMA,

        "status":
            "WAITING_FOR_C_D"
            if disciplined_raw is None
            else
            "JOVIAN_FAMILY_RUNNING",

        "naturalAuthority":
            dict(
                state["naturalAuthority"]
            ),

        "periodModel":
            state["periodModel"],

        "normalization":
            "NONE",

        "resonance":
            dict(
                state["resonance"]
            ),

        "phasePolicy":
            dict(
                state["phasePolicy"]
            ),

        "evidence":
            list(
                state.get(
                    "evidence",
                    []
                )
            ),

        "authorityBoundary": {
            "ganymedeDefinesRuler": True,
            "ioIsWitness": True,
            "europaIsWitness": True,
            "callistoIsWitnessOnly": True,
            "witnessMayChangeAuthority": False,
            "witnessMayChangeCarrierRate": False,
            "silentRetuneAllowed": False,
        },
    }

    if disciplined_raw is None:
        out["lanes"] = {
            body: {
                "body": body,
                "role": cfg["role"],
                "recurrenceRaw":
                    cfg["recurrenceRaw"],
            }
            for body,cfg
            in state["lanes"].items()
        }
        return out

    d = frac(disciplined_raw)

    out["disciplinedRaw"] = exact(d)

    out["lanes"] = {
        body: lane(body, cfg, d)
        for body,cfg
        in state["lanes"].items()
    }

    out["skyPosition"] = (
        jovian_sky.status(
            disciplined_raw,
            state["lanes"],
        )
    )

    return out
