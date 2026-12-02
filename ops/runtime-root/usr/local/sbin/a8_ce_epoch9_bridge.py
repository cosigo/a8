"""Read-only CE Epoch-9 adapter around the tested shadow evidence logic.

No actuator, POST, state-file writes, clock modifications or epoch changes.
Historical CE controls and their guards stay separate.
"""
import copy
import threading
import time
from a8_ce_epoch9_candidate import snapshot, assess

_LOCK = threading.Lock()
_PREVIOUS = None
_PREVIOUS_MONO = None
_CACHED = None
# Monotonic sampling is only for verification of continuing motion, not pace/authority.
MIN_SAMPLE_GAP = 2.0
MAX_SAMPLE_GAP = 120.0


def operating_status():
    global _PREVIOUS, _PREVIOUS_MONO, _CACHED
    with _LOCK:
        now = time.monotonic()
        if _PREVIOUS is not None and now - _PREVIOUS_MONO < MIN_SAMPLE_GAP:
            if _CACHED is not None:
                return copy.deepcopy(_CACHED)
            raise RuntimeError('EPOCH9_OBSERVATION_WARMING_UP')

        current = snapshot()  # only loopback GET and feeder JSON read
        if current.get('readErrors'):
            _PREVIOUS, _PREVIOUS_MONO, _CACHED = current, now, None
            raise RuntimeError('EPOCH9_EVIDENCE_UNREADABLE: ' + ','.join(sorted(current['readErrors'])))

        if (_PREVIOUS is None or _PREVIOUS_MONO is None
                or now - _PREVIOUS_MONO > MAX_SAMPLE_GAP):
            _PREVIOUS, _PREVIOUS_MONO, _CACHED = current, now, None
            raise RuntimeError('EPOCH9_OBSERVATION_WARMING_UP')

        previous = _PREVIOUS
        checks, evidence = assess(previous, current)
        _PREVIOUS, _PREVIOUS_MONO = current, now
        _CACHED = None

        # Stable ratio must be observed between the two samples as well as
        # a stable segment. The trial must not be treated as a sealed calibration.
        previous_source = (previous.get('gearbox') or {}).get('source') or {}
        current_source = (current.get('gearbox') or {}).get('source') or {}
        pcarrier = previous_source.get('carrierDiscipline') or {}
        carrier = current_source.get('carrierDiscipline') or {}
        checks['carrierRatioStable'] = pcarrier.get('ratio') == carrier.get('ratio')

        if not all(checks.values()):
            holds = ','.join(k for k, v in checks.items() if not v)
            raise RuntimeError('EPOCH9_OBSERVATION_HOLD: ' + holds)

        feeder = current.get('feeder') or {}
        cache = current.get('cache') or {}
        disciplined = current_source.get('disciplinedRaw') or {}
        discipline = dict(carrier)
        discipline['liveDisciplinedRaw'] = copy.deepcopy(disciplined)

        result = {
            'schema': 'A8-CE-AB-EPOCH9-OPERATING-V1',
            'status': 'OBSERVATION_PASS',
            'bank': 'A/B',
            'physicalSourceEpoch': '9',
            'naturalRuler': 'EUROPA',
            'discipline': discipline,
            'physical': {
                'raw': str(current_source['RAW_COUNT']),
                'reportSequence': current_source.get('REPORT_SEQUENCE'),
                'sourceEpoch': '9',
                'status': current_source['STATUS'],
            },
            # Existing CE cabinet displays the cache RAW domain; the A/B
            # control pane displays the gearbox physical RAW domain.
            'cabinetPhysicalRaw': str(cache['RAW_COUNT']),
            'cabinetPhysicalStatus': cache['STATUS'],
            'reference': {
                'body': 'EUROPA',
                'role': 'NATURAL_RATE_RULER',
                'crossCarrierReferenceRequired': False,
            },
            'referenceQualification': {
                'status': 'OPERATING_OBSERVATION_ONLY',
                'requalificationRequired': False,
                'historicalReference': {
                    'epoch': '8', 'role': 'SEALED_REFERENCE_ONLY',
                },
            },
            'expectedRatio': None,
            'historicalExpectedRatio': None,
            'feeder': {
                'status': feeder.get('status'),
                'coordinate': feeder.get('coordinate'),
                'physicalSourceEpoch': '9',
                'phaseJump': False,
                'rawRewrite': False,
            },
            'policy': {
                'operatingEpoch': '9',
                'historicalEpoch8': 'SEALED_REFERENCE_ONLY',
                'physicalRawPreserved': True,
                'automaticServo': False,
                'automaticReanchor': False,
                'stageAuthorized': False,
                'reviewAuthorized': False,
                'sealAuthorized': False,
                'commitAuthorized': False,
                'phaseJumpAllowed': False,
                'rawRewriteAllowed': False,
                'coreCarrierTrim': {
                    'numerator': '1', 'denominator': '1', 'status': 'FIXED',
                },
            },
            'control': {
                'stageAvailable': False,
                'reviewAvailable': False,
                'sealAvailable': False,
                'sealStatus': 'LOCKED · EPOCH-9 CONTROL NOT QUALIFIED',
                'stagedProposal': None,
                'reviewedProposal': None,
            },
            'observation': {'checks': checks, 'evidence': evidence},
        }
        _CACHED = result
        return copy.deepcopy(result)
