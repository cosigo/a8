# A8 Jovian Coordinate Refinement
## 2026-12-20

Status: Installed and operationally verified.

### Natural recurrence preservation

| Body | Recurrence RAW |
|---|---:|
| Io | 4650745 |
| Europa | 9344598 |
| Ganymede | 18866420 |
| Callisto | 44245909 |

No recurrence normalization, averaging or retuning.

### Held-out astronomical witness comparison

| Body | Original RMS | Corrected RMS |
|---|---:|---:|
| Io | 6.419546 | 1.773425 |
| Europa | 9.128120 | 2.537074 |
| Ganymede | 13.286347 | 8.692966 |
| Callisto | 33.831617 | 2.198251 |

Combined RMS reduction: approximately 75 percent.

External astronomical data was used for offline coordinate
validation only. No external ephemeris runtime dependency.

Absolute astronomical phase qualification remains unestablished.

### Coordinate release

- Exact Q16 full-recurrence closure for all four moons.
- Corrected model SHA256:
  23f807e98a41e69192d609839b5a1504000e58907383adc6a90c4891757f09b6
- Moons, Europa and Ganymede share the corrected geometry.
- Original model and handoff evidence preserved.
- Core21 integrity verified following installation.
- Core21 civil clock continuity passed.
- Core20 service PID unchanged.
- No clock, calendar or Ardilla configuration correction.

### Native simulator

- One step equals 4096 native A8 seconds.
- Conversion uses exact Core20 natural RAW per Sun return.
- Frozen reference, reversible advance and retard.
- Return to LIVE verified in browser.
- No writes to operational clock or carrier.
- Existing accelerated viewing mode retained.

Known minor presentation issue:
the hour-step panel's inactive label can say LIVE when
the separate accelerated simulation mode is selected.
The main mode banner remains correct.

### Engineering boundary

Nature disciplines the instrument.
The instrument does not retune Nature.

Breaking Babylon Bonds.
