#!/usr/bin/env python3
"""A8 Core22 · Sol/Mintaka exact mathematical kernel V1.

OFFLINE ONLY. No transport, system clock, astronomical epoch
transfer, authority selection, or persistent state.
"""
from fractions import Fraction
import argparse
import json

TURN = 512

def fraction(value):
    if isinstance(value, dict):
        return Fraction(
            int(value["numerator"]),
            int(value["denominator"])
        )
    return Fraction(value)

def exact(value):
    value = Fraction(value)
    return {
        "numerator": str(value.numerator),
        "denominator": str(value.denominator),
        "text": f"{value.numerator}/{value.denominator}",
    }

def require_raw(value):
    raw = int(value)
    if raw < 0:
        raise ValueError("NEGATIVE_RAW")
    return raw

def mintaka_recurrence(events):
    if len(events) < 2:
        raise ValueError("MINTAKA_NEEDS_TWO_OBSERVATIONS")
    raws = []
    for event in events:
        if event.get("type") != "STELLAR_MERIDIAN":
            raise ValueError("INVALID_MINTAKA_EVENT_TYPE")
        if event.get("witness") != "MINTAKA":
            raise ValueError("INVALID_MINTAKA_WITNESS")
        raws.append(require_raw(event["rawPulse"]))
    if any(b <= a for a, b in zip(raws, raws[1:])):
        raise ValueError("MINTAKA_RAW_NOT_MONOTONIC")
    return Fraction(raws[-1] - raws[0], len(raws) - 1)

def sol_advance_per_raw(events):
    if len(events) < 2:
        raise ValueError("SOL_NEEDS_TWO_OBSERVATIONS")
    samples = []
    for event in events:
        if event.get("type") != "SOL_CELESTIAL_DIRECTION":
            raise ValueError("INVALID_SOL_EVENT_TYPE")
        if event.get("witness") != "SOL":
            raise ValueError("INVALID_SOL_WITNESS")
        raw = require_raw(event["rawPulse"])
        angle = fraction(event["angle512"]) % TURN
        samples.append((raw, angle))
    if any(b[0] <= a[0] for a, b in zip(samples, samples[1:])):
        raise ValueError("SOL_RAW_NOT_MONOTONIC")

    advance = Fraction(0)
    for before, after in zip(samples, samples[1:]):
        # Forward-angle unwrapping requires separately qualified
        # sampling sufficiently dense to exclude hidden full turns.
        advance += (after[1] - before[1]) % TURN

    span = samples[-1][0] - samples[0][0]
    return advance / span

def derive(mintaka, sol):
    mintaka_raw = mintaka_recurrence(mintaka)
    sol_per_raw = sol_advance_per_raw(sol)
    delta = mintaka_raw * sol_per_raw

    if not (Fraction(0) < delta < TURN):
        raise ValueError("SOL_ADVANCE_OUTSIDE_SINGLE_ROTATION")

    sun_return_raw = mintaka_raw * TURN / (TURN - delta)

    return {
        "schema": "A8-CORE22-SOL-MINTAKA-MATH-V1",
        "status": "OFFLINE_MATHEMATICAL_RESULT_NOT_QUALIFIED",
        "domain": "COMMON_SUPPLIED_RAW_COORDINATE",
        "mintakaRawPerRotation": exact(mintaka_raw),
        "solAdvancePerRaw": exact(sol_per_raw),
        "solAdvancePerMintakaRotation512": exact(delta),
        "rawPerSunReturn": exact(sun_return_raw),
        "sunReturnPerMintakaRotation": exact(
            Fraction(TURN, 1) / (TURN - delta)
        ),
        "qualifications": {
            "independentNaturalObservations": "NOT_VERIFIED",
            "sharedCarrierDomain": "NOT_VERIFIED",
            "observationCadenceNoHiddenSolTurns": "NOT_VERIFIED",
            "core22LiveInput": "NOT_CONNECTED",
            "core22NativeClock": "NOT_INITIALIZED",
            "authority": "NONE",
        },
    }

def event(body, raw, angle=None):
    e = {"type": "STELLAR_MERIDIAN" if body == "MINTAKA"
         else "SOL_CELESTIAL_DIRECTION",
         "witness": body,
         "rawPulse": str(raw)}
    if angle is not None:
        e["angle512"] = exact(angle)
    return e

def self_test():
    # Synthetic arithmetic fixtures, NOT astronomical evidence.
    mintaka = [
        event("MINTAKA", 1000),
        event("MINTAKA", 2000),
        event("MINTAKA", 3000),
    ]
    sol = [
        event("SOL", 1000, 510),
        event("SOL", 2000, 2),
        event("SOL", 3000, 6),
    ]
    result = derive(mintaka, sol)
    assert fraction(result["mintakaRawPerRotation"]) == 1000
    assert fraction(result["solAdvancePerRaw"]) == Fraction(1, 250)
    assert fraction(
        result["solAdvancePerMintakaRotation512"]
    ) == 4
    assert fraction(result["rawPerSunReturn"]) == Fraction(128000, 127)
    assert result["qualifications"]["authority"] == "NONE"

    try:
        derive([mintaka[0], mintaka[0]], sol)
    except ValueError:
        pass
    else:
        raise AssertionError("MINTAKA_REVERSAL_GUARD_FAILED")

    print("PASS · EXACT FRACTIONS")
    print("PASS · SOL FORWARD WRAP 510 → 002")
    print("PASS · NATIVE 512 SUN-RETURN RELATION")
    print("PASS · CARRIER CONTINUITY GUARD")
    print("PASS · NO LIVE QUALIFICATION CLAIMED")
    print("PASS · AUTHORITY NONE")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--events-json")
    args = parser.parse_args()

    if args.self_test:
        self_test()
    elif args.events_json:
        with open(args.events_json, encoding="utf-8") as f:
            data = json.load(f)
        print(json.dumps(
            derive(data["mintaka"], data["sol"]),
            indent=2
        ))
    else:
        parser.error("Specify --self-test or --events-json")

if __name__ == "__main__":
    main()
