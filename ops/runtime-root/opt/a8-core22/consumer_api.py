"""Core22 read-only consumer presentation.

No independent clock, oscillator compensation or external time.
All outputs derive from one Core22 status snapshot.
"""

from fractions import Fraction

DAY=131072

ROUTES={
    "/api/core22/clock",
    "/api/core22/calendar",
    "/api/core22/runtime",
    "/api/core22/jovian",
    "/api/core22/sol",
    "/api/core22/ship"
}

def require(condition,message):
    if not condition:
        raise RuntimeError(message)

def frac(obj):
    return Fraction(
        int(obj["numerator"]),
        int(obj["denominator"])
    )

def exact(value):
    value=Fraction(value)
    return {
        "numerator":str(value.numerator),
        "denominator":str(value.denominator)
    }

def validate(snapshot):

    require(snapshot["core"]=="CORE22","CORE_MISMATCH")
    require(snapshot["controls"]=="LOCKED","CONTROLS_NOT_LOCKED")
    require(snapshot["consumerAuthority"]=="NONE",
            "UNEXPECTED_CONSUMER_AUTHORITY")

    require(snapshot["naturalAuthority"]=="EUROPA",
            "RULER_MISMATCH")

    require(str(snapshot["naturalRecurrenceRaw"])=="9344598",
            "RECURRENCE_MISMATCH")

    require(snapshot["intakeServiceActive"] is True,
            "CORE22_PAUSED")

    cc=snapshot["commissioningClock"]

    require(cc["status"]=="PROJECTING","CLOCK_HOLD")
    require(cc["clockAuthority"]=="NONE","CLOCK_AUTHORITY_MISMATCH")
    require(cc["consumerAuthority"]=="NONE",
            "CONSUMER_AUTHORITY_MISMATCH")

    require(cc["additionalOscillatorCompensation"]=="1/1",
            "DOUBLE_COMPENSATION_NOT_ALLOWED")

    total=frac(cc["exactTotalStates"])
    whole=total.numerator//total.denominator
    day,phase=divmod(whole,DAY)
    sub=total-whole

    require(day==int(cc["dayCount"]),"DAY_COUNT_MISMATCH")
    require(phase==int(cc["dayPhase17"]),"PHASE_MISMATCH")

    return cc,total,day,phase,sub

def boundary():
    return {
        "core":"CORE22",
        "qualification":"COMMISSIONING_ONLY",
        "productionAuthority":"NONE",
        "consumerAuthority":"NONE",
        "controls":"LOCKED",
        "writesCore20":False,
        "writesCore21":False,
        "writesCarrier":False,
        "usesHostTimeForPace":False,
        "usesUTCForPace":False,
        "additionalOscillatorCompensation":"1/1"
    }

def clock_payload(snapshot):

    cc,total,day,phase,sub=validate(snapshot)

    h,r=divmod(phase,4096)
    m,s=divmod(r,64)

    clock={
        "schema":"A8-CORE22-CONSUMER-CLOCK-V1",
        "status":"CORE22_EUROPA_COMMISSIONING",
        "naturalAuthority":{
            "body":"EUROPA",
            "recurrenceRaw":"9344598",
            "normalization":"NONE"
        },
        "dayCount":str(day),
        "dayPhase17":str(phase),
        "dayPhase17Binary":f"{phase:017b}",
        "exactSubstate":exact(sub),
        "exactTotalStates":exact(total),
        "clock":{
            "decimal":f"{h:02d}:{m:02d}:{s:02d}",
            "octal":f"{h:02o}:{m:02o}:{s:02o}₈",
            "hourDecimal":str(h),
            "minuteDecimal":str(m),
            "secondDecimal":str(s),
            "hourOctal":f"{h:02o}",
            "minuteOctal":f"{m:02o}",
            "secondOctal":f"{s:02o}"
        },
        "carrier":{
            "bank":"A/B",
            "coordinate":"AB_DISCIPLINED_RAW",
            "sourceEpoch":str(snapshot["physicalSourceEpoch"]),
            "disciplinedRawExact":cc["disciplinedRawExact"],
            "reportSequence":cc["reportSequence"],
            "segment":cc["carrierSegment"]
        },
        "core22Raw":str(snapshot["core22Raw"]),
        "clockAuthority":"NONE",
        "consumerAuthority":"NONE"
    }

    sky=snapshot.get("jovianSky",{})

    if sky.get("status")=="PROJECTING":
        if "modelRawExact" in sky:
            clock["naturalModelRawExact"]=sky["modelRawExact"]

    return {
        "ok":True,
        "clock":clock,
        "authorityBoundary":boundary()
    }

def calendar_payload(snapshot):

    cc,total,day,phase,sub=validate(snapshot)

    calendar=snapshot["calendar"]
    calendar=calendar.get("calendar",calendar)

    yd=int(calendar["yearDay"])
    cycle=int(calendar["yearCycle4"])

    require(cycle in (0,1,2,3),"INVALID_YEAR_CYCLE")

    length=366 if cycle==3 else 365

    require(1<=yd<=length,"INVALID_YEAR_DAY")

    if "coreDayCount" in calendar:
        require(
            int(calendar["coreDayCount"])==day,
            "CALENDAR_CIVIL_COUNT_MISMATCH"
        )

    # Expose the existing sealed anchor; never create a new one.
    import hashlib
    import json
    from commissioning import calendar_engine as ce

    raw=ce.ANCHOR.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest()==ce.ANCHOR_SHA,
        "CALENDAR_ANCHOR_SEAL_FAILURE"
    )
    a=json.loads(raw)

    require(
        calendar==ce.calculate(a,day),
        "CALENDAR_ANCHOR_COUNT_MISMATCH"
    )

    calendar=dict(calendar)
    ac=int(a["yearCycle4"])
    ay=int(a["yearDay"])

    calendar["anchor"]={
        "schema":"A8-CORE22-CALENDAR-ANCHOR-V1",
        "sourceEpoch":str(a["sourceEpoch"]),
        "yearDay":ay,
        "yearDayOctal":f"{ay:o}₈",
        "yearCycle4":ac,
        "yearCycleLabel":"ABCD"[ac],
        "yearLength":ce.year_length(ac),
        "anchorCoreDayCount":str(a["coreDayCount"]),
        "authority":"SEALED_NATIVE_CALENDAR_ANCHOR",
        "productionAuthority":"NONE"
    }

    calendar["authority"]=(
        "NATIVE_ANCHOR_PLUS_CORE22_INTEGER_DAY_COUNT"
    )

    return {
        "ok":True,
        "calendar":calendar,
        "authorityBoundary":boundary()
    }

def runtime_payload(snapshot):

    validate(snapshot)

    return {
        "ok":True,
        "runtime":{
            "schema":"A8-CORE22-CONSUMER-RUNTIME-V1",
            "status":"COMMISSIONING",
            "intakeStatus":snapshot["intakeStatus"],
            "continuity":snapshot["continuity"],
            "physicalSourceEpoch":snapshot["physicalSourceEpoch"],
            "naturalAuthority":"EUROPA",
            "naturalRecurrenceRaw":"9344598",
            "pulseGeneratorOwner":"EXTERNAL_PHYSICAL_SOURCE",
            "carrierInput":"AB_DISCIPLINED_RAW",
            "clockEdgePublisher":"CORE22_NATIVE_EDGE_STREAM",
            "browserPulseGenerator":False,
            "browserVisibilityAffectsClock":False,
            "browserPacketTimingAffectsClock":False,
            "additionalOscillatorCompensation":"1/1",
            "productionAuthority":"NONE"
        },
        "authorityBoundary":boundary()
    }


def jovian_payload(snapshot):

    cc,total,day,phase,sub=validate(snapshot)

    sky=snapshot["jovianSky"]

    require(
        sky["schema"]=="A8-CORE22-JOVIAN-SKY-V1",
        "JOVIAN_SCHEMA_MISMATCH"
    )

    require(
        sky["status"]=="PROJECTING",
        "JOVIAN_PROJECTION_HOLD"
    )

    require(
        sky["naturalAuthority"]=="EUROPA",
        "JOVIAN_AUTHORITY_MISMATCH"
    )

    require(
        sky["productionAuthority"]=="NONE",
        "JOVIAN_PRODUCTION_AUTHORITY"
    )

    require(
        sky["automaticReanchor"] is False,
        "JOVIAN_AUTOMATIC_REANCHOR"
    )

    require(
        sky["scale"]=="1/1",
        "JOVIAN_COORDINATE_SCALE_MISMATCH"
    )

    require(
        str(sky["reportSequence"])==str(cc["reportSequence"]),
        "JOVIAN_CARRIER_SAMPLE_MISMATCH"
    )

    require(
        sky["modelSha256"]==
        "23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6",
        "JOVIAN_MODEL_SEAL_MISMATCH"
    )

    periods={
        "IO":"4650745",
        "EUROPA":"9344598",
        "GANYMEDE":"18866420",
        "CALLISTO":"44245909"
    }

    require(
        set(sky["lanes"])==set(periods),
        "JOVIAN_BODY_SET_MISMATCH"
    )

    for name,period in periods.items():

        lane=sky["lanes"][name]

        require(
            str(lane["recurrenceRaw"])==period,
            name+"_RECURRENCE_MISMATCH"
        )

        Fraction(lane["xExact"])
        Fraction(lane["yExact"])

    clock=clock_payload(snapshot)["clock"]

    require(
        frac(clock["naturalModelRawExact"])==
        frac(sky["modelRawExact"]),
        "JOVIAN_CLOCK_COORDINATE_MISMATCH"
    )

    return {
        "ok":True,
        "schema":"A8-CORE22-CONSUMER-JOVIAN-V1",
        "clock":clock,
        "jovian":dict(sky),
        "authorityBoundary":boundary()
    }



def sol_payload(snapshot):

    cc,total,day,phase,sub=validate(snapshot)

    annual=snapshot["annualFrame"]
    rotation=snapshot["solMintaka"]

    require(
        annual["schema"]=="A8-CORE22-ANNUAL-FRAME-V1",
        "ANNUAL_SCHEMA"
    )

    require(
        rotation["schema"]=="A8-CORE22-ROTATION-ORBIT-V1",
        "ROTATION_SCHEMA"
    )

    for p in (annual,rotation):
        require(p["status"]=="PROJECTING","PROJECTION_HOLD")
        require(p["productionAuthority"]=="NONE","AUTHORITY")
        require(p["automaticRetune"] is False,"RETUNE")
        require(p["usesExternalRuntimeFeed"] is False,"EXTERNAL_FEED")
        require(
            str(p["reportSequence"])==str(cc["reportSequence"]),
            "CARRIER_SAMPLE_MISMATCH"
        )

    require(
        annual["absoluteSolPhaseQualified"] is False,
        "UNEXPECTED_SOL_QUALIFICATION"
    )

    require(
        rotation["absoluteMintakaPhaseQualified"] is False,
        "UNEXPECTED_MINTAKA_PHASE_QUALIFICATION"
    )

    require(
        rotation["independentMintakaRecurrenceQualified"] is False,
        "UNEXPECTED_MINTAKA_RECURRENCE_QUALIFICATION"
    )

    angle=frac(annual["natureAnnualAngle512Exact"])
    progress=frac(annual["uniformProgress512Exact"])

    year=frac(annual["annualRecurrenceDisciplinedRaw"])
    sun=frac(rotation["rawPerSunReturn"])
    mintaka=frac(rotation["mintakaRawPerRotation"])
    sol_rate=frac(rotation["solAdvancePerRaw"])
    sol_advance=frac(rotation["solAdvancePerMintakaRotation512"])

    require(0<=angle<512,"ANNUAL_ANGLE_RANGE")
    require(0<=progress<512,"ANNUAL_PROGRESS_RANGE")
    require(year>0 and sun>0 and mintaka>0,"INVALID_RECURRENCE")

    require(
        year==frac(rotation["rawPerAnnualReturn"]),
        "ANNUAL_RECURRENCE_MISMATCH"
    )

    require(mintaka==sun*year/(sun+year),"MINTAKA_IDENTITY")
    require(sol_rate==Fraction(512)/year,"ORBIT_RATE_IDENTITY")
    require(sol_advance==mintaka*sol_rate,"SOL_ADVANCE_IDENTITY")
    require(mintaka*512/(512-sol_advance)==sun,"SUN_RETURN_IDENTITY")

    require(
        annual["natureAnnualAngleOctal"]==f"{int(angle):03o}₈",
        "ANNUAL_REGISTER_MISMATCH"
    )

    ship=rotation["shipSlip"]
    slip=frac(ship["lifetimeTerraShipSlip512"])
    relative=frac(ship["relativeAnnualPosition512"])

    require(slip>=0,"NEGATIVE_SHIP_SLIP")
    require(relative==(384+slip)%512,"SHIP_POSITION_IDENTITY")
    require(slip%512==progress,"COMMON_ORBIT_PROGRESS_MISMATCH")

    require(
        frac(rotation["meanMintakaRotationsSinceBirth"])
        -frac(rotation["meanSolarRotationsSinceBirth"])
        ==slip/512,
        "ROTATION_ORBIT_CLOSURE"
    )

    require(
        ship["physicalContinuityFromBirthQualified"] is False,
        "UNEXPECTED_HISTORICAL_CONTINUITY"
    )

    return {
        "ok":True,
        "schema":"A8-CORE22-CONSUMER-SOL-V1",
        "clock":clock_payload(snapshot)["clock"],
        "annualFrame":dict(annual),
        "solMintaka":dict(rotation),
        "authorityBoundary":boundary()
    }



def ship_payload(snapshot):

    payload=sol_payload(snapshot)

    c=payload["clock"]
    r=payload["solMintaka"]
    annual=payload["annualFrame"]

    mintaka=frac(r["meanMintakaRotationsSinceBirth"])
    solar=frac(r["meanSolarRotationsSinceBirth"])
    slip=frac(r["shipSlip"]["lifetimeTerraShipSlip512"])

    require(mintaka>=0 and solar>=0,"NEGATIVE_ROTATIONS")
    require((mintaka-solar)*512==slip,"SHIP_IDENTITY")

    def phase_counter(turns):

        states=(turns%1)*131072

        whole=states.numerator//states.denominator

        h,rem=divmod(whole,4096)
        m,sec=divmod(rem,64)

        return {
            "role":"BIRTH_RELATIVE_MEAN_PHASE",
            "phase17":str(whole),
            "phase17Octal":f"{whole:06o}₈",
            "phase17Exact":exact(states),
            "clockOctal":f"{h:02o}:{m:02o}:{sec:02o}₈",
            "absolutePhaseQualified":False,
            "rotationsSinceBirth":exact(turns)
        }

    cycle=slip%512
    folded=min(cycle,512-cycle)

    relative=(384+slip)%512

    advance=frac(r["solAdvancePerMintakaRotation512"])

    return {
        "ok":True,
        "schema":"A8-CORE22-CONSUMER-SHIP-V1",
        "clock":c,
        "annualFrame":annual,
        "solMintaka":r,
        "phaseCounters":{
            "mintaka":phase_counter(mintaka),
            "sunReturn":phase_counter(solar),
            "civilClockSeparate":True,
            "reportSequence":c["carrier"]["reportSequence"]
        },
        "ship":{
            "status":"PROJECTING",
            "birthAnnualAngleOctal":"600₈",
            "birthRole":"ASTRONOMICAL_REFERENCE_PROJECTION",
            "physicalContinuityFromBirthQualified":False,
            "lifetimeTerraShipSlip512":exact(slip),
            "relativeAnnualPosition512":exact(relative),
            "foldedAngle512":exact(folded),
            "foldedPhase17":exact(folded*256),
            "relativeTurnsCarry":str(slip//512),
            "unwrappedRotations":exact(slip/512),
            "cycleProgressPercent":exact(cycle*100/512),
            "currentLeader":"MINTAKA_MEAN_ROTATION",
            "geometricLeg":(
                "OUTBOUND_FROM_ALIGNMENT"
                if cycle<=256
                else "RETURN_TO_ALIGNMENT"
            ),
            "solClosurePerMintakaRotation512":exact(512-advance),
            "sunReturnPerMintakaRotation":exact(
                Fraction(512)/(512-advance)
            ),
            "reportSequence":c["carrier"]["reportSequence"]
        },
        "authorityBoundary":boundary()
    }


def dispatch(path,snapshot):

    handlers={
        "/api/core22/clock":clock_payload,
        "/api/core22/calendar":calendar_payload,
        "/api/core22/runtime":runtime_payload,
        "/api/core22/jovian":jovian_payload,
        "/api/core22/sol":sol_payload,
        "/api/core22/ship":ship_payload
    }

    if path not in handlers:
        return 404,{"ok":False,"error":"NOT_FOUND"}

    try:
        return 200,handlers[path](snapshot)
    except Exception as exc:
        return 503,{
            "ok":False,
            "status":"CORE22_HOLD",
            "error":str(exc),
            "authorityBoundary":boundary()
        }

