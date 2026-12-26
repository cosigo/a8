#!/usr/bin/env python3
"""Read-only successor witness presentation; preview mode serves the sealed Shadow candidates."""
import argparse, fcntl, hashlib, importlib.util, json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit
sys.dont_write_bytecode=True
RECORDER=Path("/usr/local/sbin/a8-successor-recorder-v1.py")
RECORDER_SHA="fa21a5a8dc8f95bb6240c8332d1837be93af81e9601958944d1a29e9862fe3d1"
API="/api/shadow/successor-witness"
INDEX_SHA="574d0d6bdb8d5a6df438135a076f3652e28b7dd4daef52c43bd36240adc1d860"
INSPECTION_SHA="c0fcb3a36830065b75d303461017a777fa8785cdda68a70e1c8006a812415a54"
def guard(path,expected):
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=expected:raise RuntimeError("SEAL MISMATCH: "+str(path))
    return data

def load_recorder():
    guard(RECORDER,RECORDER_SHA)
    spec=importlib.util.spec_from_file_location("a8_recorder",RECORDER)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod

def recorded(rec):
    out={"schema":"A8-SUCCESSOR-WITNESS-PRESENTATION-V1","readOnly":True,
         "authority":"NONE","usesUTCForPace":False,"state":"NO ACTIVE WINDOW"}
    if not (rec.ROOT/".lock").exists():return out
    with (rec.ROOT/".lock").open("rb") as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        p=rec.active()
        if not p:return out
        first,last=rec.firstlast(p)
    # Use evidence label only for viewing freshness, never clock progression.
    from datetime import datetime, timezone
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(last["capturedUtcLabel"])).total_seconds()
    stale=age<0 or age>180
    valid=[k for k,v in last["cores"].items() if v["valid"]]
    out["state"]="STALE / CLOCK LABEL INVALID" if stale else ("RECORDING · READ ONLY" if len(valid)==2 else "REVIEW REQUIRED · WINDOW NOT REZEROED")
    out["window"]={"id":p.parent.name,"startUtc":first["capturedUtcLabel"],"lastUtc":last["capturedUtcLabel"],
                   "ageSeconds":round(age,1),"headSha256":last["recordSha256"],
                   "integrity":"FIRST_AND_LAST_RECORD_HASHES_VERIFIED"}
    out["cores"]={}
    for k,v in last["cores"].items():
        point=v.get("point") if v["valid"] else v.get("lastGoodPoint")
        m=v.get("measurement")
        row={"valid":v["valid"],"status":("STALE · LAST RECORD" if stale else "OBSERVING") if v["valid"] else "INVALID · "+v["reason"]}
        if point:
            row.update({key:point[key] for key in ("day","phase","total","sequence","identitySha256")})
        if m:
            row["exactMeasurement"]=m
            row["display"]={k:rec.fmt(m[v],3 if k=="ppm" else 6) for k,v in
                {"actual":"nativeAdvance","expected":"utcExpected","residual":"residualA8","legacy":"residualConventionalSeconds","ppm":"ppm"}.items()}
        out["cores"][k]=row
    if len(valid)==2:
        a,b=(last["cores"][k] for k in ("CORE21","CORE22"))
        out["pair"]={"phaseA8":rec.fmt(rec.exact(rec.frac(b["point"]["total"])-rec.frac(a["point"]["total"]))),"ppm":"ACCUMULATING"}
        ma,mb=a.get("measurement"),b.get("measurement")
        if ma and mb and ma["ppm"] is not None and mb["ppm"] is not None:
            ra=rec.frac(ma["nativeAdvance"])/rec.frac(ma["elapsedUtcNs"])
            rb=rec.frac(mb["nativeAdvance"])/rec.frac(mb["elapsedUtcNs"])
            result=rec.exact((rb/ra-1)*1_000_000)
            out["pair"].update(ppm=rec.fmt(result,3),ppmExact=result)
    return out


def serve(preview=False):
    recorder=load_recorder()
    pages={}
    routes={}
    if preview:
        root=Path(__file__).resolve().parent
        index=guard(root/"a8-shadow-index-core21-core22.html",INDEX_SHA)
        inspection=guard(root/"a8-shadow-inspection-core21-core22.html",INSPECTION_SHA)
        pages={"/":index,"/index.html":index,"/inspection.html":inspection}
        routes={
          "/api/shadow/ab-pi":"http://127.0.0.1:28789/health",
          "/api/shadow/ghost":"http://127.0.0.1:18027/api/shadow/ghost",
          "/api/shadow/core21":"http://127.0.0.1:18032/api/core21/status",
          "/api/shadow/core21-edges":"http://127.0.0.1:18032/api/core21/edges",
          "/api/shadow/core22":"http://127.0.0.1:18034/api/core22/status",
          "/api/shadow/core22-edges":"http://127.0.0.1:18034/api/core22/edges",
        }
    class Handler(BaseHTTPRequestHandler):
        def reply(self,status,body,kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            path=urlsplit(self.path).path
            if path==API:
                try:
                    body=json.dumps(recorded(recorder)).encode()
                except Exception:
                    self.reply(503,b'{"error":"RECORDER_READ_UNAVAILABLE"}');return
                self.reply(200,body);return
            if path in pages:
                self.reply(200,pages[path],"text/html; charset=utf-8");return
            if preview and path=="/core22.html":
                self.send_response(302);self.send_header("Location","https://shadow.cosigo.io/core22.html");self.end_headers();return
            if path not in routes:
                self.send_error(404);return
            streaming=path.endswith("-edges")
            try:
                upstream=urlopen(routes[path],timeout=12 if streaming else 3)
            except HTTPError as e:
                self.reply(e.code,b'{"error":"UPSTREAM_HTTP"}');return
            except OSError:
                self.reply(503,b'{"error":"UPSTREAM_UNAVAILABLE"}');return
            with upstream:
                if not streaming:
                    try:body=upstream.read()
                    except OSError:
                        self.reply(503,b'{"error":"UPSTREAM_READ_FAILED"}');return
                    self.reply(upstream.status,body);return
                if "text/event-stream" not in upstream.headers.get("Content-Type",""):
                    self.reply(502,b'{"error":"NOT_NATIVE_EDGE_STREAM"}');return
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                try:
                    while True:
                        chunk=upstream.read1(4096)
                        if not chunk:break
                        self.wfile.write(chunk);self.wfile.flush()
                except (OSError,ConnectionResetError):pass
        def do_POST(self):self.send_error(405)
        do_PUT=do_PATCH=do_DELETE=do_HEAD=do_POST
        def log_message(self,*args):pass
    port=18051 if preview else 18043
    print("PRIVATE SHADOW PREVIEW" if preview else "READ-ONLY WITNESS PRESENTATION", "· 127.0.0.1:"+str(port),flush=True)
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("action",choices=["probe","serve","preview"])
    a=ap.parse_args()
    if a.action=="probe":print(json.dumps(recorded(load_recorder()),indent=2))
    else:serve(a.action=="preview")
