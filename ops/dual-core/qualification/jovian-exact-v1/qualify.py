#!/usr/bin/env python3

import sys
import json
import importlib.util
from fractions import Fraction
from urllib.request import urlopen

sys.dont_write_bytecode = True

def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

sys.path.insert(0, "/opt/a8-core21")

c21 = load_module(
    "qualification_core21",
    "/opt/a8-core21/jovian_sky.py"
)

c22 = load_module(
    "qualification_core22",
    "/opt/a8-core22/four_moon.py"
)

m21 = c21.MODEL
m22 = c22.load()

assert c21.MODEL_SHA == c22.MODEL_SHA, "MODEL HASH MISMATCH"
assert m21 == m22, "MODEL CONTENT MISMATCH"

print("===== SEALED MODEL QUALIFICATION =====")
print("PASS · IDENTICAL SHA256")
print("PASS · IDENTICAL MODEL CONTENT")
print("MODEL:", c22.MODEL_SHA)

live_coordinates = []

for core, port in [(21, 18033), (22, 18034)]:
    with urlopen(
        f"http://127.0.0.1:{port}/api/core{core}/jovian",
        timeout=10
    ) as response:
        p = json.load(response)

    q = p["jovian"]["modelRawExact"]

    raw = Fraction(
        int(q["numerator"]),
        int(q["denominator"])
    )

    live_coordinates.append(raw)

print("\n===== EXACT RECURRENCE QUALIFICATION =====")

count = 0
failures = []

for body in ("IO", "EUROPA", "GANYMEDE", "CALLISTO"):
    moon = m21["bodies"][body]

    orbit = Fraction(
        int(moon["recurrenceRaw"]["fullOrbit"])
    )

    samples = moon["samples"]

    first = Fraction(int(samples[0]["rawQ16"]), 65536)
    last = Fraction(int(samples[-1]["rawQ16"]), 65536)
    middle = Fraction(
        int(samples[len(samples)//2]["rawQ16"]), 65536
    )

    coordinates = set(live_coordinates)

    # Deterministic coverage of a complete natural recurrence.
    for i in range(65):
        coordinates.add(first + orbit * i / 64)

    # Exact observations and fractional boundary tests.
    for point in (
        first,
        middle,
        last,
        first + orbit
    ):
        coordinates.add(point)
        coordinates.add(point - Fraction(1, 3))
        coordinates.add(point + Fraction(1, 3))

    passed = 0

    for raw in sorted(coordinates):
        try:
            a = c21._native_at_raw(body, moon, raw, orbit)
            b = c22.evaluate(body, m22["bodies"][body], raw)

            assert a["sourceRaw"] == Fraction(
                b["modelCoordinateRawExact"]
            ), "RECURRENT RAW"

            assert a["x"] == Fraction(b["xExact"]), "X"
            assert a["y"] == Fraction(b["yExact"]), "Y"

            assert (
                a["direction"].replace(" → ", "_TO_")
                == b["directionSegment"]
            ), "DIRECTION"

            passed += 1

        except Exception as exc:
            failures.append((body, str(raw), str(exc)))

        count += 1

    print(
        f"{body:9s} · "
        f"{passed}/{len(coordinates)} EXACT AGREEMENT"
        f" · RECURRENCE {orbit} RAW"
    )

print("\n===== FINAL QUALIFICATION =====")
print("TOTAL TESTS:", count)
print("PASSED:", count-len(failures))
print("FAILED:", len(failures))
print("MATHEMATICAL TOLERANCE: ZERO")

for failure in failures[:20]:
    print("FAIL:", *failure)

if failures:
    raise SystemExit(
        "HOLD · NATIVE EVALUATORS REQUIRE REVIEW"
    )

print("PASS · EXACT FOUR-MOON MATHEMATICAL AGREEMENT")
print("PASS · EXACT RECURRENCE AND FRACTIONAL COORDINATES")
print("NO CLOCK OR CARRIER CHANGES")
print("NO ASTRONOMICAL STATE CHANGES")
