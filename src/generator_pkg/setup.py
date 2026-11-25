"""RRC setup release selection and FDD timing controls."""
import copy

from generator_pkg.identity import unsigned_identifier


def add_setup_arguments(parser):
    parser.add_argument('--dpch-offset-chips',
        help='FDD DPCH default offset in chips: 0..306688, multiple of 512; also sets first RL frame offset')
    parser.add_argument('--rrc-release', choices=['r3', 'r11', 'r14', 'r19'],
        help='Setup defaults to strict R3. Select r11 or r14 for historical wire validation or r19 for later setup.')
    parser.add_argument('--cell-identity',
        help='Not a Release-3 setup IE; configure the cell identity in SIB3 instead')


def setup_options(args):
    return {key: getattr(args, key) for key in ('dpch_offset_chips', 'rrc_release', 'cell_identity')
            if getattr(args, key, None) is not None}


def setup_value(type_name, value):
    if type_name == 'RRCConnectionSetup':
        return value
    if type_name == 'DL-CCCH-Message' and value['message'][0] == 'rrcConnectionSetup':
        return value['message'][1]
    return None


def release_body(value):
    if value[0] == 'r3':
        return 'r3', value[1]['rrcConnectionSetup-r3']
    current = value[1]['criticalExtensions']
    while isinstance(current, tuple) and current[0] == 'criticalExtensions':
        current = current[1]
    if not isinstance(current, tuple):
        raise ValueError('Unknown future RRCConnectionSetup critical extension')
    release, fields = current
    name = 'rrcConnectionSetup-' + release
    if name not in fields:
        raise ValueError('The selected RRCConnectionSetup release has no known explicit IE body')
    return release, fields[name]


def first_dpch(link):
    choice = link.get('dl-dpchInfo')
    if choice:
        return choice[1] if choice[0] == 'dl-DPCH-InfoPerRL' else None
    return link.get('dl-DPCH-InfoPerRL')


def with_setup_options(obj, value, rrc_release=None, dpch_offset_chips=None, cell_identity=None):
    changed = copy.deepcopy(value)
    selected = setup_value(obj._name, changed)
    if selected is None:
        raise ValueError('RRC setup options require RRCConnectionSetup or its DL-CCCH-Message container')
    release, body = release_body(selected)
    info = {}
    if rrc_release not in ('r11', 'r14', 'r19') and (release != 'r3' or rrc_release not in (None, 'r3')):
        raise ValueError('Default setup generation is Release 3 only; select --rrc-release r19 for a later branch')
    if rrc_release is not None:
        info.update(rrc_release=rrc_release, rrc_release_converted=False)
    if dpch_offset_chips is not None:
        try:
            chips = unsigned_identifier(dpch_offset_chips, 19, '--dpch-offset-chips')
        except ValueError as error:
            raise ValueError('--dpch-offset-chips must be 0..306688 in multiples of 512 chips') from error
        if chips > 306688 or chips % 512:
            raise ValueError('--dpch-offset-chips must be 0..306688 in multiples of 512 chips')
        common = body.get('dl-CommonInformation')
        links = body.get('dl-InformationPerRL-List', [])
        if not common or common['modeSpecificInfo'][0] != 'fdd' or not links:
            raise ValueError('--dpch-offset-chips requires FDD downlink common information and a radio link')
        kind = common.get('dl-dpchInfoCommon')
        if isinstance(kind, tuple) and kind[0] != 'dl-DPCH-InfoCommon':
            raise ValueError('--dpch-offset-chips supports ordinary DPCH; F-DPCH timing is a different configuration')
        rl = first_dpch(links[0])
        if not rl or rl[0] != 'fdd' or 'dpch-FrameOffset' not in rl[1]:
            raise ValueError('--dpch-offset-chips requires an explicit first-RL FDD DPCH frame offset')
        common['modeSpecificInfo'][1]['defaultDPCH-OffsetValue'] = chips // 512
        rl[1]['dpch-FrameOffset'] = (chips % 38400) // 256
        info.update(dpch_offset_chips=chips, default_dpch_offset_ie=chips // 512,
                    first_rl_frame_offset_ie=rl[1]['dpch-FrameOffset'])
    if cell_identity is not None:
        raise ValueError('Per-RL cell identity is not a strict Release-3 setup field; configure SIB3 cellIdentity instead')
    return changed, info


def timing_diagnostics(type_name, value):
    """State-independent first-RL DPCH check; this is not full UE validation."""
    selected = setup_value(type_name, value)
    if selected is None:
        return None
    try:
        release, body = release_body(selected)
    except ValueError:
        return {'release': 'unknown', 'status': 'not-applicable', 'errors': []}
    result = {'release': release, 'check': 'FDD CELL_DCH first-RL DPCH timing', 'errors': []}
    common = body.get('dl-CommonInformation', {})
    mode = common.get('modeSpecificInfo')
    links = body.get('dl-InformationPerRL-List', [])
    if body.get('rrc-StateIndicator') != 'cell-DCH' or not mode or mode[0] != 'fdd' or not links:
        result['status'] = 'not-applicable'
        return result
    kind = common.get('dl-dpchInfoCommon')
    if isinstance(kind, tuple) and kind[0] != 'dl-DPCH-InfoCommon':
        result['status'] = 'not-applicable'
        return result
    dpch = first_dpch(links[0])
    if not dpch or dpch[0] != 'fdd' or 'dpch-FrameOffset' not in dpch[1]:
        result['status'] = 'not-applicable'
        return result
    doff = mode[1].get('defaultDPCH-OffsetValue')
    frame = dpch[1]['dpch-FrameOffset']
    result['first_rl_frame_offset_chips'] = frame * 256
    if doff is None:
        result['errors'].append('missing-default-dpch-offset')
    else:
        result['default_dpch_offset_chips'] = doff * 512
        if (doff * 512) % 38400 != frame * 256:
            result['errors'].append('default-and-first-rl-offset-mismatch')
    result['status'] = 'pass' if not result['errors'] else 'fail'
    return result
