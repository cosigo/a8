
"""Provisional mean rotation/orbit relation.
No independently qualified Mintaka observation or absolute phase.
"""
import json
import hashlib
from fractions import Fraction as F

import sol_mintaka as sm
from commissioning import disciplined_clock as dc
from commissioning import annual_frame as af

def calculate(a,c,d):
    delta=d-dc.frac(a["disciplinedRawAnchor"])

    if delta<0:
        raise RuntimeError("RAW_BEFORE_ANNUAL_ANCHOR")

    year=dc.frac(a["annualRecurrenceDisciplinedRaw"])
    sun=F(131072)/dc.frac(c["statesPerDisciplinedRaw"])

    mintaka=sun*year/(sun+year)
    sol_rate=F(512)/year
    advance=mintaka*sol_rate

    recovered_sun=mintaka*512/(512-advance)

    if recovered_sun!=sun:
        raise RuntimeError("SUN_RETURN_CLOSURE_FAILURE")

    birth_progress=dc.frac(a["progress512Anchor"])

    # Projected elapsed coordinate since 600-octal birth.
    # Does not claim physical carrier continuity from September.
    elapsed_raw=delta+year*birth_progress/512

    slip=elapsed_raw*sol_rate
    solar_rotations=elapsed_raw/sun
    stellar_rotations=elapsed_raw/mintaka

    if stellar_rotations-solar_rotations!=slip/512:
        raise RuntimeError("ROTATION_ORBIT_IDENTITY_FAILURE")

    relative_position=(384+slip)%512

    return {
        "status":"PROJECTING",
        "domain":"AB_DISCIPLINED_RAW",
        "relationship":"DERIVED_MEAN_ROTATION_ORBIT",
        "mintakaRawPerRotation":sm.exact(mintaka),
        "rawPerSunReturn":sm.exact(sun),
        "rawPerAnnualReturn":sm.exact(year),
        "solAdvancePerRaw":sm.exact(sol_rate),
        "solAdvancePerMintakaRotation512":sm.exact(advance),
        "meanSolarRotationsSinceBirth":sm.exact(solar_rotations),
        "meanMintakaRotationsSinceBirth":sm.exact(stellar_rotations),
        "absoluteMintakaPhaseQualified":False,
        "independentMintakaRecurrenceQualified":False,
        "shipSlip":{
            "birthAnnualAngleOctal":"600₈",
            "lifetimeTerraShipSlip512":sm.exact(slip),
            "relativeAnnualPosition512":sm.exact(relative_position),
            "relativeAnnualPositionOctal":
                f"{int(relative_position):03o}₈",
            "currentLeader":"MINTAKA_MEAN_ROTATION",
            "role":"PROVISIONAL_MEAN_RELATIVE_ACCUMULATION",
            "physicalContinuityFromBirthQualified":False
        }
    }

def status(cc,annual):
    out={
        "schema":"A8-CORE22-ROTATION-ORBIT-V1",
        "status":"HOLD",
        "productionAuthority":"NONE",
        "automaticRetune":False,
        "usesExternalRuntimeFeed":False
    }

    try:
        if cc["status"]!="PROJECTING" or annual["status"]!="PROJECTING":
            raise RuntimeError("UPSTREAM_PROJECTION_HOLD")

        if cc["reportSequence"]!=annual["reportSequence"]:
            raise RuntimeError("SAMPLE_SEQUENCE_MISMATCH")

        ab=af.ANCHOR.read_bytes()
        cb=dc.ANCHOR.read_bytes()

        if hashlib.sha256(ab).hexdigest()!=af.ANCHOR_SHA:
            raise RuntimeError("ANNUAL_ANCHOR_SEAL_FAILURE")

        if hashlib.sha256(cb).hexdigest()!=dc.ANCHOR_SHA:
            raise RuntimeError("CLOCK_ANCHOR_SEAL_FAILURE")

        a=json.loads(ab)
        c=json.loads(cb)

        out.update(calculate(
            a,c,dc.frac(cc["disciplinedRawExact"])
        ))

        out["reportSequence"]=cc["reportSequence"]

    except Exception as exc:
        out["reason"]=str(exc)

    return out
