"""Read-only Core21 consumer presentation. No new ruler or pacing."""
from fractions import Fraction as F
from copy import deepcopy

DAY=131072
MODEL="23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6"
PERIODS={"IO":"4650745","EUROPA":"9344598","GANYMEDE":"18866420","CALLISTO":"44245909"}
ROUTES={"/api/core21/clock","/api/core21/jovian"}

def require(ok,reason):
    if not ok: raise RuntimeError(reason)

def frac(x):
    return F(int(x["numerator"]),int(x["denominator"]))

def exact(x):
    x=F(x)
    return {"numerator":str(x.numerator),"denominator":str(x.denominator)}

def boundary():
    return {"core":"CORE21","qualification":"EXISTING_GANYMEDE_NATIVE_CLOCK",
            "productionAuthority":"NONE","consumerAuthority":"NONE",
            "role":"READ_ONLY_CONSUMER_NOT_AUTHORITY_TRANSFER",
            "writesCore20":False,"writesCore21":False,"writesCore22":False,
            "writesCarrier":False,"usesHostTimeForPace":False,"usesUTCForPace":False,
            "additionalOscillatorCompensation":"1/1"}

def validate(x):
    require(x["schema"]=="A8-CORE21-STATUS-V1" and x["authority"]=="GANYMEDE","CORE21_IDENTITY")
    require(x["status"]=="CORE21_GANYMEDE_CLOCK_RUNNING","CORE21_HOLD")
    c=x["civilClock"]; g=x["carrierDiscipline"]; bank=c["carrier"]
    require(c["schema"]=="A8-CORE21-CIVIL-CLOCK-V1" and c["status"]=="CORE21_GANYMEDE_CLOCK_RUNNING_CALCULATION","CIVIL_HOLD")
    n=c["naturalAuthority"]
    require(n["body"]=="GANYMEDE" and str(n["recurrenceRaw"])=="18866420" and n["normalization"]=="NONE","GANYMEDE_RULER")
    require(x["naturalAuthority"]==n,"NATURAL_AUTHORITY_CONFLICT")
    require(g["status"]=="ACTIVE_TRIAL" and g["role"]=="OSCILLATOR_COMPENSATION_ONLY" and g["authority"]=="NONE","CD_GEARBOX_HOLD")
    require(g["automaticReanchor"] is False,"AUTOMATIC_REANCHOR")
    require(bank["bank"]=="ARDUINO_C_D" and bank["disciplineRole"]=="OSCILLATOR_COMPENSATION_ONLY","CD_CARRIER_ROLE")
    require(x["runId"] and x["runId"]==g["runId"]==bank["runId"],"CD_RUN_MISMATCH")
    require(frac(x["disciplinedRaw"])==frac(bank["disciplinedRaw"]),"CD_SAMPLE_MISMATCH")
    require(int(x["physicalRaw"])==int(bank["physicalRaw"]),"CD_PHYSICAL_SAMPLE_MISMATCH")
    require(frac(bank["disciplineRatio"])==frac(g["ratio"]),"CD_RATIO_MISMATCH")
    for key in ("usesAB","uses254Over255","usesHostTimeForPace","usesUTCForPace"):
        require(c["authorityBoundary"][key] is False,"BOUNDARY_"+key)
    raw=frac(x["disciplinedRaw"])
    anchor=c["civilAnchor"]; ar=frac(anchor["disciplinedRaw"])
    rate=frac(c["rate"]["rawPerSunReturn"])
    require(rate>0 and int(c["rate"]["statesPerDay"])==DAY and raw>=ar,"INVALID_CIVIL_RATE")
    delta=raw-ar
    elapsed=delta*DAY/rate
    require(delta==frac(c["elapsedDisciplinedRawExact"]) and elapsed==frac(c["elapsedStatesExact"]),"NATIVE_ELAPSED_MISMATCH")
    require(int(c["elapsedWholeStates"])==elapsed.numerator//elapsed.denominator,"NATIVE_ELAPSED_WHOLE_MISMATCH")
    day=int(c["dayCount"]); phase=int(c["dayPhase17"]); sub=frac(c["exactSubstate"])
    total=day*DAY+phase+sub
    require(day>=0 and 0<=phase<DAY and 0<=sub<1,"NATIVE_STATE_INVALID")
    require(total==int(anchor["dayCount"])*DAY+int(anchor["dayPhase17"])+elapsed,"NATIVE_TOTAL_MISMATCH")
    require(c["dayPhase17Binary"]==f"{phase:017b}","NATIVE_BINARY_MISMATCH")
    h,r=divmod(phase,4096); m,s=divmod(r,64)
    require(c["clock"]["decimal"]==f"{h:02d}:{m:02d}:{s:02d}" and c["clock"]["octal"]==f"{h:02o}:{m:02o}:{s:02o}₈","CLOCK_FORMAT_MISMATCH")
    return c,raw,total,day,phase,sub

def validated_sky(x,raw):
    family=x["jovianFamily"]; sky=family["skyPosition"]
    require(family["status"]=="JOVIAN_FAMILY_RUNNING","JOVIAN_FAMILY_HOLD")
    require(sky["schema"]=="A8-CORE21-JOVIAN-SKY-POSITION-V1" and sky["status"]=="JOVIAN_SKY_POSITION_RUNNING","JOVIAN_HOLD")
    require(sky["model"]["sha256"]==MODEL,"JOVIAN_MODEL_SEAL")
    m=sky["mapping"]
    require(m["scale"]=="1/1" and m["automaticRetune"] is False and m["usesABAfterCoordinateTransfer"] is False,"JOVIAN_MAPPING")
    require(frac(sky["modelRawExact"])==raw+frac(m["offsetRawExact"]),"JOVIAN_CARRIER_MISMATCH")
    require(set(sky["lanes"])==set(PERIODS),"JOVIAN_BODY_SET")
    require(type(sky["absoluteMoonPhaseQualified"]) is bool,"PHASE_QUALIFICATION_MISSING")
    lanes={}
    for name,period in PERIODS.items():
        lane=deepcopy(sky["lanes"][name])
        require(lane["body"]==name and str(lane["recurrenceRaw"])==period,"RECURRENCE_"+name)
        require(lane["absoluteMoonPhaseQualified"] is sky["absoluteMoonPhaseQualified"],"PHASE_QUALIFICATION_"+name)
        # Convert the existing exact rational objects to the shared consumer string format.
        for axis in ("xExact","yExact"):
            lane[axis]=str(frac(lane[axis]))
        lanes[name]=lane
    return {**deepcopy(sky),"schema":"A8-CORE21-CONSUMER-JOVIAN-SKY-V1",
            "sourceSchema":sky["schema"],"sourceStatus":sky["status"],"status":"PROJECTING",
            "naturalAuthority":"GANYMEDE","productionAuthority":"NONE",
            "automaticReanchor":False,"scale":"1/1","modelSha256":MODEL,
            "reportSequence":str(x["sequence"]),"lanes":lanes}

def clock_payload(x):
    c,raw,total,day,phase,sub=validate(x)
    clock={"schema":"A8-CORE21-CONSUMER-CLOCK-V1","status":c["status"],
           "naturalAuthority":dict(c["naturalAuthority"]),"dayCount":str(day),
           "dayPhase17":str(phase),"dayPhase17Binary":c["dayPhase17Binary"],
           "exactSubstate":exact(sub),"exactTotalStates":exact(total),"clock":dict(c["clock"]),
           "carrier":{"bank":"C/D","coordinate":"CD_DISCIPLINED_RAW",
                      "runId":x["runId"],"disciplinedRawExact":exact(raw),
                      "reportSequence":str(x["sequence"]),"segment":x["carrierDiscipline"]["segmentNumber"]},
           "clockAuthority":"GANYMEDE","consumerAuthority":"NONE"}
    try:
        sky=validated_sky(x,raw)
        clock["naturalModelRawExact"]=exact(frac(sky["modelRawExact"]))
    except (KeyError,TypeError,ValueError,RuntimeError,ZeroDivisionError):
        # Civil clock remains independent of the optional sky projection.
        pass
    return {"ok":True,"clock":clock,"authorityBoundary":boundary()}

def jovian_payload(x):
    _,raw,_,_,_,_=validate(x)
    sky=validated_sky(x,raw)
    clock=clock_payload(x)["clock"]
    require(frac(clock["naturalModelRawExact"])==frac(sky["modelRawExact"]),"JOVIAN_CLOCK_COORDINATE_MISMATCH")
    return {"ok":True,"schema":"A8-CORE21-CONSUMER-JOVIAN-V1",
            "clock":clock,"jovian":sky,"authorityBoundary":boundary()}

def dispatch(path,x):
    handlers={"/api/core21/clock":clock_payload,"/api/core21/jovian":jovian_payload}
    try:
        if path not in handlers:return 404,{"ok":False,"error":"NOT_FOUND"}
        return 200,handlers[path](x)
    except Exception as e:
        return 503,{"ok":False,"status":"CORE21_CONSUMER_HOLD","error":str(e),"authorityBoundary":boundary()}
