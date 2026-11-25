"""Release-1999 wire oracle and unambiguous RRC setup presence rules."""
import copy

STANDARD = '3GPP TS 25.331 V3.21.0 Release 1999'


def selected_setup(type_name, value):
    if type_name == 'RRCConnectionSetup':
        return value
    if type_name == 'DL-CCCH-Message' and value['message'][0] == 'rrcConnectionSetup':
        if 'integrityCheckInfo' in value:
            raise ValueError('RRC CONNECTION SETUP shall not be integrity protected')
        return value['message'][1]
    return None


def validate_setup(type_name, value, data, bits, schema_release=None):
    selected = selected_setup(type_name, value)
    if selected is None:
        return None
    if selected[0] != 'r3' or schema_release in ('r11', 'r14'):
        if schema_release not in ('r11', 'r14', 'r19'):
            raise ValueError('Default setup generation is Release 3 only; select --rrc-release r19 for a later branch')
        from generator_pkg.setup import release_body, timing_diagnostics
        branch, _ = release_body(selected)
        timing = timing_diagnostics(type_name, value)
        if timing['status'] == 'fail':
            raise ValueError('Inconsistent initial DPCH timing: ' + ', '.join(timing['errors']))
        if schema_release in ('r11', 'r14'):
            return {'critical_extension': branch}
        return {'standard': '3GPP TS 25.331 V19.0.1', 'release': 'r19',
                'critical_extension': branch, 'scope': 'R19 ASN.1 and explicit first-RL DPCH timing'}
    if selected[1].get('laterNonCriticalExtensions') is not None:
        raise ValueError('Strict Release 3 setup forbids laterNonCriticalExtensions, including v4b0/R4 per-RL cell identity')
    body = selected[1]['rrcConnectionSetup-r3']
    initial = body['initialUE-Identity']
    if initial[0] == 'imsi' and len(initial[1]) > 15:
        raise ValueError('An IMSI in a generated setup may contain at most 15 digits')
    common = body.get('dl-CommonInformation', {})
    dpch = common.get('dl-DPCH-InfoCommon', {})
    mode = dpch.get('modeSpecificInfo')
    if mode and mode[0] == 'fdd' and 'dl-rate-matching-restriction' in mode[1]:
        raise ValueError('Release 3 section 8.6.6.28 sets INVALID_CONFIGURATION when DL rate-matching restriction is present; omit this IE')
    outer_mode = common.get('modeSpecificInfo')
    if outer_mode and outer_mode[0] == 'fdd' and outer_mode[1].get('tx-DiversityMode') == 'noDiversity':
        for link in body.get('dl-InformationPerRL-List', []):
            each = link.get('dl-DPCH-InfoPerRL')
            if each and each[0] == 'fdd' and 'closedLoopTimingAdjMode' in each[1]:
                raise ValueError('Closed-loop timing adjustment is conditional on transmit diversity and must be absent with noDiversity')
    from generator_pkg.setup import timing_diagnostics
    timing = timing_diagnostics('RRCConnectionSetup', selected)
    if timing and timing['status'] == 'fail':
        raise ValueError('Initial Release 3 DPCH timing is incomplete/inconsistent: ' +
                         ', '.join(timing['errors']) + '; set --dpch-offset-chips to the actual NodeB offset')
    # The historical namespace is isolated from the R19 runtime namespace.
    import rrc_r3_ref
    schema = rrc_r3_ref.R3Ref_Class_definitions
    if type_name == 'RRCConnectionSetup':
        reference = rrc_r3_ref.R3Ref_PDU_definitions.RRCConnectionSetup
    else:
        reference = schema.DL_CCCH_Message
    reference.reset_val()
    try:
        reference.set_val(copy.deepcopy(value))
        encoded = reference.to_uper()
        refbits = reference._to_per_ws().get_bl()
    except Exception as error:
        raise ValueError('Setup is not compatible with the original Release-1999 schema: ' + str(error)[:400]) from error
    if encoded != data or refbits != bits:
        raise ValueError('R19 and original Release-1999 schemas disagree on setup bits/bytes')
    return {'standard': STANDARD, 'release': 'r3', 'later_extensions': False,
            'reference_uper_match': True, 'reference_bits': refbits,
            'enhanced_dtx_drx': 'absent (R7 feature)',
            'basic_utran_drx_coefficient': body['utran-DRX-CycleLengthCoeff'],
            'conditional_rules': ['no setup integrity protection', 'no R4+ noncritical extensions',
                                  'no R3 DL rate-matching restriction', 'consistent explicit initial DPCH timing'],
            'scope': 'Historical ASN.1/wire and listed presence rules; UE/RF/context interoperability is not asserted'}
