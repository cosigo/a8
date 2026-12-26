#!/usr/bin/env python3
"""Core22 sealed four-moon coordinate evaluator.

Requires an explicitly supplied NATURAL-MODEL RAW coordinate.
Never treats Core22 physical RAW as astronomical RAW.
No service control, rate adjustment, or phase adjustment.
"""
import argparse
import bisect
import hashlib
import json
from fractions import Fraction
from pathlib import Path

MODEL = Path("/opt/a8-core22/models/a8-moons-continuous-20261220-v2.json")
MODEL_SHA = "23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6"
Q16 = 65536
MOONS = ("IO", "EUROPA", "GANYMEDE", "CALLISTO")

def exact(value):
    value = Fraction(value)
    return f"{value.numerator}/{value.denominator}"

def ceil_fraction(value):
    return -(-value.numerator // value.denominator)

def load():
    payload = MODEL.read_bytes()
    if hashlib.sha256(payload).hexdigest() != MODEL_SHA:
        raise RuntimeError("SEALED_MODEL_HASH_FAILURE")
    model = json.loads(payload)
    if (model.get("schema") != "A8-MOONS-CONTINUOUS-COORDINATES-V2"
        or model.get("status") != "READY"
        or model["coordinateSystem"]["origin"] != "JUPITER"
        or set(model["bodies"]) != set(MOONS)):
        raise RuntimeError("SEALED_MODEL_CONTRACT_FAILURE")
    return model

def evaluate(name, moon, natural_raw):
    recurrence = moon["recurrenceRaw"]
    orbit = Fraction(int(recurrence["fullOrbit"]))
    if orbit <= 0 or int(moon["fullOrbit"]) != orbit:
        raise RuntimeError("INVALID_ORBIT_" + name)

    samples = moon["samples"]
    raws = [int(s["rawQ16"]) for s in samples]
    if len(raws) < 2 or any(y <= x for x,y in zip(raws,raws[1:])):
        raise RuntimeError("INVALID_SAMPLES_" + name)

    first = Fraction(raws[0], Q16)
    last = Fraction(raws[-1], Q16)
    source = Fraction(natural_raw)

    if source > last:
        source -= ceil_fraction((source-last)/orbit)*orbit
    if source < first:
        source += ceil_fraction((first-source)/orbit)*orbit

    if not first <= source <= max(last,first+orbit):
        raise RuntimeError("RECURRENCE_COVERAGE_" + name)

    if source > last:
        endpoint = first + orbit
        if endpoint <= last or source > endpoint:
            raise RuntimeError("WRAP_COVERAGE_" + name)
        a, b = samples[-1], samples[0]
        f = (source-last)/(endpoint-last)
    else:
        target = source*Q16
        i = bisect.bisect_right(raws,target)-1
        i = max(0,min(i,len(samples)-2))
        a,b = samples[i],samples[i+1]
        f = (target-int(a["rawQ16"])) / (
            int(b["rawQ16"])-int(a["rawQ16"])
        )

    ax,ay = int(a["xQ16"]),int(a["yQ16"])
    bx,by = int(b["xQ16"]),int(b["yQ16"])
    x = (Fraction(ax)+f*(bx-ax))/Q16
    y = (Fraction(ay)+f*(by-ay))/Q16

    return {
        "body":name,
        "recurrenceRaw":str(int(orbit)),
        "modelCoordinateRawExact":exact(source),
        "xExact":exact(x),
        "yExact":exact(y),
        "directionSegment":"LEFT_TO_RIGHT" if bx >= ax else "RIGHT_TO_LEFT",
        "domain":"SEALED_JOVIAN_NATURAL_MODEL_RAW",
        "authority":"MATHEMATICAL_COMPARISON_ONLY"
    }

def self_test(model):
    for name in MOONS:
        moon = model["bodies"][name]
        samples = moon["samples"]
        orbit = int(moon["recurrenceRaw"]["fullOrbit"])
        for s in (samples[0],samples[len(samples)//2],samples[-1]):
            raw = Fraction(int(s["rawQ16"]),Q16)
            result = evaluate(name,moon,raw)
            x = Fraction(int(s["xQ16"]),Q16)
            y = Fraction(int(s["yQ16"]),Q16)
            if Fraction(result["xExact"]) != x:
                raise RuntimeError(name+": X_SAMPLE_MISMATCH")
            if Fraction(result["yExact"]) != y:
                raise RuntimeError(name+": Y_SAMPLE_MISMATCH")
        # Recurrence is used for lookup beyond the sealed range.
        # Do not force distinct recorded orbits to identical X/Y.
        first = samples[0]
        last = samples[-1]

        first_raw = Fraction(int(first["rawQ16"]), Q16)
        last_raw = Fraction(int(last["rawQ16"]), Q16)

        first_at = evaluate(name, moon, first_raw)
        first_before = evaluate(name, moon, first_raw - orbit)

        last_at = evaluate(name, moon, last_raw)
        last_after = evaluate(name, moon, last_raw + orbit)

        for axis in ("xExact", "yExact"):
            if first_before[axis] != first_at[axis]:
                raise RuntimeError(name + ": LOWER_RECURRENCE_" + axis)
            if last_after[axis] != last_at[axis]:
                raise RuntimeError(name + ": UPPER_RECURRENCE_" + axis)

        print("PASS ·", name,
              "· 3 EXACT SAMPLES + OUTER RECURRENCE")
    print("PASS · FOUR-MOON EXACT MODEL SELF-TEST")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--natural-model-raw")
    args = parser.parse_args()
    if not args.self_test and args.natural_model_raw is None:
        parser.error("Specify --self-test or --natural-model-raw")

    model = load()
    if args.self_test:
        self_test(model)
    if args.natural_model_raw is not None:
        value = Fraction(args.natural_model_raw)
        output = {
            "schema":"A8-CORE22-FOUR-MOON-EVALUATION-V1",
            "status":"OFFLINE_MATHEMATICAL_COMPARISON",
            "naturalModelRawExact":exact(value),
            "modelSha256":MODEL_SHA,
            "rulerSelection":"LOCKED",
            "clockAuthority":"NONE",
            "moons":{
                n:evaluate(n,model["bodies"][n],value)
                for n in MOONS
            }
        }
        print(json.dumps(output,indent=2))

if __name__ == "__main__":
    main()
