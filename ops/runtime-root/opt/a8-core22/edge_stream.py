"""Core22 shared read-only native edge stream.

Host scheduling observes carrier-derived states.
It never generates or advances those states.
"""

import json
import threading
import time

from fractions import Fraction
from consumer_api import clock_payload

DAY=131072

def build_edge(clock):

    q=clock["exactTotalStates"]
    total=Fraction(int(q["numerator"]),int(q["denominator"]))

    whole=total.numerator//total.denominator
    day,phase=divmod(whole,DAY)

    if day!=int(clock["dayCount"]):
        raise RuntimeError("EDGE_DAY_MISMATCH")

    if phase!=int(clock["dayPhase17"]):
        raise RuntimeError("EDGE_PHASE_MISMATCH")

    return {
        "schema":"A8-CORE22-CLOCK-EDGE-V1",
        "sequence":str(whole),
        "totalState":str(whole),
        "dayCount":str(day),
        "dayPhase17":str(phase),
        "dayPhase17Binary":f"{phase:017b}",
        "clock":clock["clock"],
        "carrier":clock["carrier"],
        "authority":"NONE",
        "qualification":"COMMISSIONING_ONLY",
        "consumerAuthority":"NONE"
    }

def with_delta(edge,previous):

    out=dict(edge)
    delta=int(edge["totalState"])-int(previous)

    if delta<=0:
        raise RuntimeError("NON_ADVANCING_EDGE")

    out["deltaStates"]=str(delta)
    out["observedGap"]=delta>1

    return out

class Publisher:

    def __init__(self,snapshot):

        self.snapshot=snapshot
        self.condition=threading.Condition()
        self.subscribers=0
        self.version=0
        self.edge=None
        self.error=None

        threading.Thread(
            target=self.run,
            daemon=True
        ).start()

    def subscribe(self):

        with self.condition:

            if self.subscribers==0:
                self.edge=None
                self.error=None
                self.version+=1

            self.subscribers+=1
            self.condition.notify_all()

    def unsubscribe(self):

        with self.condition:

            self.subscribers=max(0,self.subscribers-1)
            self.condition.notify_all()

    def wait(self,version,timeout=5):

        with self.condition:

            self.condition.wait_for(
                lambda:self.version!=version,
                timeout=timeout
            )

            return self.version,self.edge,self.error

    def run(self):

        previous=None
        last_advance=None

        while True:

            with self.condition:

                while not self.subscribers:
                    previous=None
                    last_advance=None
                    self.condition.wait()

            from commissioning import disciplined_clock

            generation=disciplined_clock.stream_generation()

            try:

                c=clock_payload(self.snapshot())["clock"]
                edge=build_edge(c)

                current=int(edge["totalState"])

                if previous is not None and current<previous:
                    raise RuntimeError("CIVIL_STATE_REGRESSION")

                now=time.monotonic()

                if previous is None or current>previous:
                    last_advance=now

                if last_advance is not None and now-last_advance>4:
                    raise RuntimeError("CARRIER_ADVANCE_WATCHDOG_HOLD")

                with self.condition:

                    if (
                        self.edge is None or
                        current!=previous or
                        self.error is not None
                    ):
                        self.edge=edge
                        self.error=None
                        self.version+=1
                        self.condition.notify_all()

                previous=current

            except Exception as exc:

                with self.condition:

                    message=str(exc)

                    if self.error!=message or self.edge is not None:
                        self.edge=None
                        self.error=message
                        self.version+=1
                        self.condition.notify_all()

            # Wake on incoming physical carrier reports.
            # Timeout supervises liveness only.
            disciplined_clock.wait_for_stream_change(
                generation,
                timeout=0.25
            )

_lock=threading.Lock()
_publisher=None

def publisher(snapshot):

    global _publisher

    with _lock:

        if _publisher is None:
            _publisher=Publisher(snapshot)

        return _publisher

def send_event(handler,event,payload,event_id=None):

    lines=[]

    if event_id is not None:
        lines.append("id: "+str(event_id))

    lines.append("event: "+event)

    lines.append(
        "data: "+json.dumps(
            payload,
            separators=(",",":"),
            ensure_ascii=False
        )
    )

    body=("\n".join(lines)+"\n\n").encode()

    handler.wfile.write(body)
    handler.wfile.flush()

def serve_edges(handler,snapshot):

    pub=publisher(snapshot)
    pub.subscribe()

    try:

        deadline=time.monotonic()+5
        version=-1

        while True:

            version,edge,error=pub.wait(version,1)

            if error:
                return handler.respond(503,{
                    "ok":False,
                    "status":"CORE22_HOLD",
                    "error":error
                })

            if edge is not None:
                break

            if time.monotonic()>deadline:
                return handler.respond(503,{
                    "ok":False,
                    "status":"CORE22_EDGE_NOT_READY"
                })

        handler.send_response(200)
        handler.send_header("Content-Type","text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control","no-store")
        handler.send_header("Connection","close")
        handler.end_headers()

        handler.close_connection=True

        previous=int(edge["totalState"])

        send_event(handler,"ready",{
            "schema":"A8-CORE22-CLOCK-EDGE-STREAM-V1",
            "authority":"NONE",
            "qualification":"COMMISSIONING_ONLY",
            "snapshot":edge
        })

        while True:

            next_version,edge,error=pub.wait(version,5)

            if next_version==version:

                handler.wfile.write(b": heartbeat\n\n")
                handler.wfile.flush()
                continue

            version=next_version

            if error:

                send_event(handler,"hold",{
                    "status":"CORE22_HOLD",
                    "reason":error
                })

                return

            if edge is None:
                continue

            current=int(edge["totalState"])

            if current<previous:
                send_event(handler,"hold",{
                    "status":"CORE22_HOLD",
                    "reason":"STREAM_STATE_REGRESSION"
                })
                return

            if current==previous:
                continue

            payload=with_delta(edge,previous)

            send_event(
                handler,"a8-edge",payload,
                event_id=edge["sequence"]
            )

            previous=current

    except (BrokenPipeError,ConnectionResetError):

        return

    finally:

        pub.unsubscribe()
