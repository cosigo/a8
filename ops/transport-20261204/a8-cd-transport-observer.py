#!/usr/bin/env python3
"""Trade-only C/D SSH management observer. Never actuates C/D or A8 clocks."""
import json
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = 'http://127.0.0.1:18023/api/ce/core20-service/wan-transport/status'
STATE = Path('/var/lib/a8-cd-transport-observer/state.json')
GRACE = 200  # conventional host duration for operations, not an A8 ruler


def ce_status():
    req = urllib.request.Request(URL, headers={
        'X-A8-CE-Control': '1', 'Accept': 'application/json'
    })
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            if r.status != 200:
                return None, 'HTTP %s' % r.status
            d = json.loads(r.read(100000))
        if d.get('ok') is not True or (d.get('transport') or {}).get('schema') != 'A8-CE-WAN-TRANSPORT-V1':
            return None, 'UNEXPECTED CE SCHEMA'
        cd = (d['transport'].get('cd') or {})
        if cd.get('bank') != 'CD':
            return None, 'INVALID C/D BANK'
        return cd, None
    except Exception as e:
        return None, type(e).__name__


def banner():
    try:
        with socket.create_connection(('127.0.0.1', 22070), timeout=4) as s:
            s.settimeout(4)
            raw = s.recv(128)
        return raw.startswith(b'SSH-2.0-'), 'SSH BANNER' if raw.startswith(b'SSH-2.0-') else 'WRONG BANNER'
    except Exception as e:
        return False, type(e).__name__


def load():
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def store(s):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    t = STATE.with_suffix('.tmp')
    with t.open('w') as f:
        json.dump(s, f, sort_keys=True)
        f.write('\n')
    os.replace(t, STATE)


def main():
    now = time.time()
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    st = load()
    prior_down = st.get('down_since')
    if st.get('boot') != boot or (isinstance(prior_down, (int, float)) and now < prior_down):
        st = {'boot': boot, 'down_since': None}
    cd, ce_err = ce_status()
    reachable, banner_result = banner()
    port = ((cd or {}).get('ports') or {}).get('22070') or {}
    ce_ok = (cd is not None and cd.get('state') == 'LISTENING'
             and cd.get('complete') is True and cd.get('unsafeOwners') == []
             and port.get('state') == 'LISTENING'
             and port.get('safeOwner') is True)
    owner = port.get('pid')
    if reachable and ce_ok:
        st['down_since'] = None
        st['last_healthy'] = now
        store(st)
        print('C/D MANAGEMENT HEALTHY · CE=LISTENING safe_owner_pid=%s · %s · NO ACTION' % (owner, banner_result))
        return
    if reachable:
        # Cannot claim a failure when the end-to-end SSH banner works.
        st['down_since'] = None
        store(st)
        print('C/D MANAGEMENT REACHABLE · CE STATUS UNCERTAIN (%s) · NO ACTION' % (ce_err or cd.get('state')))
        return
    # A failure of the end-to-end banner is recorded; CE ownership is diagnostic only.
    if st.get('down_since') is None:
        st['down_since'] = now
    age = max(0, now - st['down_since'])
    store(st)
    if age < GRACE:
        print('C/D MANAGEMENT UNREACHABLE · %s · %.0fs / %ss grace · CE=%s · OBSERVE ONLY' %
              (banner_result, age, GRACE, 'LISTENING' if ce_ok else ce_err or 'NOT READY'))
    else:
        print('C/D MANAGEMENT OUTAGE >=200s · %s · %.0fs · CE=%s · OBSERVE ONLY · NO RESET' %
              (banner_result, age, 'LISTENING' if ce_ok else ce_err or 'NOT READY'))


if __name__ == '__main__':
    main()
