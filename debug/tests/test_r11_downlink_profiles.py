"""Verify the release, selected routes, and resources of the R11 FDD setups."""
import sys
import unittest

from asn1_value import ROOT, parse_value
from generator_pkg.downlink import wrap_file
import rrc_r11_ref

sys.path.insert(0, str(ROOT / 'scripts'))
from r11_downlink_setup import make_setup

PROFILES = ROOT / 'generator/hspa-examples/r11/downlink'


def body(value):
    branch = value[1]['criticalExtensions']
    while branch[0] == 'criticalExtensions':
        branch = branch[1]
    return branch[1]['rrcConnectionSetup-r11']


class DownlinkProfileTests(unittest.TestCase):
    def test_all_preset_routes_after_wrapping(self):
        cases = {
            'fach': (['fach'] * 4, 'rach', None),
            'common-hs-rach': (['hsdsch'] * 4, 'rach', 'mac-ehs'),
            'common-hs-edch': (['hsdsch'] * 4, 'e-dch', 'mac-ehs'),
        }
        for ul in ('dch', 'e-dch'):
            cases['dch-ul-' + ul] = (['dch'] * 4, ul, None)
            for header in ('mac-hs', 'mac-ehs'):
                cases[f'{header}-ul-{ul}'] = (['hsdsch'] * 4, ul, header)
                cases[f'{header}-fdpch-ul-{ul}'] = (['hsdsch'] * 4, ul, header)
                cases[f'dch-and-{header}-ul-{ul}'] = (['dch-and-hsdsch'] * 4, ul, header)
        mixed = ['dch', 'dch-and-hsdsch', 'hsdsch', 'dch']
        for header in ('mac-hs', 'mac-ehs'):
            cases['mixed-' + header] = (mixed, None, header)
        cases['mixed-mac-ehs-two-lch'] = (mixed, None, 'mac-ehs')
        self.assertEqual(set(cases), {p.stem for p in PROFILES.glob('*.asn1')})
        for name, (routes, ul, header) in cases.items():
            with self.subTest(profile=name):
                data, meta, _ = wrap_file(PROFILES / (name + '.asn1'), 'ccch', rrc_release='r11')
                ref = rrc_r11_ref.R11Ref_Class_definitions.DL_CCCH_Message
                ref.from_uper(data)
                self.assertTrue(meta['payload_round_trip'])
                self.assertEqual(ref.to_uper(), data)
                setup = body(ref.get_val()['message'][1])
                config = setup['specificationMode'][1]
                self.assertEqual(setup['rrc-StateIndicator'],
                                 'cell-FACH' if ul == 'rach' or name == 'common-hs-edch' else 'cell-DCH')
                if setup['rrc-StateIndicator'] == 'cell-FACH':
                    self.assertNotIn('ul-DPCH-Info', setup)
                    self.assertNotIn('dl-InformationPerRL-List', setup)
                    self.assertIn('new-c-RNTI', setup)
                    self.assertEqual('new-H-RNTI' in setup, header is not None)
                    self.assertEqual('newPrimary-E-RNTI' in setup, name == 'common-hs-edch')
                bearers = config['srb-InformationSetupList']
                self.assertEqual([rb['rb-Identity'] for rb in bearers], [1, 2, 3, 4])
                for rb, route in zip(bearers, routes):
                    number = rb['rb-Identity']
                    mode = rb['rlc-InfoChoice'][1]['dl-RLC-Mode'][0]
                    self.assertEqual(mode, 'dl-UM-RLC-Mode' if number == 1 else 'dl-AM-RLC-Mode')
                    mapping = rb['rb-MappingInfo'][0]
                    dl = mapping['dl-LogicalChannelMappingList']
                    ids = [number, number + 4] if name.endswith('two-lch') and number > 1 else [number]
                    self.assertEqual([m['logicalChannelIdentity'] for m in dl], ids)
                    for channel in dl:
                        kind, target = channel['dl-TransportChannelType']
                        self.assertEqual(kind, route)
                        if kind in ('hsdsch', 'dch-and-hsdsch'):
                            self.assertEqual(target[0], header)
                    kind, fields = mapping['ul-LogicalChannelMappings'][1]['ul-TrCH-Type']
                    actual = kind if kind == 'e-dch' else fields['ul-TransportChannelType'][0]
                    self.assertEqual(actual, ul or ('e-dch' if number in (2, 3) else 'dch'))
                transports = config.get('dl-AddReconfTransChInfoList', [])
                hs = [t for t in transports if t['dl-TransportChannelType'][0] == 'hsdsch']
                self.assertEqual(len(hs), int(header is not None))
                if hs:
                    kind, cfg = hs[0]['tfs-SignallingMode'][1]['dl-MAC-HeaderType']
                    self.assertEqual(kind, header)
                    queue = cfg[kind + '-AddReconfQueue-List'][0]
                    if kind == 'mac-hs':
                        self.assertEqual((queue['mac-dFlowId'], queue['mac-hsQueueId']), (0, 0))
                        self.assertEqual(queue['mac-d-PDU-SizeInfo-List'][0]['mac-d-PDU-Size'], 196)
                    else:
                        self.assertEqual(queue['mac-ehs-QueueId'], 0)
                if 'fdpch' in name:
                    self.assertEqual(len(transports), 1)
                    self.assertEqual(setup['dl-InformationPerRL-List'][0]['dl-dpchInfo'][0], 'dl-FDPCH-InfoPerRL')

    def test_independent_uplink_and_downlink_am_channels(self):
        text = make_setup('cell-DCH', 'mac-ehs', ['dch', 'both', 'hs'], ['dch', 'e-dch', 'dch'],
                          two_ul_lch=[2], two_dl_lch=[3])
        _, obj = parse_value(text)
        bearers = body(obj.get_val())['specificationMode'][1]['srb-InformationSetupList']
        self.assertEqual(len(bearers), 3)
        for option in bearers[1]['rb-MappingInfo']:
            kind, fields = option['ul-LogicalChannelMappings']
            self.assertEqual(kind, 'twoLogicalChannels')
            self.assertTrue(fields['rlc-LogicalChannelMappingIndicator'])
            self.assertEqual([m['ul-TrCH-Type'][1]['logicalChannelIdentity']
                              for m in fields['ul-LogicalChannelMapping']], [2, 6])
            self.assertEqual(len(option['dl-LogicalChannelMappingList']), 1)
        for option in bearers[2]['rb-MappingInfo']:
            self.assertEqual(len(option['dl-LogicalChannelMappingList']), 2)
            self.assertEqual(option['ul-LogicalChannelMappings'][0], 'oneLogicalChannel')
