"""Author one FDD Release 11 RRCConnectionSetup with explicit SRB mappings."""
import argparse
from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from asn1_value import decode_value, encode_value, parse_value

TEMPLATE = ROOT / 'generator/hspa-examples/r11/RRCConnectionSetup.asn1'


def expand(routes, count):
    if len(routes) == 1:
        return routes * count
    if len(routes) != count:
        raise ValueError(f'Choose one route for all SRBs or exactly {count} routes in SRB order')
    return routes


def hs_transport(header):
    if header == 'mac-hs':
        # A 192-bit RLC PDU plus the four-bit C/T for the shared MAC-d flow.
        queues = {'mac-hs-AddReconfQueue-List': [{
            'mac-hsQueueId': 0, 'mac-dFlowId': 0, 'reorderingReleaseTimer': 'rt40',
            'mac-hsWindowSize': 'mws32',
            'mac-d-PDU-SizeInfo-List': [{'mac-d-PDU-Size': 196, 'mac-d-PDU-Index': 0}]}]}
    else:
        queues = {'mac-ehs-AddReconfQueue-List': [{
            'mac-ehs-QueueId': 0, 'reorderingReleaseTimer': 'rt40', 'mac-ehsWindowSize': 'mws32'}]}
    return {'dl-TransportChannelType': ('hsdsch', 0), 'tfs-SignallingMode': ('hsdsch', {
        'harqInfo': {'numberOfProcesses': 'n8', 'memoryPartitioning': ('implicit', 0)},
        'dl-MAC-HeaderType': (header, queues)})}


def dl_mapping(route, header):
    if route == 'dch':
        return ('dch', 1)
    if route == 'hs':
        return ('hsdsch', (header, 0))
    identity = 'hsdsch-mac-d-flow-id' if header == 'mac-hs' else 'hsdsch-mac-ehs-QueueId'
    return ('dch-and-hsdsch', (header, {'dch-transport-ch-id': 1, identity: 0}))


def zero_tb_anchor(channel, common_tfcs):
    # Retain the template DPCH and its single DCH with only the idle format.
    channel['tti'][1][0]['numberOfTbSizeList'] = [('zero', 0)]
    del common_tfcs[1][1]['ctfcSize'][1][1:]


def two_ul_channels(uplink, control_id):
    data = uplink[1]
    control = deepcopy(data)
    transport, mapping = control['ul-TrCH-Type']
    mapping['logicalChannelIdentity'] = control_id
    if transport == 'e-dch':
        mapping['rlc-PDU-Size'][1]['ddi'] = control_id
    return ('twoLogicalChannels', {'rlc-LogicalChannelMappingIndicator': True,
                                   'ul-LogicalChannelMapping': [data, control]})


def make_setup(state, header, down, up, two_dl_lch=(), fdpch=False, two_ul_lch=()):
    _, obj = parse_value(TEMPLATE.read_text(encoding='utf-8'))
    value = deepcopy(obj.get_val())
    branch = value[1]['criticalExtensions']
    while branch[0] == 'criticalExtensions':
        branch = branch[1]
    assert branch[0] == 'r11'
    body = branch[1]['rrcConnectionSetup-r11']
    config = body['specificationMode'][1]
    bearers = config['srb-InformationSetupList']
    dedicated = state == 'cell-DCH'
    high = any(route in ('hs', 'both') for route in down)
    enhanced_ul = 'e-dch' in up
    if fdpch and (not dedicated or set(down) != {'hs'}):
        raise ValueError('F-DPCH requires CELL_DCH with all downlink bearers on HS-DSCH')
    if any(rb < 2 or rb > len(down) for rb in (*two_dl_lch, *two_ul_lch)):
        raise ValueError('Two logical channels require a configured AM bearer (SRB2..4)')
    if dedicated and ('fach' in down or 'rach' in up):
        raise ValueError('CELL_DCH requires dch/hs/both downlink and dch/e-dch uplink')
    if not dedicated:
        if len(set(down)) != 1 or down[0] not in ('fach', 'hs'):
            raise ValueError('Choose one common downlink for all SRBs in CELL_FACH')
        allowed_ul = ('rach', 'e-dch') if high else ('rach',)
        if len(set(up)) != 1 or up[0] not in allowed_ul or (high and header != 'mac-ehs'):
            raise ValueError('CELL_FACH uses FACH/RACH or MAC-ehs with RACH or common E-DCH')

    body['rrc-StateIndicator'] = state
    ul_dch = deepcopy(bearers[2]['rb-MappingInfo'][0]['ul-LogicalChannelMappings'])
    ul_edch = deepcopy(bearers[0]['rb-MappingInfo'][0]['ul-LogicalChannelMappings'])
    del bearers[len(down):]
    for number, (rb, dl, ul) in enumerate(zip(bearers, down, up), 1):
        common = rb['rb-MappingInfo'][1]
        if number in two_ul_lch:
            common['ul-LogicalChannelMappings'] = two_ul_channels(common['ul-LogicalChannelMappings'], number + 4)
        if number in two_dl_lch:
            common['dl-LogicalChannelMappingList'].append({
                'dl-TransportChannelType': ('fach', 0), 'logicalChannelIdentity': number + 4})
        rb['rb-MappingInfo'] = [common]
        if dl == 'fach':
            continue
        if ul == 'rach':
            uplink = deepcopy(common['ul-LogicalChannelMappings'])
        else:
            uplink = deepcopy(ul_edch if ul == 'e-dch' else ul_dch)
            mapping = uplink[1]['ul-TrCH-Type'][1]
            mapping['logicalChannelIdentity'] = number
            uplink[1]['mac-LogicalChannelPriority'] = number
            if ul == 'e-dch':
                mapping['rlc-PDU-Size'][1]['ddi'] = number
            if number in two_ul_lch:
                uplink = two_ul_channels(uplink, number + 4)
        downlink = [{'dl-TransportChannelType': dl_mapping(dl, header), 'logicalChannelIdentity': number}]
        if number in two_dl_lch:
            downlink.append({'dl-TransportChannelType': dl_mapping(dl, header),
                             'logicalChannelIdentity': number + 4})
        if not dedicated and enhanced_ul:
            rb['rb-MappingInfo'].insert(0, {
                'ul-LogicalChannelMappings': deepcopy(common['ul-LogicalChannelMappings']),
                'dl-LogicalChannelMappingList': deepcopy(downlink)})
        rb['rb-MappingInfo'].insert(0, {'ul-LogicalChannelMappings': uplink,
                                        'dl-LogicalChannelMappingList': downlink})

    if not high:
        body.pop('new-H-RNTI')
    if not enhanced_ul:
        body.pop('newPrimary-E-RNTI')
    if not dedicated:
        for field in ('frequencyInfo', 'ul-DPCH-Info', 'ul-EDCH-Information',
                      'dl-HSPDSCH-Information', 'dl-CommonInformation', 'dl-InformationPerRL-List'):
            body.pop(field)
        for field in ('ul-CommonTransChInfo', 'ul-AddReconfTransChInfoList',
                      'dl-CommonTransChInfo', 'dl-AddReconfTransChInfoList'):
            config.pop(field)
        if high:
            config['dl-AddReconfTransChInfoList'] = [hs_transport(header)]
    else:
        dl_channels = config['dl-AddReconfTransChInfoList']
        ul_channels = config['ul-AddReconfTransChInfoList']
        rl = body['dl-InformationPerRL-List'][0]
        flags = rl['modeSpecificInfo'][1]
        flags['servingEDCH-RL-indicator'] = enhanced_ul
        flags['servingHSDSCH-RL-indicator'] = high
        dl_channels[1:] = [hs_transport(header)] if high else []
        if not high:
            body.pop('dl-HSPDSCH-Information')
            power = body['ul-DPCH-Info']['ul-DPCH-PowerControlInfo'][1]
            for field in ('deltaACK', 'deltaNACK', 'ack-NACK-repetition-factor'):
                power.pop(field)
        if enhanced_ul:
            del ul_channels[1][1]['addReconf-MAC-d-FlowList'][1:]
        else:
            del ul_channels[1:]
            body.pop('ul-EDCH-Information')
            rl.pop('e-AGCH-Information')
            rl['modeSpecificInfo2'] = ('fdd', {})
        if 'dch' not in up:
            zero_tb_anchor(ul_channels[0][1]['transportFormatSet'][1],
                           config['ul-CommonTransChInfo']['modeSpecificInfo'][1]['ul-TFCS'])
        if fdpch:
            del dl_channels[0]
            config.pop('dl-CommonTransChInfo')
            body['dl-CommonInformation']['dl-dpchInfoCommon'] = ('dl-FDPCH-InfoCommon', {
                'cfnHandling': ('initialise', 0), 'dl-FDPCH-TPCcommandErrorRate': 5,
                'dl-FDPCH-PowerControlInfo': {'modeSpecificInfo': ('fdd', {'dpc-Mode': 'singleTPC'})}})
            rl['dl-dpchInfo'] = ('dl-FDPCH-InfoPerRL', {'pCPICH-UsageForChannelEst': 'mayBeUsed',
                'fdpch-FrameOffset': 0, 'fdpch-SlotFormat': 0, 'dl-ChannelisationCode': 64,
                'tpc-CombinationIndex': 0})
        elif set(down) == {'hs'}:
            zero_tb_anchor(dl_channels[0]['tfs-SignallingMode'][1][1],
                           config['dl-CommonTransChInfo']['modeSpecificInfo'][1]['dl-Parameters'][1]['tfcs'])

    obj.set_val(value)
    result = 'message PDU-definitions.RRCConnectionSetup ::= ' + obj.to_asn1() + '\n'
    payload, _ = encode_value(result, rrc_release='r11')
    decode_value(payload, 'RRCConnectionSetup', rrc_release='r11')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--srbs', type=int, choices=(3, 4), default=4)
    parser.add_argument('--state', choices=('cell-DCH', 'cell-FACH'), default='cell-DCH')
    parser.add_argument('--header', choices=('mac-hs', 'mac-ehs'), default='mac-ehs')
    parser.add_argument('--downlink', nargs='+', choices=('dch', 'hs', 'both', 'fach'), required=True)
    parser.add_argument('--uplink', nargs='+', choices=('dch', 'e-dch', 'rach'))
    parser.add_argument('--two-dl-lch', nargs='+', type=int, choices=(2, 3, 4), default=[],
                        help='Set up two downlink logical channels on each listed AM bearer')
    parser.add_argument('--two-ul-lch', nargs='+', type=int, choices=(2, 3, 4), default=[],
                        help='Separate uplink RLC data and control channels on each listed AM bearer')
    parser.add_argument('--fdpch', action='store_true',
                        help='Use fractional DPCH for downlink power control with HS-only bearers')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        down = expand(args.downlink, args.srbs)
        up = expand(args.uplink or ['dch' if args.state == 'cell-DCH' else 'rach'], args.srbs)
        result = make_setup(args.state, args.header, down, up, args.two_dl_lch, args.fdpch, args.two_ul_lch)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.write_text(result, encoding='utf-8')


if __name__ == '__main__':
    main()
