"""Core22 CE recovery register. Observation only."""

import hashlib
import json
from pathlib import Path

WITNESS=Path(
    "/var/lib/a8-core22/gearbox-witness-v1.json"
)

WITNESS_SHA=(
    "64dc09b6374479d2f746e00be90a271819"
    "91c2b956b2185d04680ea6450400d5"
)

def evaluate(snapshot,witness):
    cc=snapshot.get("commissioningClock",{})
    reason=str(cc.get("reason",""))

    epoch=int(snapshot["physicalSourceEpoch"])
    reference_epoch=int(witness["physicalSourceEpoch"])
    reference_segment=int(witness["gearboxSegment"])

    out={
        "schema":"A8-CORE22-CE-RECOVERY-REGISTER-V1",
        "status":"REVIEW_REQUIRED",
        "physicalSourceEpoch":epoch,
        "physicalLineageSegment":
            snapshot.get("physicalLineageSegment"),
        "referenceGearboxSegment":reference_segment,
        "activeGearboxSegment":cc.get("carrierSegment"),
        "additionalOscillatorCompensation":"1/1",
        "automaticReanchor":False,
        "recoveryCommitAuthorized":False,
        "productionAuthority":"NONE",
        "controls":"LOCKED",
        "reason":reason
    }

    intake=str(snapshot.get("intakeStatus",""))

    if intake.startswith("HOLD_"):
        out["status"]="PHYSICAL_CONTINUITY_HOLD"
        out["reason"]=intake

    elif epoch!=reference_epoch:
        out["status"]="PHYSICAL_EPOCH_REVIEW_REQUIRED"

    elif snapshot.get("intakeServiceActive") is not True:
        out["status"]="PAUSED"

    elif intake!="OBSERVING":
        out["status"]="PHYSICAL_SOURCE_UNAVAILABLE"

    elif cc.get("status")=="PROJECTING":
        if cc.get("carrierSegment")==reference_segment:
            out["status"]="CURRENT_BINDING_VERIFIED"
        else:
            out["status"]="GEARBOX_HANDOFF_REVIEW_REQUIRED"

    elif reason in (
        "SEGMENT_CHANGE_REQUIRES_REVIEW",
        "GEARBOX_RATIO_CHANGED"
    ):
        out["status"]="GEARBOX_HANDOFF_REVIEW_REQUIRED"

    elif reason=="EPOCH_CHANGE_REQUIRES_REVIEW":
        out["status"]="PHYSICAL_EPOCH_REVIEW_REQUIRED"

    else:
        out["status"]="PROJECTION_HOLD"

    return out

def status(snapshot):
    try:
        raw=WITNESS.read_bytes()

        if hashlib.sha256(raw).hexdigest()!=WITNESS_SHA:
            raise RuntimeError("GEARBOX_WITNESS_SEAL_FAILURE")

        witness=json.loads(raw)

        if witness["schema"]!="A8-CORE22-GEARBOX-WITNESS-V1":
            raise RuntimeError("GEARBOX_WITNESS_SCHEMA_FAILURE")

        return evaluate(snapshot,witness)

    except Exception as exc:
        return {
            "schema":"A8-CORE22-CE-RECOVERY-REGISTER-V1",
            "status":"HOLD",
            "reason":str(exc),
            "recoveryCommitAuthorized":False,
            "productionAuthority":"NONE",
            "controls":"LOCKED"
        }
