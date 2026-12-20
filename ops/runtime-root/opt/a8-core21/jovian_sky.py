#!/usr/bin/env python3

import hashlib
import json
from decimal import Decimal, localcontext
from fractions import Fraction


HANDOFF_PATH = (
    "/var/lib/a8-core21/"
    "jovian-sky-handoff.json"
)

MODEL_PATH = (
    "/var/lib/a8-core21/jovian-sky/"
    "a8-moons-continuous-v2.json"
)

Q16 = 65536

MODEL_SHA = "23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6"


def _sha256(path):
    h = hashlib.sha256()

    with open(path, "rb") as f:
        for b in iter(
            lambda: f.read(1024 * 1024),
            b"",
        ):
            h.update(b)

    return h.hexdigest()


def _frac(obj):
    return Fraction(
        int(obj["numerator"]),
        int(obj["denominator"]),
    )


def _exact(x):
    return {
        "numerator": str(x.numerator),
        "denominator": str(x.denominator),
        "text":
            f"{x.numerator}/{x.denominator}",
    }


def _decimal(x, places=6):
    with localcontext() as ctx:
        ctx.prec = 60

        v = (
            Decimal(x.numerator)
            /
            Decimal(x.denominator)
        )

        return f"{v:.{places}f}"


def _ceil_fraction(x):
    return (
        -(
            -x.numerator
            //
            x.denominator
        )
    )


def _load():
    with open(
        HANDOFF_PATH,
        "r",
        encoding="utf-8",
    ) as f:
        h = json.load(f)

    if (
        h.get("schema")
        != "A8-CORE21-JOVIAN-SKY-HANDOFF-V1"
        or h.get("status") != "ESTABLISHED"
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_SKY_HANDOFF_INVALID"
        )

    if (
        h["mapping"]["scale"]["numerator"]
        != "1"
        or
        h["mapping"]["scale"]["denominator"]
        != "1"
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_SKY_SCALE_NOT_1_TO_1"
        )

    if (
        h["naturalAuthority"]["body"]
        != "GANYMEDE"
        or
        h["naturalAuthority"]["recurrenceRaw"]
        != "18866420"
        or
        h["naturalAuthority"]["normalization"]
        != "NONE"
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_SKY_AUTHORITY_MISMATCH"
        )

    if (
        h["policy"]["changesCarrierRatio"]
        or
        h["policy"]["changesNaturalPeriods"]
        or
        h["policy"]["changesModelCoordinates"]
        or
        h["policy"]["automaticRetune"]
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_SKY_POLICY_INVALID"
        )

    if _sha256(MODEL_PATH) != MODEL_SHA:
        raise RuntimeError(
            "CORE21_JOVIAN_SKY_MODEL_HASH_MISMATCH"
        )

    with open(
        MODEL_PATH,
        "r",
        encoding="utf-8",
    ) as f:
        m = json.load(f)

    if (
        m.get("schema")
        != "A8-MOONS-CONTINUOUS-COORDINATES-V2"
        or m.get("status") != "READY"
        or
        m["coordinateSystem"]["origin"]
        != "JUPITER"
    ):
        raise RuntimeError(
            "CORE21_JOVIAN_SKY_MODEL_INVALID"
        )

    return h, m


HANDOFF, MODEL = _load()


def _recurrent_coordinate_raw(
    body,
    moon,
    raw,
    orbit,
):
    samples = moon["samples"]

    if len(samples) < 2:
        raise RuntimeError(
            f"{body}: INVALID_COORDINATE_SAMPLES"
        )

    first = Fraction(
        int(samples[0]["rawQ16"]),
        Q16,
    )

    last = Fraction(
        int(samples[-1]["rawQ16"]),
        Q16,
    )

    if first <= raw <= last:
        return raw

    if orbit <= 0:
        raise RuntimeError(
            f"{body}: INVALID_NATURAL_ORBIT_RAW"
        )

    candidate = raw

    if candidate > last:
        turns = _ceil_fraction(
            (candidate - last)
            /
            orbit
        )

        candidate -= turns * orbit

    if candidate < first:
        turns = _ceil_fraction(
            (first - candidate)
            /
            orbit
        )

        candidate += turns * orbit

    coordinate_end = max(
        last,
        first + orbit,
    )

    if not (
        first
        <= candidate
        <= coordinate_end
    ):
        raise RuntimeError(
            f"{body}: RECURRENT_RAW_OUTSIDE_COORDINATE_COVERAGE"
        )

    return candidate


def _native_at_raw(
    body,
    moon,
    raw,
    orbit,
):
    samples = moon["samples"]

    source_raw = (
        _recurrent_coordinate_raw(
            body,
            moon,
            raw,
            orbit,
        )
    )

    target = source_raw * Q16

    first_sample = samples[0]
    last_sample = samples[-1]

    first_raw = Fraction(
        int(first_sample["rawQ16"]),
        Q16,
    )

    last_raw = Fraction(
        int(last_sample["rawQ16"]),
        Q16,
    )

    wrap_raw = (
        first_raw
        + orbit
    )

    if (
        source_raw > last_raw
        and
        source_raw <= wrap_raw
    ):
        span = (
            wrap_raw
            - last_raw
        )

        if span <= 0:
            raise RuntimeError(
                f"{body}: INVALID_CIRCULAR_COORDINATE_SPAN"
            )

        f = (
            source_raw
            - last_raw
        ) / span

        ax = int(last_sample["xQ16"])
        ay = int(last_sample["yQ16"])

        bx = int(first_sample["xQ16"])
        by = int(first_sample["yQ16"])

        x = (
            Fraction(ax, 1)
            + f * (bx - ax)
        ) / Q16

        y = (
            Fraction(ay, 1)
            + f * (by - ay)
        ) / Q16

        return {
            "sourceRaw": source_raw,
            "x": x,
            "y": y,
            "direction":
                "LEFT → RIGHT"
                if bx >= ax
                else "RIGHT → LEFT",
        }

    first_q = int(
        samples[0]["rawQ16"]
    )

    last_q = int(
        samples[-1]["rawQ16"]
    )

    if not (
        Fraction(first_q, 1)
        <= target
        <= Fraction(last_q, 1)
    ):
        raise RuntimeError(
            f"{body}: RAW_OUTSIDE_SEALED_COORDINATE_RANGE"
        )

    lo = 0
    hi = len(samples)

    while lo < hi:
        mid = (lo + hi) >> 1

        if (
            Fraction(
                int(samples[mid]["rawQ16"]),
                1,
            )
            <= target
        ):
            lo = mid + 1
        else:
            hi = mid

    i = max(0, lo - 1)

    a = samples[i]

    if (
        target
        == Fraction(
            int(a["rawQ16"]),
            1,
        )
        and
        i < len(samples) - 1
    ):
        b = samples[i + 1]

        return {
            "sourceRaw": source_raw,
            "x":
                Fraction(
                    int(a["xQ16"]),
                    Q16,
                ),
            "y":
                Fraction(
                    int(a["yQ16"]),
                    Q16,
                ),
            "direction":
                "LEFT → RIGHT"
                if
                int(b["xQ16"])
                >= int(a["xQ16"])
                else
                "RIGHT → LEFT",
        }

    if i >= len(samples) - 1:
        i = len(samples) - 2

    a = samples[i]
    b = samples[i + 1]

    ar = int(a["rawQ16"])
    br = int(b["rawQ16"])

    f = (
        target
        - ar
    ) / (
        br
        - ar
    )

    ax = int(a["xQ16"])
    ay = int(a["yQ16"])

    bx = int(b["xQ16"])
    by = int(b["yQ16"])

    x = (
        Fraction(ax, 1)
        + f * (bx - ax)
    ) / Q16

    y = (
        Fraction(ay, 1)
        + f * (by - ay)
    ) / Q16

    return {
        "sourceRaw": source_raw,
        "x": x,
        "y": y,
        "direction":
            "LEFT → RIGHT"
            if bx >= ax
            else "RIGHT → LEFT",
    }


def status(
    disciplined_raw,
    lanes,
):
    d = _frac(
        disciplined_raw
    )

    offset = _frac(
        HANDOFF[
            "mapping"
        ][
            "offsetRawExact"
        ]
    )

    model_raw = (
        d
        + offset
    )

    out = {
        "schema":
            "A8-CORE21-JOVIAN-SKY-POSITION-V1",

        "status":
            "JOVIAN_SKY_POSITION_RUNNING",

        "role":
            "SEALED_JUPITER_RELATIVE_POSITION_MODEL",

        "modelRawExact":
            _exact(model_raw),

        "modelRawDecimal":
            _decimal(
                model_raw,
                6,
            ),

        "mapping":{
            "scale":"1/1",

            "offsetRawExact":
                exact_offset(),

            "usesABAfterCoordinateTransfer":
                False,

            "automaticRetune":
                False,
        },

        "model":{
            "schema":
                MODEL["schema"],

            "sha256":
                MODEL_SHA,

            "origin":
                "JUPITER",

            "eastPositive":
                bool(
                    MODEL[
                        "coordinateSystem"
                    ][
                        "eastPositive"
                    ]
                ),
        },

        "absoluteMoonPhaseQualified":
            False,

        "lanes":{},
    }

    for body,cfg in lanes.items():
        if body not in MODEL["bodies"]:
            raise RuntimeError(
                f"{body}: MISSING_FROM_SEALED_SKY_MODEL"
            )

        orbit = int(
            cfg["recurrenceRaw"]
        )

        pos = _native_at_raw(
            body,
            MODEL["bodies"][body],
            model_raw,
            orbit,
        )

        out["lanes"][body] = {
            "body":body,

            "role":
                cfg["role"],

            "recurrenceRaw":
                str(orbit),

            "positionRole":
                "SEALED_JUPITER_RELATIVE_XY",

            "sourceModelRawExact":
                _exact(
                    pos["sourceRaw"]
                ),

            "xExact":
                _exact(
                    pos["x"]
                ),

            "yExact":
                _exact(
                    pos["y"]
                ),

            "xA8":
                _decimal(
                    pos["x"],
                    6,
                ),

            "yA8":
                _decimal(
                    pos["y"],
                    6,
                ),

            "modelDirectionToken":
                pos["direction"],

            "absoluteMoonPhaseQualified":
                False,
        }

    return out


def exact_offset():
    return _exact(
        _frac(
            HANDOFF[
                "mapping"
            ][
                "offsetRawExact"
            ]
        )
    )
