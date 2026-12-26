#!/usr/bin/env python3
"""Read-only, explicit-window Core21/Core22 UTC comparison recorder."""
import argparse, concurrent.futures, datetime, fcntl, hashlib, json, os, sys, tempfile, time
from fractions import Fraction as F
from pathlib import Path
from urllib.request import urlopen

ROOT=Path.home()/".local/state/a8-successor-witness"
URLS={"CORE21":"http://127.0.0.1:18032/api/core21/status",
      "CORE22":"http://127.0.0.1:18034/api/core22/status"}
DAY=131072
CONVERSION=F(1024,675_000_000_000) # A8 states per conventional nanosecond
MINIMUM=4096
MAX_GAP_NS=180_000_000_000
MAX_BRACKET_NS=2_000_000_000
MAX_STEP_NS=100_000_000
BOOT=Path("/proc/sys/kernel/random/boot_id").read_text().strip()

def require(ok,msg):
    if not ok: raise ValueError(msg)

def exact(v):
    return {"numerator":str(v.numerator),"denominator":str(v.denominator)}

def frac(v):
    return F(int(v["numerator"]),int(v["denominator"]))

def canonical(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()

def sha(v):
    return hashlib.sha256(canonical(v)).hexdigest()

def extract(name,d):
    if name=="CORE21":
        c=d["civilClock"]; g=d["carrierDiscipline"]
        require(d["authority"]=="GANYMEDE" and d["status"]=="CORE21_GANYMEDE_CLOCK_RUNNING","CORE21_HOLD")
        require(c["status"].startswith("CORE21_GANYMEDE_CLOCK_RUNNING"),"CIVIL_HOLD")
        n=c["naturalAuthority"]
        require(n["body"]=="GANYMEDE" and str(n["recurrenceRaw"])=="18866420" and n["normalization"]=="NONE","GANYMEDE_RULER")
        require(g["status"]=="ACTIVE_TRIAL","CD_GEARBOX_HOLD")
        run=d["runId"]
        require(run and run==g["runId"]==c["carrier"]["runId"],"CD_RUN_MISMATCH")
        require("civilAnchor" in c and "rate" in c,"CD_CLOCK_BINDING_MISSING")
        identity={"carrier":"C/D","run":run,"segment":g["segmentNumber"],"anchor":c["civilAnchor"],"rate":c["rate"]}
        sub=frac(c["exactSubstate"]); seq=int(d["sequence"])
    else:
        c=d["commissioningClock"]; g=d["ceRecoveryReview"]
        require(d["schema"]=="A8-CORE22-STATUS-V1" and d["core"]=="CORE22","CORE22_SCHEMA")
        require(d["intakeServiceActive"] is True and d["continuity"]=="OBSERVING","CORE22_HOLD")
        require(d["consumerAuthority"]==c["consumerAuthority"]==c["clockAuthority"]=="NONE","CORE22_AUTHORITY")
        require(d["naturalAuthority"]=="EUROPA" and str(d["naturalRecurrenceRaw"])=="9344598","EUROPA_RULER")
        require(c["status"]=="PROJECTING" and c["rateDomain"]=="AB_DISCIPLINED_RAW","PROJECTION_HOLD")
        require(c["additionalOscillatorCompensation"]=="1/1" and g["status"]=="CURRENT_BINDING_VERIFIED","AB_BINDING")
        require(str(g["physicalSourceEpoch"])==str(d["physicalSourceEpoch"]),"AB_EPOCH_MISMATCH")
        anchor=Path("/var/lib/a8-core22/commissioning-disciplined-anchor-v1.json")
        identity={"carrier":"A/B","epoch":d["physicalSourceEpoch"],"segment":c["carrierSegment"],"compensation":"1/1",
                  "sealedClockAnchorSha256":hashlib.sha256(anchor.read_bytes()).hexdigest()}
        # Preserve exposed binding metadata without depending on changing observations.
        for k in ("anchorSha256","clockAnchorSha256","commissioningAnchorSha256"):
            if k in c: identity[k]=c[k]
        sub=F(int(c["substateNumerator"]),int(c["substateDenominator"]))
        seq=int(c["reportSequence"])
    day=int(c["dayCount"]); phase=int(c["dayPhase17"])
    require(day>=0 and 0<=phase<DAY and 0<=sub<1 and seq>=0,"INVALID_NATIVE_STATE")
    total=day*DAY+phase+sub
    if name=="CORE22": require(total==frac(c["exactTotalStates"]),"EXACT_TOTAL_MISMATCH")
    elif "exactTotalStates" in c: require(total==frac(c["exactTotalStates"]),"EXACT_TOTAL_MISMATCH")
    return {"day":day,"phase":phase,"total":exact(total),"sequence":str(seq),
            "identity":identity,"identitySha256":sha(identity)}

def stamp_valid(p):
    duration=p["mono1"]-p["mono0"]
    return 0<=duration<=MAX_BRACKET_NS and abs((p["wall1"]-p["wall0"])-duration)<=MAX_STEP_NS

def read(name):
    try:
        m0=time.monotonic_ns(); w0=time.time_ns()
        with urlopen(URLS[name],timeout=3) as r: raw=r.read(4_000_001)
        w1=time.time_ns(); m1=time.monotonic_ns()
        require(len(raw)<=4_000_000,"OVERSIZED_RESPONSE")
        p={"wall0":w0,"wall1":w1,"mono0":m0,"mono1":m1}
        require(stamp_valid(p),"REQUEST_BRACKET_OR_CLOCK_STEP")
        p.update(extract(name,json.loads(raw)))
        p["payloadSha256"]=hashlib.sha256(raw).hexdigest()
        p["bootId"]=BOOT
        return {"point":p}
    except Exception as e: return {"error":str(e)}

def capture():
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        return dict(zip(URLS,pool.map(read,URLS)))

def mid(p,k):
    return F(p[k+"0"]+p[k+"1"],2)

def compare(base,last,p):
    if p["bootId"]!=base["bootId"]: raise ValueError("HOST_REBOOT")
    require(p["identitySha256"]==base["identitySha256"],"NATIVE_BINDING_CHANGED")
    require(int(p["sequence"])>int(last["sequence"]),"REPORT_NOT_ADVANCING")
    require(frac(p["total"])>=frac(last["total"]),"NATIVE_REGRESSION")
    dt=mid(p,"mono")-mid(last,"mono"); dw=mid(p,"wall")-mid(last,"wall")
    require(0<dt<=MAX_GAP_NS,"OBSERVATION_GAP")
    require(dw>0 and abs(dw-dt)<=MAX_STEP_NS,"HOST_WALL_CLOCK_STEP")
    elapsed=mid(p,"wall")-mid(base,"wall")
    expected=elapsed*CONVERSION
    actual=frac(p["total"])-frac(base["total"])
    require(expected>0 and actual>=0,"INVALID_ADVANCE")
    residual=actual-expected
    return {"nativeAdvance":exact(actual),"utcExpected":exact(expected),
            "residualA8":exact(residual),"residualConventionalSeconds":exact(residual*F(675,1024)),
            "elapsedUtcNs":exact(elapsed),
            "ppm":exact(residual/expected*1_000_000) if min(actual,expected)>=MINIMUM else None,
            "requestBracketScaleNs":exact(F(base["mono1"]-base["mono0"]+p["mono1"]-p["mono0"],2))}

def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def append(path,record,prev=None):
    record["previousSha256"]=prev["recordSha256"] if prev else None
    record["recordSha256"]=sha(record)
    with path.open("ab") as f:
        f.write(canonical(record)+b"\n"); f.flush(); os.fsync(f.fileno())

def validate_record(r):
    h=r["recordSha256"]; require(sha({k:v for k,v in r.items() if k!="recordSha256"})==h,"JOURNAL_RECORD_HASH_MISMATCH")
    return r

def firstlast(path):
    with path.open("rb") as f:
        first=validate_record(json.loads(f.readline()))
        f.seek(0,2); end=f.tell()
        require(end>0,"EMPTY_JOURNAL")
        f.seek(end-1); require(f.read(1)==b"\n","INCOMPLETE_JOURNAL_RECORD")
        pos=end-1; tail=b""
        while pos:
            n=min(pos,8192); pos-=n; f.seek(pos); chunk=f.read(n)
            k=chunk.rfind(b"\n")
            if k>=0: tail=chunk[k+1:]+tail; break
            tail=chunk+tail
        last=validate_record(json.loads(tail))
    return first,last

def active():
    pointer=ROOT/"current"
    if not pointer.exists(): return None
    name=pointer.read_text().strip()
    require(name.startswith("window-") and Path(name).name==name,"BAD_WINDOW_POINTER")
    return ROOT/name/"evidence.jsonl"

def fmt(x,places=6):
    if x is None: return "ACCUMULATING"
    return f"{float(frac(x)):+.{places}f}"

def report(path):
    first,last=firstlast(path)
    print("WINDOW:",path.parent)
    print("START:",first["capturedUtcLabel"],"| LAST:",last["capturedUtcLabel"])
    for name in URLS:
        w=last["cores"][name]
        if not w["valid"]: print(name,"INVALID ·",w["reason"]); continue
        p=w["point"]; m=w.get("measurement")
        print(name,"OBSERVING",f"DAY {p['day']} PHASE {p['phase']}","SEQ",p["sequence"])
        if m:
            print("  NATIVE:",fmt(m["nativeAdvance"]),"UTC EXPECTED:",fmt(m["utcExpected"]),
                  "RESIDUAL A8 s:",fmt(m["residualA8"]),
                  "CONVENTIONAL s:",fmt(m["residualConventionalSeconds"]),"ppm:",fmt(m["ppm"],3))
    a,b=(last["cores"][n] for n in URLS)
    if a["valid"] and b["valid"]:
        print("CORE22 - CORE21 SAMPLED PHASE A8 s:",fmt(exact(frac(b["point"]["total"])-frac(a["point"]["total"]))))
        ma=a.get("measurement"); mb=b.get("measurement")
        if ma and mb and ma["ppm"] is not None and mb["ppm"] is not None:
            ra=frac(ma["nativeAdvance"])/frac(ma["elapsedUtcNs"])
            rb=frac(mb["nativeAdvance"])/frac(mb["elapsedUtcNs"])
            print("CORE22 RELATIVE TO CORE21 ppm (independent UTC observation intervals):",fmt(exact((rb/ra-1)*1_000_000),3))
    print("EXTERNAL HOST UTC COMPARISON ONLY · NOT CERTIFIED UTC")
    print("JOURNAL HEAD SHA256:",last["recordSha256"])

def start():
    require(active() is None,"WINDOW EXISTS · STOP EXPLICITLY FIRST")
    values=capture()
    require(all("point" in v for v in values.values()),"BOTH CORES REQUIRED: "+str({k:v.get("error") for k,v in values.items()}))
    folder=Path(tempfile.mkdtemp(prefix="window-",dir=ROOT))
    path=folder/"evidence.jsonl"
    record={"schema":"A8-SUCCESSOR-UTC-RECORDER-V1","capturedUtcLabel":utc(),"kind":"START",
            "utcRole":"HOST_REALTIME_EXTERNAL_COMPARISON_ONLY","authority":"NONE",
            "cores":{k:{"valid":True,"point":v["point"]} for k,v in values.items()}}
    append(path,record)
    tmp=ROOT/".current.tmp"; tmp.write_text(folder.name+"\n"); tmp.replace(ROOT/"current")
    report(path)

def sample():
    path=active()
    if not path: print("NO ACTIVE WINDOW"); return
    base,last=firstlast(path)
    if not any(v["valid"] for v in last["cores"].values()): print("WINDOW INVALID · NO AUTOMATIC REZERO"); return
    values=capture()
    record={"schema":"A8-SUCCESSOR-UTC-RECORDER-V1","capturedUtcLabel":utc(),"kind":"SAMPLE","cores":{}}
    for k,v in values.items():
        old=last["cores"][k]
        if not old["valid"]: record["cores"][k]=old; continue
        try:
            require("point" in v,v.get("error","SOURCE_UNAVAILABLE"))
            p=v["point"]; m=compare(base["cores"][k]["point"],old["point"],p)
            record["cores"][k]={"valid":True,"point":p,"measurement":m}
        except Exception as e: record["cores"][k]={"valid":False,"reason":str(e),"lastGoodPoint":old["point"],"rejected":v}
    append(path,record,last); report(path)

def verify(path):
    prev=None; count=0
    with path.open("rb") as f:
        for line in f:
            require(line.endswith(b"\n"),"INCOMPLETE_RECORD")
            r=validate_record(json.loads(line))
            require(r["previousSha256"]==prev,"CHAIN_MISMATCH")
            prev=r["recordSha256"]; count+=1
    require(count>0,"EMPTY_JOURNAL"); print("PASS · JOURNAL CHAIN",count,"RECORDS · HEAD",prev)

def selftest():
    p={"bootId":"boot","identitySha256":"a","sequence":"1","total":exact(F(131070)),
       "wall0":0,"wall1":0,"mono0":0,"mono1":0}
    q={**p,"sequence":"2","total":exact(F(131070)+F(60_000_000_000)*CONVERSION),
       "wall0":60_000_000_000,"wall1":60_000_000_000,"mono0":60_000_000_000,"mono1":60_000_000_000}
    assert frac(compare(p,p,q)["residualA8"])==0 and compare(p,p,q)["ppm"] is None
    e=2_700_000_000_000; end={**q,"total":exact(F(131070+4096)),"wall0":e,"wall1":e,"mono0":e,"mono1":e}
    last={**q,"wall0":e-60_000_000_000,"wall1":e-60_000_000_000,"mono0":e-60_000_000_000,"mono1":e-60_000_000_000,"sequence":"9"}
    end["sequence"]="10"; assert frac(compare(p,last,end)["ppm"])==0
    for change in ({"bootId":"other"},{"identitySha256":"other"},{"sequence":"1"},{"wall1":61_000_000_000},{"mono0":200_000_000_000,"mono1":200_000_000_000}):
        try: compare(p,p,{**q,**change})
        except ValueError: pass
        else: raise AssertionError(change)
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/"journal"; a={"kind":"START"}; append(path,a); b={"kind":"SAMPLE"}; append(path,b,a)
        assert firstlast(path)==(a,b); verify(path)
        with path.open("ab") as f: f.write(b"{")
        try: firstlast(path)
        except ValueError: pass
        else: raise AssertionError("TORN JOURNAL")
    print("PASS · exact UTC conversion, day rollover, ppm threshold, continuity guards and journal integrity")

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("action",choices=["self-test","probe","start","sample","status","stop","verify"]); args=parser.parse_args()
    if args.action=="self-test": selftest(); return
    if args.action=="probe":
        values=capture()
        print(json.dumps(values,indent=2))
        require(all("point" in v for v in values.values()),"LIVE PROBE FAILED"); return
    ROOT.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (ROOT/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.action=="start": start()
        elif args.action=="sample": sample()
        else:
            p=active()
            if not p: print("NO ACTIVE WINDOW"); return
            if args.action=="status": report(p)
            elif args.action=="verify": verify(p)
            elif args.action=="stop":
                verify(p); (p.parent/"closed.json").write_text(json.dumps({"closedUtcLabel":utc(),"reason":"OPERATOR_STOP"})+"\n")
                (ROOT/"current").unlink(); print("STOPPED · EVIDENCE PRESERVED:",p)
if __name__=="__main__":
    try: main()
    except Exception as e: print("FAIL ·",e,file=sys.stderr); sys.exit(1)
