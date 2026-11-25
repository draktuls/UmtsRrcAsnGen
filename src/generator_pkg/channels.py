"""Editable R99 SRB/RLC/MAC/DCH/DPCH recipes inside the Release 19 schema."""
import copy

from asn1_value import resolve_type
from generator_pkg.profiles import Builder


def value_of(name, profile='normal', duplex='fdd'):
    return Builder(profile, list_cap=4, duplex=duplex).build(name)[2]


def rlc(mode='am', profile='normal', duplex='fdd'):
    if mode == 'um':
        return {'ul-RLC-Mode': ('ul-UM-RLC-Mode', {}), 'dl-RLC-Mode': ('dl-UM-RLC-Mode', 0)}
    if mode == 'tm':
        return {'ul-RLC-Mode': ('ul-TM-RLC-Mode', {'segmentationIndication': False}),
                'dl-RLC-Mode': ('dl-TM-RLC-Mode', {'segmentationIndication': False})}
    if mode != 'am':
        raise ValueError('RLC mode must be am, um or tm')
    ul = value_of('UL-AM-RLC-Mode', profile, duplex)
    dl = value_of('DL-AM-RLC-Mode', profile, duplex)
    if profile != 'extreme':
        ul.update({'transmissionRLC-Discard': ('noDiscard', 'dat8'),
                   'transmissionWindowSize': 'tw128', 'timerRST': 'tr300', 'max-RST': 'rst4'})
        dl.update({'inSequenceDelivery': True, 'receivingWindowSize': 'rw128'})
    return {'ul-RLC-Mode': ('ul-AM-RLC-Mode', ul), 'dl-RLC-Mode': ('dl-AM-RLC-Mode', dl)}


def mapping(channel_id, transport_id, priority=1):
    return [{'ul-LogicalChannelMappings': ('oneLogicalChannel', {
                'ul-TransportChannelType': ('dch', transport_id),
                'logicalChannelIdentity': channel_id, 'rlc-SizeList': ('configured', 0),
                'mac-LogicalChannelPriority': priority}),
             'dl-LogicalChannelMappingList': [{
                 'dl-TransportChannelType': ('dch', transport_id),
                 'logicalChannelIdentity': channel_id}]}]


def bearer(rb_id, transport_id, mode='am', profile='normal', duplex='fdd', priority=1):
    return {'rb-Identity': rb_id, 'rlc-InfoChoice': ('rlc-Info', rlc(mode, profile, duplex)),
            'rb-MappingInfo': mapping(rb_id, transport_id, priority)}


def dedicated_tfs(profile='normal'):
    return ('dedicatedTransChTFS', {
        'tti': ('tti20', [{
            'rlc-Size': ('octetModeType1', ('sizeType1', 22)),  # 8*22+16 = 192 bits
            'numberOfTbSizeList': [('zero', 0), ('one', 0)],
            'logicalChannelList': ('allSizes', 0)}]),
        'semistaticTF-Information': {'channelCodingType': ('convolutional', 'half'),
                                    'rateMatchingAttribute': 256, 'crc-Size': 'crc16'}})


def tfcs(count):
    if not 1 <= count <= 4:
        raise ValueError('The recipe supports one to four DCH transport channels')
    return ('normalTFCI-Signalling', ('complete', {
        'ctfcSize': ('ctfc4Bit', [{'ctfc4': i} for i in range(1 << count)])}))


def configure_transport(ies, count):
    ies['ul-AddReconfTransChInfoList'] = [
        {'ul-TransportChannelType': 'dch', 'transportChannelIdentity': i,
         'transportFormatSet': dedicated_tfs()} for i in range(1, count + 1)]
    ies['dl-AddReconfTransChInfoList'] = [
        {'dl-TransportChannelType': 'dch', 'dl-transportChannelIdentity': i,
         'tfs-SignallingMode': ('explicit-config', dedicated_tfs())} for i in range(1, count + 1)]


def setup(profile='normal', duplex='fdd', count=None):
    n = count if count is not None else 4 if profile == 'extreme' else 3
    if n not in (3, 4):
        raise ValueError('RRCConnectionSetup carries three or four SRBs, not arbitrary data bearers')
    b = Builder(profile, list_cap=4, duplex=duplex)
    module, obj = resolve_type('RRCConnectionSetup')
    base = Builder('minimal', list_cap=4, duplex=duplex)
    value = ('r3', base.value(obj._cont['r3'], 'RRCConnectionSetup:r3'))
    body = value[1]['rrcConnectionSetup-r3']
    transports = n if profile == 'extreme' else 1
    body.update({'initialUE-Identity': ('imsi', [0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]),
                 'rrc-TransactionIdentifier': 0,
                 'new-U-RNTI': {'srnc-Identity': (1, 12), 's-RNTI': (1, 20)},
                 'rrc-StateIndicator': 'cell-DCH', 'utran-DRX-CycleLengthCoeff': 6})
    body['new-c-RNTI'] = (1, 16)
    body['srb-InformationSetupList'] = [
        bearer(i, i if transports > 1 else 1, 'um' if i == 1 else 'am', 'normal', duplex,
               priority=min(i, 8)) for i in range(1, n + 1)]
    configure_transport(body, transports)
    if duplex == 'fdd':
        body['ul-CommonTransChInfo'] = {'modeSpecificInfo': ('fdd', {'ul-TFCS': tfcs(transports)})}
        body['dl-CommonTransChInfo'] = {'modeSpecificInfo': ('fdd', {
            'dl-Parameters': ('dl-DCH-TFCS', tfcs(transports))})}
        body['frequencyInfo'] = {'modeSpecificInfo': ('fdd', {'uarfcn-UL': 9750, 'uarfcn-DL': 10700})}
        body['maxAllowedUL-TX-Power'] = 21
        ul = {'ul-DPCH-PowerControlInfo': ('fdd', {
                  'dpcch-PowerOffset': -6, 'pc-Preamble': 0, 'sRB-delay': 0,
                  'powerControlAlgorithm': ('algorithm1', 0)}),
              'modeSpecificInfo': ('fdd', {
                  'scramblingCodeType': 'longSC', 'scramblingCode': 0x1234,
                  'numberOfDPDCH': 1, 'spreadingFactor': 'sf32', 'tfci-Existence': True,
                  'puncturingLimit': 'pl1'})}
        body['ul-ChannelRequirement'] = ('ul-DPCH-Info', ul)
        body['dl-CommonInformation'] = {
            'dl-DPCH-InfoCommon': {
                'cfnHandling': ('initialise', {}),
                'modeSpecificInfo': ('fdd', {
                    'dl-DPCH-PowerControlInfo': {'modeSpecificInfo': ('fdd', {'dpc-Mode': 'singleTPC'})},
                    'powerOffsetPilot-pdpdch': 6,
                    'spreadingFactorAndPilot': ('sfd32', 0),
                    'positionFixedOrFlexible': 'fixed', 'tfci-Existence': True})},
            'modeSpecificInfo': ('fdd', {'defaultDPCH-OffsetValue': 0, 'tx-DiversityMode': 'noDiversity'})}
        body['dl-InformationPerRL-List'] = [{
            'modeSpecificInfo': ('fdd', {'primaryCPICH-Info': {'primaryScramblingCode': 100}}),
            'dl-DPCH-InfoPerRL': ('fdd', {
                'pCPICH-UsageForChannelEst': 'mayBeUsed', 'dpch-FrameOffset': 0,
                'dl-ChannelisationCodeList': [{'sf-AndCodeNumber': ('sf32', 8)}],
                'tpc-CombinationIndex': 0})}]
    else:
        # TDD uses CCTrCH/timeslot/channelisation-code allocation, not FDD DPCH fields.
        body['ul-CommonTransChInfo'] = {'modeSpecificInfo': ('tdd', {
            'individualUL-CCTrCH-InfoList': [{
                'ul-TFCS-Identity': {'tfcs-ID': 1, 'sharedChannelIndicator': False},
                'ul-TFCS': tfcs(transports), 'tfc-Subset': ('fullTFCS', 0)}]})}
        body['dl-CommonTransChInfo'] = {'modeSpecificInfo': ('tdd', {
            'individualDL-CCTrCH-InfoList': [{
                'dl-TFCS-Identity': {'tfcs-ID': 1, 'sharedChannelIndicator': False},
                'tfcs-SignallingMode': ('explicit-config', tfcs(transports))}]})}
        allocations = []
        for name, slot in [('UL-CCTrCH', 1), ('DL-CCTrCh', 8)]:
            _, schema = resolve_type(name)
            item = value_of(name, 'normal', 'tdd')
            item['tfcs-ID'] = 1
            builder = Builder('normal', list_cap=4, duplex='tdd')
            for field in ('commonTimeslotInfo', 'ul-CCTrCH-TimeslotsCodes', 'dl-CCTrCH-TimeslotsCodes'):
                if field in schema._cont:
                    item[field] = builder.value(schema._cont[field])
                    if 'TimeslotsCodes' in field:
                        item[field]['firstIndividualTimeslotInfo']['timeslotNumber'] = slot
                        item[field]['firstIndividualTimeslotInfo']['tfci-Existence'] = True
            allocations.append(item)
        body['ul-ChannelRequirement'] = ('ul-DPCH-Info', {
            'modeSpecificInfo': ('tdd', {'ul-CCTrCHList': [allocations[0]]})})
        body['dl-CommonInformation'] = value_of('DL-CommonInformation', 'normal', 'tdd')
        body['dl-CommonInformation']['modeSpecificInfo'][1]['defaultDPCH-OffsetValue'] = 0
        rl = value_of('DL-InformationPerRL', 'normal', 'tdd')
        rl['dl-DPCH-InfoPerRL'] = ('tdd', {'dl-CCTrChListToEstablish': [allocations[1]]})
        body['dl-InformationPerRL-List'] = [rl]
    b.audit['authored_setup_timing'] = {
        'defaultDPCH-OffsetValue': 0,
        'first_rl_dpch_frame_offset': 0 if duplex == 'fdd' else None,
        'reason': 'Explicit initial CELL_DCH timing; FDD DOFF mod 38400 matches the first RL offset.'}
    obj.set_val(copy.deepcopy(value))
    return module, obj, value, b.audit


def add_srb(value, rb_id=4, transport_id=1, mode='am', duplex='fdd'):
    value = copy.deepcopy(value)
    if value[0] != 'r3':
        raise ValueError('The channel recipe edits the readable r3 RRCConnectionSetup branch')
    body = value[1]['rrcConnectionSetup-r3']
    srbs = body['srb-InformationSetupList']
    if rb_id not in (1, 2, 3, 4):
        raise ValueError('SRB IDs are 1..4 here; use RadioBearerSetup to establish data RB5 and above')
    if (rb_id == 1 and mode != 'um') or (rb_id != 1 and mode != 'am'):
        raise ValueError('This SRB recipe uses UM for SRB1 and AM for SRB2..4; use data-bearer for arbitrary RLC modes')
    existing = next((i for i, item in enumerate(srbs) if item.get('rb-Identity', i + 1) == rb_id), None)
    item = bearer(rb_id, transport_id, mode, duplex=duplex)
    if existing is None:
        if len(srbs) >= 4:
            raise ValueError('There are already four SRBs; replace an existing SRB or use RadioBearerSetup')
        srbs.append(item)
    else:
        srbs[existing] = item
    known = {x['transportChannelIdentity'] for x in body['ul-AddReconfTransChInfoList']}
    if transport_id not in known:
        raise ValueError(f'DCH {transport_id} is not configured; reuse an existing transport or edit its TFS/TFCS first')
    return value


def data_bearer(rb_id=5, logical_id=5, transport_id=1, mode='am', duplex='fdd'):
    if not 5 <= rb_id <= 32:
        raise ValueError('Use RB IDs 5..32 for this data-bearer recipe; 1..4 are SRBs')
    if not 1 <= logical_id <= 15 or not 1 <= transport_id <= 32:
        raise ValueError('Logical channel ID must be 1..15 and transport channel ID 1..32')
    value = value_of('RadioBearerSetup', duplex=duplex)
    body = value[1]['radioBearerSetup-r3']
    body['rrc-StateIndicator'] = 'cell-DCH'
    rb = {'rb-Identity': rb_id, 'pdcp-Info': {'pdcp-PDU-Header': 'present'},
          'rlc-InfoChoice': ('rlc-Info', rlc(mode, duplex=duplex)),
          'rb-MappingInfo': mapping(logical_id, transport_id)}
    body['rab-InformationSetupList'] = [{
        'rab-Info': {'rab-Identity': ('gsm-MAP-RAB-Identity', (1, 8)),
                     'cn-DomainIdentity': 'ps-domain', 're-EstablishmentTimer': 'useT315'},
        'rb-InformationSetupList': [rb]}]
    return value
