#!/usr/bin/env python3
"""A8 A/B reverse-SSH guardian. Host-time transport monitor, never an A8 ruler."""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = 'http://127.0.0.1:'
CE_STATUS = BASE + '18023/api/ce/core20-service/wan-transport/status'
CE_RESET = BASE + '18023/api/ce/core20-service/wan-transport/reset'
SNAP = BASE + '28788/snapshot'
STREAM = BASE + '28789/health'
STATE = Path('/var/lib/a8-ab-transport-guardian/state.json')
GRACE = 200                    # operational host seconds, NOT A8 clock time
COOLDOWN = 900                 # 15 minutes
MAX_HOURLY = 2
MAX_DAILY = 4


def call(url, method='GET', payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method=method,
        headers={'X-A8-CE-Control':'1','Accept':'application/json',
                 'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=3.5) as r:
            raw=r.read(131072)
            return r.status, json.loads(raw), None
    except urllib.error.HTTPError as e:
        raw=e.read(131072)
        try:
            return e.code, json.loads(raw), None
        except Exception:
            return e.code, None, 'non-JSON HTTP error'
    except Exception as e:
        return None, None, type(e).__name__


def recognized(code, value):
    # 503 with a JSON body may be a qualified discipline hold, NOT a dead SSH tunnel.
    return code in (200, 503) and isinstance(value, dict)


def safe_to_reset(ab):
    if not isinstance(ab,dict): return False
    policy=ab.get('policy') or {}
    if (ab.get('bank')!='AB' or ab.get('complete') is not True
        or ab.get('resetAvailable') is not True
        or ab.get('state')!='LISTENING'
        or ab.get('unsafeOwners')!=[]
        or policy.get('action')!='TRADE_SIDE_REVERSE_FORWARD_SESSION_RETIREMENT_ONLY'
        or policy.get('core20Action')!='NONE'
        or policy.get('core21Action')!='NONE'
        or policy.get('carrierRateAction')!='NONE'
        or policy.get('phaseAction')!='NONE'
        or policy.get('sshServiceRestart') is not False
        or policy.get('remotePiRestart') is not False):
        return False
    p=ab.get('ports') or {}
    for port in ('22072','28788','28789'):
        item=p.get(port) or {}
        if (item.get('state')!='LISTENING'
            or item.get('safeOwner') is not True
            or not isinstance(item.get('pid'),int)):
            return False
    return True


def save(st):
    STATE.parent.mkdir(mode=0o700,exist_ok=True)
    temp=STATE.with_suffix('.tmp')
    with temp.open('w') as f:
        json.dump(st,f,sort_keys=True)
        f.write('\n')
    os.replace(temp,STATE)


def main():
    now=time.time()
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    try:
        st=json.loads(STATE.read_text())
    except (FileNotFoundError,ValueError):
        st={}
    if st.get('boot')!=boot:
        st['boot']=boot
        st['down_since']=None  # fresh 200-second grace after a Trade reboot
    attempts=[float(x) for x in st.get('attempts',[]) if 0<=now-float(x)<86400]
    st['attempts']=attempts

    sn,sd,se=call(SNAP)
    hn,hd,he=call(STREAM)
    # If at least one Pi application replies with valid JSON, do not assume
    # that the SSH transport is dead. This includes a 503 discipline hold.
    reply=recognized(sn,sd) or recognized(hn,hd)
    if reply:
        st['down_since']=None
        st['suspect_owners']=None
        source=(hd or {}).get('source') or {}
        if not source.get('REPORT_SEQUENCE'):
            source=sd or {}
        epoch=source.get('SOURCE_EPOCH')
        seq=source.get('REPORT_SEQUENCE')
        prior=st.get('last_seq')
        advancing=(epoch is not None and seq is not None and prior is not None
                   and str(epoch)==str(prior[0]) and int(seq)>int(prior[1]))
        if epoch is not None and seq is not None:
            st['last_seq']=[epoch,seq]
        save(st)
        print('A/B TRANSPORT RESPONDING · snapshot_HTTP=%s stream_HTTP=%s'
              ' · source_epoch=%s raw=%s sequence=%s · data_advance=%s · NO RESET' %
              (sn,hn,epoch,source.get('RAW_COUNT'),seq,
               'YES' if advancing else 'NOT_YET_PROVEN'))
        return

    if st.get('down_since') is None or now < st['down_since']:
        st['down_since']=now
        # Pin the actual old SSH owner PIDs at the start of failure.
        # Never retire fresh replacement owners that appear later.
        cs,cd,_=call(CE_STATUS)
        ab=((cd or {}).get('transport') or {}).get('ab')
        st['suspect_owners']=(sorted(ab.get('ownerPids',[]))
            if cs==200 and safe_to_reset(ab) else None)
    elapsed=now-st['down_since']
    print('A/B TRANSPORT UNREACHABLE · snapshot=%s/%s stream=%s/%s'
          ' · observed_failure=%.0fs · grace=%ss' %
          (sn,se,hn,he,elapsed,GRACE))
    if elapsed < GRACE:
        save(st)
        return

    print('A/B HOLD · 200-SECOND GRACE EXPIRED · CE GUARDS REQUIRED')
    if attempts and (now-attempts[-1] < COOLDOWN):
        print('A/B HOLD · COOLDOWN · NO RESET')
        save(st);return
    if sum(now-t<3600 for t in attempts)>=MAX_HOURLY or len(attempts)>=MAX_DAILY:
        print('A/B HOLD · DAILY/HOURLY RESET LIMIT · NO RESET')
        save(st);return

    # Re-probe both endpoints immediately before deciding to retire a session.
    ps,pd,_=call(SNAP)
    ph,hd,_=call(STREAM)
    if recognized(ps,pd) or recognized(ph,hd):
        st['down_since']=None
        save(st)
        print('A/B RECOVERED DURING PRECHECK · NO RESET')
        return

    cs,cd,ce=call(CE_STATUS)
    ab=((cd or {}).get('transport') or {}).get('ab')
    if cs!=200 or not (cd or {}).get('ok') or not safe_to_reset(ab):
        save(st)
        print('A/B HOLD · CE SESSION OWNERSHIP NOT QUALIFIED · NO RESET'
              ' · ce_HTTP=%s error=%s' % (cs,ce))
        return
    if st.get('suspect_owners') is None or sorted(ab.get('ownerPids',[]))!=st['suspect_owners']:
        st['down_since']=now   # restart grace when owners change
        st['suspect_owners']=sorted(ab.get('ownerPids',[]))
        save(st)
        print('A/B HOLD · SESSION OWNERS CHANGED SINCE FAILURE · REARM 200s GRACE · NO RESET')
        return

    # CE itself owns the retirement operation and repeats its safety checks.
    # No direct kill/ssh.service/Arduino/Pi/Core20/Core21 operation here.
    attempts.append(now)  # charge attempt *before* POST, even if it fails
    st['attempts']=attempts
    save(st)
    rc,rd,re=call(CE_RESET,'POST',{
        'bank':'AB','confirm':'RESET A/B TRANSPORT'
    })
    if rc==200 and (rd or {}).get('ok') is True:
        print('A/B CE RESET REQUEST SUCCEEDED · A/B SSH OWNERS ONLY')
    else:
        print('A/B CE RESET REQUEST FAILED / UNCONFIRMED · http=%s error=%s'
              ' · cooldown retained' % (rc,re))


if __name__=='__main__':
    main()
