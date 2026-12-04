# A8 Labs · Transport resilience · 2026-12-04

Source-only archival copy from the verified live Trade installation.
Git is a historical record, **not** an A8 runtime or astronomical authority.

## A/B · Europa
- Reverse-SSH guardian (one-minute timer): health via forwarded snapshot and stream.
- 200-second *host operational* outage grace; CE-only A/B transport reset after
  rechecks, unchanged verified SSH owner PIDs and CE safety policy.
- 15-minute cooldown, at most two attempted resets/hour and four/day.
- HTTP 503/JSON discipline holds are not classified as a dead SSH tunnel.

## C/D · Ganymede
- Independent one-minute management-tunnel observer using CE read-only status
  and SSH banner on local port 22070.
- 200-second host operational outage indication. **No automated C/D reset.**

## SSH liveness
- Server policy installed for user `greg`:
  `ClientAliveInterval 20`, `ClientAliveCountMax 2`.
- The full production `sshd_config` and SSH identities are deliberately
  not published to Git.

## Verified off-server recovery evidence
- Trade baseline: `20261202-232051Z`.
- Verified addendum: `ADDENDA/transport-guardians-20261204T011545Z.tar.gz`.
- Addendum SHA256: `54424d6467a2febe2505d2f21b6a538d8d810fd365d4eda7b2f6018c210a8c52`.
- Dell addendum verification reported PASS; original backup unchanged.
- Addendum remains in Trade/Dell backups, **not Git**.

## Recovery boundary
- Git archival publication must never deploy to live paths or operate clocks,
  carriers, Core20/21/22, C/D, natural moon models, rate, phase, or RAW.
- Do not apply these files as a blind rollback; use current runtime evidence,
  a separate qualified change, and the matching backup addendum.
