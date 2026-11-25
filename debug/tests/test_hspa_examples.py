"""Release 19 FDD bearer mappings and their checked-in UPER vectors."""
from copy import deepcopy
import unittest

from asn1_value import ROOT, encode_value, parse_value, resolve_type
from generator_pkg.bridge import Bridge
from generator_pkg.downlink import CONTAINERS, wrap_payload
from generator_pkg.setup import release_body
from generator_pkg.transport import walk


EXAMPLES = ROOT / 'generator/hspa-examples'


def source(name, folder=EXAMPLES):
    return (folder / (name + '.asn1')).read_text(encoding='utf-8')


class HspaExamples(unittest.TestCase):
    def test_encoded_payloads_and_channel_pdus(self):
        native = Bridge(fixed=True)
        for folder, name, channel, payload_bits, pdu_bits in (
            (EXAMPLES, 'RRCConnectionSetup', 'ccch', 1365, 1369),
            (EXAMPLES, 'RadioBearerSetup', 'dcch', 384, 390),
            (EXAMPLES / 'cs-tm', 'RadioBearerSetup', 'dcch', 396, 402),
        ):
            with self.subTest(message=name):
                opts = {'rrc_release': 'r19'} if channel == 'ccch' else {}
                payload, raw = encode_value(source(name, folder), engine='compare', **opts)
                if channel == 'ccch':
                    self.assertEqual(raw['rrc_release_audit']['critical_extension'], 'r12')
                    self.assertEqual(raw['rrc_setup_timing']['status'], 'pass')
                wrapped, meta, _ = wrap_payload(payload, name, channel, raw['bits'], **opts)
                self.assertTrue(meta['payload_round_trip'])
                outer = CONTAINERS[channel]
                self.assertEqual(encode_value(source(outer, folder), engine='compare', **opts)[0], wrapped)
                for typ, data, bits, expected in ((name, payload, raw['bits'], payload_bits),
                                                  (outer, wrapped, meta['bits'], pdu_bits)):
                    self.assertEqual(data, (folder / (typ + '.uper')).read_bytes())
                    self.assertEqual(bits, expected)
                    der, consumed = native.decode(typ, data)
                    obj = resolve_type(typ)[1]
                    obj.from_ber(der)
                    self.assertEqual((consumed, obj.to_uper()), (bits, data))

    def test_bidirectional_bearer_allocations(self):
        setup = release_body(parse_value(source('RRCConnectionSetup'))[1].get_val())[1]
        complete = deepcopy(setup['specificationMode'][1])
        uplinks = list(complete['ul-AddReconfTransChInfoList'])
        downlinks = list(complete['dl-AddReconfTransChInfoList'])
        radio_bearers = list(complete['srb-InformationSetupList'])
        for folder, domain in [(EXAMPLES, 'ps-domain'), (EXAMPLES / 'cs-tm', 'cs-domain')]:
            value = parse_value(source('RadioBearerSetup', folder))[1].get_val()
            traffic = next(body for _, name, body in walk(value) if name == 'radioBearerSetup-r15')
            uplinks.extend(traffic.get('ul-AddReconfTransChInfoList', []))
            downlinks.extend(traffic.get('dl-AddReconfTransChInfoList', []))
            for rab in traffic['rab-InformationSetupList']:
                self.assertEqual(rab['rab-Info']['cn-DomainIdentity'], domain)
                radio_bearers.extend(rab['rb-InformationSetupList'])
        edch = next(body for kind, body in uplinks if kind == 'e-dch')
        hs = next(ch['tfs-SignallingMode'][1] for ch in downlinks if ch['dl-TransportChannelType'][0] == 'hsdsch')
        flows = {flow['mac-d-FlowIdentity'] for flow in edch['addReconf-MAC-d-FlowList']}
        queues = {q['mac-ehs-QueueId'] for q in hs['dl-MAC-HeaderType'][1]['mac-ehs-AddReconfQueue-List']}
        ul_dch = {ch['transportChannelIdentity'] for kind, ch in uplinks if kind == 'dch-usch'}
        dl_dch = {ch['dl-TransportChannelType'][1] for ch in downlinks if ch['dl-TransportChannelType'][0] == 'dch'}
        self.assertEqual((flows, queues, ul_dch, dl_dch), ({0, 1}, {0, 1}, {1, 2}, {1, 2}))
        self.assertEqual([rb['rb-Identity'] for rb in radio_bearers], list(range(1, 8)))
        for rb, mode in zip(radio_bearers, ('UM', 'AM', 'AM', 'AM', 'UM', 'AM', 'TM'), strict=True):
            rid = rb['rb-Identity']
            rlc = rb['rlc-InfoChoice'][1]
            for direction in ('ul', 'dl'):
                self.assertEqual(rlc[direction + '-RLC-Mode'][0], f'{direction}-{mode}-RLC-Mode')
            options = rb['rb-MappingInfo']
            ul = options[0]['ul-LogicalChannelMappings'][1]['ul-TrCH-Type']
            dl = options[0]['dl-LogicalChannelMappingList'][0]['dl-TransportChannelType']
            if rid in (1, 2, 5, 6):
                flow = 0 if rid <= 2 else 1
                self.assertEqual((ul[0], ul[1]['e-DCH-MAC-d-FlowIdentity']), ('e-dch', flow))
                self.assertEqual(ul[1]['rlc-PDU-Size'][1]['ddi'], rid)
                self.assertEqual(dl, ('hsdsch', ('mac-ehs', flow)))
            else:
                dch = ('dch', 2 if mode == 'TM' else 1)
                self.assertEqual((ul[1]['ul-TransportChannelType'], dl), (dch, dch))
            if mode == 'TM':
                self.assertEqual(len(options), 1)
            else:
                common = options[1]
                rach = common['ul-LogicalChannelMappings'][1]['ul-TrCH-Type'][1]
                self.assertEqual(rach['ul-TransportChannelType'], ('rach', 0))
                self.assertEqual(rach['rlc-SizeList'], ('explicitList', [{'rlc-SizeIndex': 1}]))
                self.assertEqual(common['dl-LogicalChannelMappingList'][0]['dl-TransportChannelType'], ('fach', 0))

