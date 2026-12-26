#!/usr/bin/env python3
"""Core22 Europa exact A8 forward calculation.

Requires an independently qualified astronomical phase anchor
and rate before any live calculation.

Does not initialize clocks, write state, or assign authority.
"""

import argparse
import json
from fractions import Fraction
from pathlib import Path
from urllib.request import urlopen

DAY = 131072
EUROPA = 9344598
STATUS_URL = "http://127.0.0.1:18034/api/core22/status"

REQUIRED_QUALIFICATIONS = (
    "anchorQualified",
    "meridianQualified",
    "naturalCoordinateSeamQualified",
    "rateQualified",
    "carrierContinuityQualified",
)


def native(phase):
    assert 0 <= phase < DAY
    h, remainder = divmod(phase, 4096)
    m, s = divmod(remainder, 64)
    return f"{h:02o}:{m:02o}:{s:02o}₈"


def project(anchor, current_raw, rate):
    """Return day count, phase, and exact substate."""

    if current_raw < anchor["anchorCore22Raw"]:
        raise ValueError("RAW_BEFORE_ANCHOR")

    if rate <= 0:
        raise ValueError("INVALID_RATE")

    if not 0 <= anchor["anchorDayPhase17"] < DAY:
        raise ValueError("INVALID_ANCHOR_PHASE")

    if anchor["anchorDayCount"] < 0:
        raise ValueError("INVALID_ANCHOR_DAY")

    elapsed = (
        Fraction(
            current_raw - anchor["anchorCore22Raw"]
        ) * rate
    )

    total = (
        anchor["anchorDayCount"] * DAY
        + anchor["anchorDayPhase17"]
        + elapsed
    )

    whole = total.numerator // total.denominator
    day, phase = divmod(whole, DAY)
    substate = total - whole

    return day, phase, substate


def self_test():
    anchor = {
        "anchorCore22Raw": 1000,
        "anchorDayCount": 7,
        "anchorDayPhase17": DAY - 2,
    }

    # Synthetic exact test: 1/2 state per edge.
    rate = Fraction(1, 2)

    assert project(anchor, 1000, rate) == (
        7, DAY - 2, Fraction(0)
    )

    assert project(anchor, 1001, rate) == (
        7, DAY - 2, Fraction(1, 2)
    )

    assert project(anchor, 1004, rate) == (
        8, 0, Fraction(0)
    )

    assert project(anchor, 1007, rate) == (
        8, 1, Fraction(1, 2)
    )

    assert native(0) == "00:00:00₈"
    assert native(DAY - 1) == "37:77:77₈"

    try:
        project(anchor, 999, rate)
    except ValueError:
        pass
    else:
        raise AssertionError("REVERSED_RAW_ACCEPTED")

    print("PASS · EXACT FRACTIONAL PROGRESSION")
    print("PASS · 32×64×64 DAY ROLLOVER")
    print("PASS · NATIVE OCTAL DISPLAY")
    print("PASS · REVERSED RAW REJECTED")
    print("PASS · SYNTHETIC TEST ONLY")


def live(evidence_path):
    evidence = json.loads(evidence_path.read_text())

    if evidence.get("schema") != (
        "A8-CORE22-EUROPA-PHASE-QUALIFICATION-V1"
    ):
        raise ValueError("UNKNOWN_EVIDENCE_SCHEMA")

    if evidence.get("ruler") != "EUROPA":
        raise ValueError("RULER_MISMATCH")

    if evidence.get("clockAuthority") != (
        "CORE22_QUALIFIED_CANDIDATE"
    ):
        raise ValueError("CANDIDATE_NOT_QUALIFIED")

    for key in REQUIRED_QUALIFICATIONS:
        if evidence.get(key) is not True:
            raise ValueError("UNQUALIFIED_" + key)

    # A self-declaration in a JSON file is not sufficient.
    # This V1 engine deliberately cannot promote an evidence
    # file into accepted astronomical authority.
    raise ValueError(
        "EVIDENCE_VERIFIER_NOT_YET_INSTALLED: "
        "LIVE ABSOLUTE PHASE REMAINS LOCKED"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--self-test",
        action="store_true"
    )
    parser.add_argument(
        "--evidence",
        type=Path
    )
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return

    if args.evidence:
        live(args.evidence)
        return

    print("CORE22 EUROPA · ABSOLUTE-PHASE ENGINE")
    print("MATHEMATICS: INSTALLED")
    print("ASTRONOMICAL ANCHOR: PENDING")
    print("NATURAL-COORDINATE SEAM: PENDING")
    print("ABSOLUTE CLOCK: LOCKED")
    print("CONSUMER AUTHORITY: NONE")
    print()
    print("Run --self-test to verify exact mathematics.")


if __name__ == "__main__":
    main()
