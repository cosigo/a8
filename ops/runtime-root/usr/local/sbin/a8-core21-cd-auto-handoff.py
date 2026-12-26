#!/usr/bin/env python3

import copy
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.request

from fractions import Fraction
from pathlib import Path


STATE_DIR = Path("/var/lib/a8-core21")

LATEST = STATE_DIR / "latest-cd.json"
HANDOFF = STATE_DIR / "civil-handoff.json"
SEALS = STATE_DIR / "cd-run-handoff-seals"

SHADOW_URL = (
    "http://127.0.0.1:18027/api/shadow/ghost"
)

CORE21_URL = (
    "http://127.0.0.1:18032/api/core21/status"
)

CORE21_SERVICE = "a8-core21.service"

POLL_SECONDS = 0.75

EXPECTED_DISCIPLINE_SCHEMA = (
    "A8-GHOST-CARRIER-DISCIPLINE-V2"
)

EXPECTED_CIVIL_SCHEMA = (
    "A8-CORE21-GANYMEDE-CIVIL-HANDOFF-V1"
)


def say(msg):
    print(msg, flush=True)


def load_json(path):
    with open(
        path,
        "r",
        encoding="utf-8",
    ) as f:
        return json.load(f)


def get_json(url):
    with urllib.request.urlopen(
        url,
        timeout=3,
    ) as r:
        return json.load(r)


def frac(obj):
    return Fraction(
        int(obj["numerator"]),
        int(obj["denominator"]),
    )


def sha256(path):
    h = hashlib.sha256()

    with open(path, "rb") as f:
        for block in iter(
            lambda:
                f.read(1024 * 1024),
            b"",
        ):
            h.update(block)

    return h.hexdigest()


def systemctl(action):
    subprocess.run(
        [
            "/usr/bin/systemctl",
            action,
            CORE21_SERVICE,
        ],
        check=True,
    )


def atomic_text(path, text):
    st = path.stat()

    tmp = Path(
        str(path) + ".auto-handoff.tmp"
    )

    with open(
        tmp,
        "w",
        encoding="utf-8",
    ) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())

    os.chown(
        tmp,
        st.st_uid,
        st.st_gid,
    )

    os.chmod(
        tmp,
        st.st_mode & 0o7777,
    )

    os.replace(
        tmp,
        path,
    )

    fd = os.open(
        path.parent,
        os.O_DIRECTORY,
    )

    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def restore_bytes(source, target):
    data = source.read_bytes()

    if target.exists():
        st = target.stat()
    else:
        st = source.stat()

    tmp = Path(
        str(target) + ".restore.tmp"
    )

    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

    os.chown(
        tmp,
        st.st_uid,
        st.st_gid,
    )

    os.chmod(
        tmp,
        st.st_mode & 0o7777,
    )

    os.replace(
        tmp,
        target,
    )


def unique_seal():
    stamp = time.strftime(
        "%Y%m%dT%H%M%SZ",
        time.gmtime(),
    )

    p = (
        SEALS
        /
        (
            "cd-run-handoff-"
            + stamp
        )
    )

    i = 0

    while p.exists():
        i += 1
        p = (
            SEALS
            /
            (
                "cd-run-handoff-"
                + stamp
                + "-"
                + str(i)
            )
        )

    p.mkdir(
        parents=True,
        exist_ok=False,
    )

    return p


def write_json(path, obj):
    with open(
        path,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            obj,
            f,
            indent=2,
            sort_keys=True,
        )
        f.write("\n")


def ensure_false(obj, key):
    if obj.get(key) is not False:
        raise RuntimeError(
            "FORBIDDEN_TRUE:"
            + key
        )


def verify_candidate(
    shadow,
    latest,
    handoff,
):
    if shadow.get("ok") is not True:
        raise RuntimeError(
            "SHADOW_ENDPOINT_NOT_OK"
        )

    ghost = (
        shadow.get("ghost")
        or {}
    )

    if (
        ghost.get("schema")
        != "A8-GHOST-SHADOW-V1"
    ):
        raise RuntimeError(
            "SHADOW_SCHEMA_MISMATCH"
        )

    if (
        ghost.get("linkStatus")
        != "RECEIVING"
    ):
        raise RuntimeError(
            "SHADOW_NOT_RECEIVING"
        )

    old_run = str(
        latest.get("runId")
    )

    new_run = str(
        ghost.get("runId")
    )

    if not old_run or not new_run:
        raise RuntimeError(
            "RUN_ID_MISSING"
        )

    if old_run == new_run:
        return None

    old_cd = (
        latest.get(
            "carrierDiscipline"
        )
        or {}
    )

    new_cd = (
        ghost.get(
            "carrierDiscipline"
        )
        or {}
    )

    if (
        old_cd.get("schema")
        != EXPECTED_DISCIPLINE_SCHEMA
    ):
        raise RuntimeError(
            "OLD_DISCIPLINE_SCHEMA_MISMATCH"
        )

    if (
        new_cd.get("schema")
        != EXPECTED_DISCIPLINE_SCHEMA
    ):
        raise RuntimeError(
            "NEW_DISCIPLINE_SCHEMA_MISMATCH"
        )

    if (
        old_cd.get("role")
        != "OSCILLATOR_COMPENSATION_ONLY"
    ):
        raise RuntimeError(
            "OLD_DISCIPLINE_ROLE_INVALID"
        )

    if (
        new_cd.get("role")
        != "OSCILLATOR_COMPENSATION_ONLY"
    ):
        raise RuntimeError(
            "NEW_DISCIPLINE_ROLE_INVALID"
        )

    if (
        str(old_cd.get("runId"))
        != old_run
    ):
        raise RuntimeError(
            "OLD_CARRIER_RUN_MISMATCH"
        )

    if (
        str(new_cd.get("runId"))
        != new_run
    ):
        raise RuntimeError(
            "NEW_CARRIER_RUN_MISMATCH"
        )

    old_segment = int(
        old_cd["segmentNumber"]
    )

    new_segment = int(
        new_cd["segmentNumber"]
    )

    if (
        new_segment
        != old_segment + 1
    ):
        raise RuntimeError(
            "SEGMENT_NOT_SUCCESSOR:"
            f"{old_segment}->{new_segment}"
        )

    old_ratio = (
        old_cd.get("ratio")
        or {}
    )

    new_ratio = (
        new_cd.get("ratio")
        or {}
    )

    if (
        str(old_ratio.get("numerator"))
        != str(new_ratio.get("numerator"))
        or
        str(old_ratio.get("denominator"))
        != str(new_ratio.get("denominator"))
    ):
        raise RuntimeError(
            "OSCILLATOR_RATIO_CHANGED"
        )

    R = frac(old_ratio)

    if R <= 0:
        raise RuntimeError(
            "INVALID_OSCILLATOR_RATIO"
        )

    for key in (
        "writesArduino",
        "writesRecorder",
        "writesCore20",
        "writesJovianGovernor",
        "usesUTC",
        "usesHostTimeForPace",
    ):
        ensure_false(
            new_cd,
            key,
        )

    if (
        new_cd.get(
            "automaticReanchor"
        )
        is not False
    ):
        raise RuntimeError(
            "AUTOMATIC_REANCHOR_ENABLED"
        )

    old_physical = int(
        latest["physicalRaw"]
    )

    old_anchor_raw = int(
        old_cd["physicalAnchorRaw"]
    )

    new_anchor_raw = int(
        new_cd["physicalAnchorRaw"]
    )

    new_physical = int(
        ghost["rawCount"]
    )

    if (
        new_anchor_raw
        <= old_physical
    ):
        raise RuntimeError(
            "NEW_ANCHOR_NOT_AFTER_OLD_ACCEPTED_RAW:"
            f"{new_anchor_raw}<="
            f"{old_physical}"
        )

    if (
        new_physical
        < new_anchor_raw
    ):
        raise RuntimeError(
            "NEW_PHYSICAL_BEFORE_NEW_ANCHOR"
        )

    old_A = frac(
        old_cd[
            "disciplinedAnchor"
        ]
    )

    old_current_expected = (
        old_A
        +
        (
            old_physical
            -
            old_anchor_raw
        )
        *
        R
    )

    old_current_actual = frac(
        latest["disciplinedRaw"]
    )

    if (
        old_current_expected
        != old_current_actual
    ):
        raise RuntimeError(
            "OLD_DISCIPLINED_LINE_INVALID"
        )

    expected_new_anchor = (
        old_A
        +
        (
            new_anchor_raw
            -
            old_anchor_raw
        )
        *
        R
    )

    actual_new_anchor = frac(
        new_cd[
            "disciplinedAnchor"
        ]
    )

    if (
        expected_new_anchor
        != actual_new_anchor
    ):
        raise RuntimeError(
            "DISCIPLINED_SEAM_NOT_CONTINUOUS"
        )

    new_current_expected = (
        actual_new_anchor
        +
        (
            new_physical
            -
            new_anchor_raw
        )
        *
        R
    )

    new_current_actual = frac(
        ghost[
            "disciplinedRaw"
        ]
    )

    if (
        new_current_expected
        != new_current_actual
    ):
        raise RuntimeError(
            "NEW_DISCIPLINED_LINE_INVALID"
        )

    if (
        handoff.get("schema")
        != EXPECTED_CIVIL_SCHEMA
    ):
        raise RuntimeError(
            "CIVIL_HANDOFF_SCHEMA_INVALID"
        )

    if (
        handoff.get("status")
        != "ESTABLISHED"
    ):
        raise RuntimeError(
            "CIVIL_HANDOFF_NOT_ESTABLISHED"
        )

    hc = (
        handoff.get("carrier")
        or {}
    )

    if (
        str(hc.get("runId"))
        != old_run
    ):
        raise RuntimeError(
            "CIVIL_HANDOFF_NOT_ON_OLD_RUN"
        )

    if (
        hc.get("bank")
        != "ARDUINO_C_D"
    ):
        raise RuntimeError(
            "CIVIL_HANDOFF_BANK_INVALID"
        )

    if (
        hc.get("coordinate")
        !=
        "C_D_OSCILLATOR_COMPENSATED_PHYSICAL_RAW"
    ):
        raise RuntimeError(
            "CIVIL_HANDOFF_COORDINATE_INVALID"
        )

    if (
        hc.get("disciplineRole")
        != "OSCILLATOR_COMPENSATION_ONLY"
    ):
        raise RuntimeError(
            "CIVIL_HANDOFF_ROLE_INVALID"
        )

    natural = (
        handoff.get(
            "naturalAuthority"
        )
        or {}
    )

    if (
        natural.get("body")
        != "GANYMEDE"
    ):
        raise RuntimeError(
            "AUTHORITY_NOT_GANYMEDE"
        )

    if (
        str(
            natural.get(
                "recurrenceRaw"
            )
        )
        != "18866420"
    ):
        raise RuntimeError(
            "GANYMEDE_RECURRENCE_CHANGED"
        )

    if (
        natural.get(
            "normalization"
        )
        != "NONE"
    ):
        raise RuntimeError(
            "GANYMEDE_NORMALIZATION_CHANGED"
        )

    old_nat = (
        latest.get(
            "naturalAuthority"
        )
        or {}
    )

    if (
        old_nat.get("body")
        != "GANYMEDE"
        or
        str(
            old_nat.get(
                "recurrenceRaw"
            )
        )
        != "18866420"
        or
        old_nat.get(
            "normalization"
        )
        != "NONE"
    ):
        raise RuntimeError(
            "OLD_CORE21_AUTHORITY_INVALID"
        )

    return {
        "oldRunId":
            old_run,

        "newRunId":
            new_run,

        "oldSegment":
            old_segment,

        "newSegment":
            new_segment,

        "oldAcceptedPhysicalRaw":
            old_physical,

        "newPhysicalAnchorRaw":
            new_anchor_raw,

        "newObservedPhysicalRaw":
            new_physical,

        "ratio": {
            "numerator":
                str(
                    old_ratio[
                        "numerator"
                    ]
                ),

            "denominator":
                str(
                    old_ratio[
                        "denominator"
                    ]
                ),
        },

        "disciplinedSeam":
            "EXACT_CONTINUITY_PROVEN",

        "naturalAuthority":
            "GANYMEDE",

        "recurrenceRaw":
            "18866420",

        "normalization":
            "NONE",
    }


def replace_handoff_run(
    old_run,
    new_run,
):
    raw = HANDOFF.read_text(
        encoding="utf-8"
    )

    if raw.count(old_run) != 1:
        raise RuntimeError(
            "OLD_RUN_OCCURRENCE_NOT_UNIQUE_IN_HANDOFF"
        )

    before = json.loads(raw)

    changed = raw.replace(
        old_run,
        new_run,
        1,
    )

    after = json.loads(changed)

    expected = copy.deepcopy(
        before
    )

    expected[
        "carrier"
    ][
        "runId"
    ] = new_run

    if after != expected:
        raise RuntimeError(
            "HANDOFF_CHANGE_NOT_RUN_ID_ONLY"
        )

    atomic_text(
        HANDOFF,
        changed,
    )


def rollback(seal):
    say(
        "CORE21 AUTO-HANDOFF · "
        "ROLLBACK TO PRE-HANDOFF STATE"
    )

    try:
        systemctl("stop")
    except Exception:
        pass

    before_handoff = (
        seal
        / "civil-handoff.before.json"
    )

    before_latest = (
        seal
        / "latest-cd.before.json"
    )

    if before_handoff.exists():
        restore_bytes(
            before_handoff,
            HANDOFF,
        )

    if before_latest.exists():
        restore_bytes(
            before_latest,
            LATEST,
        )

    systemctl("start")


def perform_handoff(
    shadow,
    latest,
    handoff,
    proof,
):
    seal = unique_seal()

    before_handoff_raw = (
        HANDOFF.read_bytes()
    )

    before_latest_raw = (
        LATEST.read_bytes()
    )

    (
        seal
        / "civil-handoff.before.json"
    ).write_bytes(
        before_handoff_raw
    )

    (
        seal
        / "latest-cd.before.json"
    ).write_bytes(
        before_latest_raw
    )

    write_json(
        seal
        / "shadow-candidate.json",
        shadow,
    )

    write_json(
        seal
        / "continuity-proof.json",
        proof,
    )

    write_json(
        seal
        / "manifest.json",
        {
            "schema":
                "A8-CORE21-C-D-AUTO-HANDOFF-V1",

            "status":
                "PREPARED",

            "oldRunId":
                proof["oldRunId"],

            "newRunId":
                proof["newRunId"],

            "oldSegment":
                proof["oldSegment"],

            "newSegment":
                proof["newSegment"],

            "civilAnchorChange":
                False,

            "oscillatorRatioChange":
                False,

            "ganymedeChange":
                False,

            "hostElapsedTimeManufactured":
                False,

            "utcUsedForPace":
                False,

            "physicalOdometerContinuity":
                True,

            "disciplinedCoordinateContinuity":
                True,
        },
    )

    old_run = proof[
        "oldRunId"
    ]

    new_run = proof[
        "newRunId"
    ]

    say(
        "CORE21 AUTO-HANDOFF · "
        f"{old_run} -> {new_run}"
    )

    committed = False

    try:
        systemctl("stop")

        replace_handoff_run(
            old_run,
            new_run,
        )

        # The old accepted state is already sealed.
        # Remove only the live pathname so Core21 starts
        # with latest=None and may accept the explicitly
        # authorized new recorder lineage.
        LATEST.unlink()

        systemctl("start")

        deadline = (
            time.monotonic()
            + 20.0
        )

        accepted = None

        while (
            time.monotonic()
            < deadline
        ):
            if LATEST.exists():
                try:
                    d = load_json(
                        LATEST
                    )

                    if (
                        str(
                            d.get(
                                "runId"
                            )
                        )
                        == new_run
                        and
                        int(
                            (
                                d.get(
                                    "carrierDiscipline"
                                )
                                or {}
                            ).get(
                                "segmentNumber"
                            )
                        )
                        == proof[
                            "newSegment"
                        ]
                    ):
                        accepted = d
                        break

                except Exception:
                    pass

            time.sleep(0.25)

        if accepted is None:
            raise RuntimeError(
                "NEW_CORE21_STATE_NOT_ACCEPTED_WITHIN_20S"
            )

        if (
            str(
                (
                    accepted.get(
                        "carrierDiscipline"
                    )
                    or {}
                ).get(
                    "runId"
                )
            )
            != new_run
        ):
            raise RuntimeError(
                "NEW_ACCEPTED_CARRIER_RUN_MISMATCH"
            )

        accepted_nat = (
            accepted.get(
                "naturalAuthority"
            )
            or {}
        )

        if (
            accepted_nat.get(
                "body"
            )
            != "GANYMEDE"
            or
            str(
                accepted_nat.get(
                    "recurrenceRaw"
                )
            )
            != "18866420"
            or
            accepted_nat.get(
                "normalization"
            )
            != "NONE"
        ):
            raise RuntimeError(
                "NEW_ACCEPTED_AUTHORITY_INVALID"
            )

        status = None

        status_deadline = (
            time.monotonic()
            + 10.0
        )

        while (
            time.monotonic()
            < status_deadline
        ):
            try:
                s = get_json(
                    CORE21_URL
                )

                if (
                    s.get("status")
                    ==
                    "CORE21_GANYMEDE_CLOCK_RUNNING"
                    and
                    s.get("authority")
                    == "GANYMEDE"
                    and
                    str(
                        (
                            (
                                s.get(
                                    "civilClock"
                                )
                                or {}
                            ).get(
                                "carrier"
                            )
                            or {}
                        ).get(
                            "runId"
                        )
                    )
                    == new_run
                ):
                    status = s
                    break

            except Exception:
                pass

            time.sleep(0.50)

        if status is None:
            raise RuntimeError(
                "NEW_CORE21_STATUS_NOT_HEALTHY_WITHIN_10S"
            )

        shutil.copy2(
            HANDOFF,
            seal
            / "civil-handoff.after.json",
        )

        shutil.copy2(
            LATEST,
            seal
            / "latest-cd.after.json",
        )

        write_json(
            seal
            / "core21-status.after.json",
            status,
        )

        manifest = load_json(
            seal
            / "manifest.json"
        )

        manifest[
            "status"
        ] = "COMMITTED"

        manifest[
            "oldLatestSha256"
        ] = sha256(
            seal
            / "latest-cd.before.json"
        )

        manifest[
            "newLatestSha256"
        ] = sha256(
            seal
            / "latest-cd.after.json"
        )

        manifest[
            "oldHandoffSha256"
        ] = sha256(
            seal
            / "civil-handoff.before.json"
        )

        manifest[
            "newHandoffSha256"
        ] = sha256(
            seal
            / "civil-handoff.after.json"
        )

        write_json(
            seal
            / "manifest.json",
            manifest,
        )

        committed = True

        say(
            "CORE21 AUTO-HANDOFF · "
            "COMMITTED · "
            f"RUN {old_run}"
            f" -> {new_run} · "
            f"SEGMENT "
            f"{proof['oldSegment']}"
            f" -> "
            f"{proof['newSegment']}"
        )

        say(
            "CORE21 AUTO-HANDOFF · "
            "SEALED · "
            + str(seal)
        )

    except Exception:
        if not committed:
            rollback(seal)

        raise


def main():
    SEALS.mkdir(
        parents=True,
        exist_ok=True,
    )

    say(
        "CORE21 C/D AUTO-HANDOFF MANAGER START"
    )

    announced = None
    failed_run = None

    while True:
        try:
            if (
                not LATEST.exists()
                or
                not HANDOFF.exists()
            ):
                time.sleep(
                    POLL_SECONDS
                )
                continue

            shadow = get_json(
                SHADOW_URL
            )

            latest = load_json(
                LATEST
            )

            handoff = load_json(
                HANDOFF
            )

            ghost = (
                shadow.get("ghost")
                or {}
            )

            live_run = str(
                ghost.get("runId")
            )

            core_run = str(
                latest.get("runId")
            )

            identity = (
                live_run,
                core_run,
                (
                    ghost.get(
                        "carrierDiscipline"
                    )
                    or {}
                ).get(
                    "segmentNumber"
                ),
            )

            if identity != announced:
                say(
                    "CORE21 AUTO-HANDOFF STATE · "
                    f"SHADOW={live_run} · "
                    f"CORE21={core_run} · "
                    "SEGMENT="
                    + str(
                        identity[2]
                    )
                )

                announced = identity

            if live_run == core_run:
                failed_run = None

                time.sleep(
                    POLL_SECONDS
                )
                continue

            if live_run == failed_run:
                time.sleep(
                    POLL_SECONDS
                )
                continue

            # Give Shadow a moment to settle onto the complete
            # new discipline record after the remote manager's
            # recorder-run transition.
            time.sleep(1.0)

            shadow = get_json(
                SHADOW_URL
            )

            latest = load_json(
                LATEST
            )

            handoff = load_json(
                HANDOFF
            )

            proof = verify_candidate(
                shadow,
                latest,
                handoff,
            )

            if proof is None:
                time.sleep(
                    POLL_SECONDS
                )
                continue

            perform_handoff(
                shadow,
                latest,
                handoff,
                proof,
            )

        except Exception as exc:
            try:
                shadow_now = get_json(
                    SHADOW_URL
                )

                failed_run = str(
                    (
                        shadow_now.get(
                            "ghost"
                        )
                        or {}
                    ).get(
                        "runId"
                    )
                )
            except Exception:
                pass

            say(
                "CORE21 AUTO-HANDOFF · "
                "FAIL_CLOSED · "
                + repr(exc)
            )

        time.sleep(
            POLL_SECONDS
        )


if __name__ == "__main__":
    main()
