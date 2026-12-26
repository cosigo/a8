
"""Read-only receiver for the already-disciplined A/B stream.

Host timers supervise connection freshness only.
They never contribute to astronomical or civil progression.
"""

import json
import time
import threading
from urllib.request import urlopen

URL="http://127.0.0.1:28789/stream"
MAX_AGE=1.5

class Receiver:

    def __init__(self,validate):

        self.validate=validate
        self.condition=threading.Condition()
        self.version=0
        self.sample=None
        self.sample_time=None
        self.error=None
        self.last_good=None

        threading.Thread(
            target=self.run,
            name="core22-disciplined-carrier",
            daemon=True
        ).start()

    def fail(self,reason):

        with self.condition:

            self.sample=None
            self.error=str(reason)
            self.version+=1
            self.condition.notify_all()

    def publish(self,sample):

        with self.condition:

            old=self.last_good

            if old is not None:

                same=(
                    sample["epoch"]==old["epoch"]
                    and sample["segment"]==old["segment"]
                )

                if same:

                    if (
                        sample["sequence"]<old["sequence"]
                        or sample["physical"]<old["physical"]
                        or sample["disciplined"]<old["disciplined"]
                    ):
                        raise RuntimeError(
                            "PERSISTENT_CARRIER_REGRESSION"
                        )

                    if sample["sequence"]==old["sequence"]:

                        if sample!=old:
                            raise RuntimeError(
                                "DUPLICATE_SEQUENCE_MISMATCH"
                            )

                        return

            self.last_good=sample
            self.sample=sample
            self.sample_time=time.monotonic()
            self.error=None
            self.version+=1
            self.condition.notify_all()

    def get(self):

        with self.condition:

            self.condition.wait_for(
                lambda:
                    self.sample is not None
                    or self.error is not None,
                timeout=3
            )

            if self.error is not None:
                raise RuntimeError(self.error)

            if self.sample is None:
                raise RuntimeError("CARRIER_STREAM_NOT_READY")

            if (
                time.monotonic()-self.sample_time
                > MAX_AGE
            ):
                raise RuntimeError("CARRIER_STREAM_STALE")

            return dict(self.sample)

    def generation(self):

        with self.condition:
            return self.version

    def wait_change(self,version,timeout):

        with self.condition:

            self.condition.wait_for(
                lambda:self.version!=version,
                timeout=timeout
            )

    def run(self):

        while True:

            try:

                with urlopen(URL,timeout=2) as r:

                    if (
                        r.headers.get_content_type()
                        != "text/event-stream"
                    ):
                        raise RuntimeError(
                            "CARRIER_STREAM_CONTENT_TYPE"
                        )

                    ready=False
                    event=""
                    data=[]

                    for raw in r:

                        line=raw.decode().rstrip("\r\n")

                        if line.startswith("event:"):
                            event=line[6:].strip()

                        elif line.startswith("data:"):
                            data.append(line[5:].strip())

                        elif not line:

                            if event and data:

                                payload=json.loads(
                                    "\n".join(data)
                                )

                                if event=="ready":

                                    if (
                                        payload.get("schema")
                                        != "A8-PHYSICAL-RAW-STREAM-V2"
                                    ):
                                        raise RuntimeError(
                                            "CARRIER_STREAM_SCHEMA"
                                        )

                                    ready=True

                                elif event=="physical-raw":

                                    if not ready:
                                        raise RuntimeError(
                                            "CARRIER_READY_REQUIRED"
                                        )

                                    sample=self.validate(payload)

                                    self.publish(sample)

                                else:

                                    raise RuntimeError(
                                        "CARRIER_EVENT_"+event
                                    )

                            event=""
                            data=[]

                raise RuntimeError("CARRIER_STREAM_CLOSED")

            except Exception as exc:

                self.fail(exc)

                # Reconnection delay only.
                time.sleep(0.25)

_lock=threading.Lock()
_receiver=None

def shared(validate):

    global _receiver

    with _lock:

        if _receiver is None:
            _receiver=Receiver(validate)

        return _receiver
