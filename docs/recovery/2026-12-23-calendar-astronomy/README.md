# A8 Calendar and Astronomy Milestone

Release: 2026-12-23

## Preserved architecture

- 360 structured calendar days.
- Five Gold Days in ordinary years.
- Six Gold Days in Cycle D.
- Four-year recurrence: 1461 days.
- Europa and Ganymede retain their separate natural authorities.
- No clock or carrier calibration changes.

## Calendar astronomy

- Corrected all 43 original astronomical event date assignments.
- Removed the historical 11-day presentation discrepancy.
- Shared canonical register containing 83 records.
- Added primary 2027 astronomical predictions.
- Added Wilson's Week conjunctions, meteor activity and lunar phases.
- Sealed 149 primary lunar phase predictions spanning 2026–2028.
- Continuous lunar interpolation across the annual calendar seam.
- External predictions are evidence only.
- No external runtime dependency.

## Wilson's Week presentation

- Existing artwork preserved independently on both calendars.
- Small astronomical star markers with existing event popup.
- Structured calendar collapsed behind an optional browse button.
- Automatic return to the structured calendar at North Day 1.

## Verification

- Lunar schedule mathematics and coverage tests passed.
- Ordinary and leap-year Gold Day coverage passed.
- Four-year stale phase schedule reuse blocked.
- JavaScript syntax checks passed on both calendar pages.
- Live release hashes verified.
- Browser presentation and physical observations remain separately qualified.
- Moving-body coordinates for new events remain pending where indicated.

## Recovery

Pre-installation rollback directories on Trade:

/var/backups/a8-astronomy-2027-before-n1_6n5by
/var/backups/a8-gold-day-stars-before-tqi6g984
/var/backups/a8-wilson-month-browser-before-rivb5s_8

Core20 and Core21 production services were not restarted.
Core22 remains a paused commissioning successor.
