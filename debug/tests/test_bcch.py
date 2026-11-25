"""BCCH framing/segmentation boundaries, real block reassembly and C cross-checks."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from asn1_value import ROOT, encode_value, resolve_type
from generator_pkg.bcch import (fragment_count, load_block, pack_bits, reassemble, reassemble_manifest,
                                render_packets, sib_tag, wrap_block, write_packets)
from generator_pkg.bridge import Bridge


class BCCHTests(unittest.TestCase):
    def test_bit_boundaries_and_exact_maximum_for_both_bchs(self):
        cases = {1: [1, 214, 215, 222, 223, 226, 227, 443, 444, 445, 3552],
                 2: [1, 224, 225, 232, 233, 236, 237, 463, 464, 465, 3712]}
        c_decoder = Bridge()
        for bch, lengths in cases.items():
            for bits in lengths:
                with self.subTest(bch=bch, bits=bits):
                    source = pack_bits(int('10' * ((bits+1)//2), 2) & ((1 << bits)-1), bits)
                    packets, manifest = wrap_block(source, bits, 'SysInfoType5', bch, start_sfn=100)
                    self.assertEqual(len(packets), fragment_count(bits, bch))
                    self.assertEqual(reassemble([p['data'] for p in packets], 'SysInfoType5', bits, bch), source)
                    for p in packets:
                        self.assertEqual((len(p['data']), p['result']['bits'], p['data'][-1] & 3), (31, 246, 0))
                        der, consumed = c_decoder.decode(manifest['container_type'], p['data'])
                        obj = resolve_type(manifest['container_type'])[1]
                        obj.from_ber(der)
                        self.assertEqual(obj.to_uper(), p['data'])
                        self.assertEqual(consumed, 246)

    def test_normal_sib5_loses_only_outer_per_padding(self):
        path = ROOT / 'generator/examples/fdd/normal/SysInfoType5.asn1'
        data, bits, name, _ = load_block(path)
        packets, manifest = wrap_block(data, bits, name, schedule=ROOT / 'generator/schedules/fdd/schedule.json')
        self.assertEqual((bits, len(packets)), (398, 2))
        self.assertEqual([p['result']['source_fragment_bits'] for p in packets], [222, 176])
        self.assertEqual([p['result']['sib_fixed_padding_bits'] for p in packets], [0, 46])
        self.assertEqual([p['result']['segment_kind'] for p in packets], ['first', 'last'])
        self.assertEqual(reassemble([p['data'] for p in packets], name, bits), data)

    def test_over_16_segments_and_obsolete_or_wrong_channel_types_are_rejected(self):
        for bch, bits in [(1, 3553), (2, 3713)]:
            with self.assertRaisesRegex(ValueError, 'only 16'):
                wrap_block(pack_bits(0, bits), bits, 'SysInfoType5', bch)
        for name, bch in [('SysInfoType8', 1), ('SysInfoType9', 2), ('SysInfoType10', 1),
                           ('MasterInformationBlock', 2), ('SysInfoTypeSB3', 1), ('RRCConnectionSetup', 1)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                sib_tag(name, bch)

    def test_extension_type_uses_schedule_not_an_invented_prefix(self):
        self.assertEqual(sib_tag('SysInfoType19', 1), 'extensionType')
        self.assertEqual(sib_tag('SysInfoType19', 2), 'systemInformationBlockType19')
        packets, manifest = wrap_block(b'\xa0', 3, 'SysInfoType19', 1)
        self.assertTrue(manifest['type_identified_by_schedule'])
        obj = resolve_type('BCCH-BCH-Message')[1]
        obj.from_uper(packets[0]['data'])
        field, length = obj.get_val()['message']['payload'][1]['sib-Data-fixed']
        self.assertEqual(field >> (length - 3), 5)

    def test_sfn_prime_and_timing_rules(self):
        packets, _ = wrap_block(pack_bits(0, 445), 445, 'SysInfoType5', start_sfn=100, step=4)
        self.assertEqual([p['result']['sfn_prime'] for p in packets], [50, 52, 54])
        for timing in [{'start_sfn': 1}, {'start_sfn': 4094}, {'step': 3}, {'sfns': [2, 2, 4]}]:
            with self.subTest(timing=timing), self.assertRaises(ValueError):
                wrap_block(pack_bits(0, 445), 445, 'SysInfoType5', **timing)
        with self.assertRaises(ValueError):
            wrap_block(pack_bits(0, 889), 889, 'MasterInformationBlock')
        with self.assertRaises(ValueError):
            wrap_block(b'\0', 1, 'MasterInformationBlock', start_sfn=2)
        wrap_block(pack_bits(0, 889), 889, 'MasterInformationBlock', duplex='tdd', mib_period=16)
        with self.assertRaises(ValueError):
            wrap_block(b'\0', 1, 'SysInfoTypeSB3', 2, start_sfn=0)

    def test_changed_payload_rejects_stale_schedule(self):
        plan = {'rows': [{'type': 'SysInfoType5', 'bch': 1, 'seg_count': 1,
                           'period_frames': 1024, 'segment_sfn': [4]}]}
        with self.assertRaisesRegex(ValueError, 'changed'):
            wrap_block(pack_bits(0, 227), 227, 'SysInfoType5', schedule=plan)

    def test_raw_payload_bit_length_inference_and_metadata(self):
        expected, result = encode_value('v SysInfoType20 ::= { hNBName \'554D5453204C4142\'H }')
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            path = Path(tmp) / 'sib.uper'
            path.write_bytes(expected)
            data, bits, name, _ = load_block(path, 'SysInfoType20')
            self.assertEqual((data, bits, name), (expected, result['bits'], 'SysInfoType20'))
            path.with_suffix('.json').write_text(json.dumps(result))
            self.assertEqual(load_block(path)[:3], (data, bits, name))

    def test_bundle_formats_and_reassembly_manifest(self):
        packets, manifest = wrap_block(pack_bits(0x12345, 30), 30, 'SysInfoType5')
        forms = render_packets(packets)
        for key in ('python-list', 'python-bytes'):
            namespace = {}
            exec(forms[key], namespace)
            self.assertEqual([bytes(v) for v in namespace['bcch_messages']], [p['data'] for p in packets])
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            write_packets(tmp, packets, manifest)
            self.assertEqual(reassemble_manifest(Path(tmp) / 'messages.json')[0], pack_bits(0x12345, 30))

    def test_padding_corruption_order_and_missing_messages(self):
        packets, _ = wrap_block(pack_bits(1, 445), 445, 'SysInfoType5')
        buffers = [p['data'] for p in packets]
        for modified in [buffers[:-1], [buffers[0], buffers[2], buffers[1]],
                          [buffers[0], buffers[1], buffers[2][:-1] + bytes([buffers[2][-1] | 1])]]:
            with self.assertRaises(ValueError):
                reassemble(modified, 'SysInfoType5', 445)
        with self.assertRaises(ValueError):
            wrap_block(b'\xff', 3, 'SysInfoType5')


if __name__ == '__main__':
    unittest.main()
