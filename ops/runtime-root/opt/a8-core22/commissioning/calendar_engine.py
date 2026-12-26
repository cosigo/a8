
"""Core22 native calendar; integer civil day count only."""
import json
import hashlib
from pathlib import Path
from commissioning import disciplined_clock as dc

ANCHOR=Path("/var/lib/a8-core22/calendar-anchor-v1.json")
ANCHOR_SHA="ae0558db36d8c7dc1df64884ec5e11e9817570c0469c6db594fd2b038d53a56b"

def year_length(cycle):
    return 366 if cycle == 3 else 365

def advance_calendar(
    anchor_day,
    anchor_cycle,
    delta,
):
    if delta < 0:
        raise RuntimeError(
            "CORE21_DAYCOUNT_REGRESSED_BEFORE_"
            "SEALED_CALENDAR_ANCHOR"
        )

    day = int(anchor_day)
    cycle = int(anchor_cycle)
    remaining = int(delta)

    while remaining > 0:
        length = year_length(cycle)
        room = length - day

        if remaining <= room:
            day += remaining
            remaining = 0
        else:
            remaining -= room + 1
            cycle = (cycle + 1) % 4
            day = 1

    return day, cycle

def calculate(a,day):
    delta=int(day)-a["coreDayCount"]
    y,cycle=advance_calendar(
        a["yearDay"],a["yearCycle4"],delta
    )
    structured=y<=360

    return {
        "schema":"A8-CORE22-CALENDAR-V2",
        "status":"CALENDAR_RUNNING_FROM_CORE22_COUNT",
        "anchored":True,
        "sourceEpoch":str(a["sourceEpoch"]),
        "yearDay":y,
        "yearDayOctal":f"{y:o}₈",
        "yearCycle4":cycle,
        "yearCycleLabel":"ABCD"[cycle],
        "yearLength":year_length(cycle),
        "isLeapYear":cycle==3,
        "calendarRegion":"STRUCTURED" if structured else "WILSON",
        "wilsonDay":None if structured else y-360,
        "monthNumber":(y-1)//45+1 if structured else None,
        "monthDay":(y-1)%45+1 if structured else None,
        "coreDayCount":str(day),
        "countedDaysSinceAnchor":str(delta),
        "runningAdvance":"CORE22_INTEGER_CIVIL_DAY_COUNT_ONLY",
        "leapAdvance":"NATIVE_A8_YEAR_CYCLE4_ONLY_AT_YEAR_ROLLOVER",
        "productionAuthority":"NONE",
        "angleMayAdvanceCalendarDay":False,
        "jplMayAdvanceCalendarDay":False,
        "utcMayAdvanceCalendarDay":False,
        "browserMayAdvanceCalendarDay":False
    }

def status(cc):
    try:
        if cc["status"]!="PROJECTING":
            raise RuntimeError("CIVIL_PROGRESSION_HOLD")

        raw=ANCHOR.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ANCHOR_SHA:
            raise RuntimeError("CALENDAR_ANCHOR_SEAL_FAILURE")

        a=json.loads(raw)

        if a["clockAnchorSHA256"]!=dc.ANCHOR_SHA:
            raise RuntimeError("CLOCK_ANCHOR_CHANGED")

        if a["carrierSegment"]!=cc["carrierSegment"]:
            raise RuntimeError("CARRIER_SEGMENT_CHANGED")

        return calculate(a,int(cc["dayCount"]))

    except Exception as exc:
        return {
            "schema":"A8-CORE22-CALENDAR-V2",
            "status":"HOLD",
            "reason":str(exc),
            "productionAuthority":"NONE"
        }
