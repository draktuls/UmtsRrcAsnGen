"""Release 14 compatibility across payloads, enclosing PDUs and broadcast segments."""
import unittest

from asn1_value import ROOT, decode_value, encode_value, parse_value
from generator_pkg.bcch import wrap_block
from generator_pkg.downlink import assignment, wrap_file


HSPA = ROOT / 'generator/hspa-examples'


class Release14Tests(unittest.TestCase):
    def test_shared_setup_and_distinct_bearer_vectors(self):
        for folder, name, channel, outer in (
            (HSPA, 'RRCConnectionSetup', 'ccch', 'DL-CCCH-Message'),
            (HSPA / 'r14', 'RadioBearerSetup', 'dcch', 'DL-DCCH-Message'),
            (HSPA / 'r14/cs-tm', 'RadioBearerSetup', 'dcch', 'DL-DCCH-Message'),
        ):
            with self.subTest(folder=folder):
                data, info, _ = wrap_file(folder / (name + '.asn1'), channel, rrc_release='r14')
                self.assertEqual(data, (folder / (outer + '.uper')).read_bytes())
                self.assertEqual(info['rrc_release_audit']['reference_bits'], info['bits'])
                self.assertEqual(info['payload_hex'], (folder / (name + '.uper')).read_bytes().hex())
                decode_value(data, outer, rrc_release='r14')

    def test_sib_and_mib_checked_before_segmentation(self):
        folder = HSPA / 'common-hsdsch'
        for name in ('SysInfoType5', 'MasterInformationBlock'):
            raw, info = encode_value((folder / (name + '.asn1')).read_text(), engine='compare', rrc_release='r14')
            self.assertEqual(raw, (folder / (name + '.uper')).read_bytes())
            packets, report = wrap_block(raw, info['bits'], name, schedule=folder / 'schedule.json', rrc_release='r14')
            self.assertEqual(report['source_release_audit']['standard'], '3GPP TS 25.331 V14.5.0')
            self.assertTrue(all(p['result']['rrc_release_audit']['reference_uper_match'] for p in packets))
            with self.assertRaisesRegex(ValueError, 'bit count'):
                wrap_block(raw, info['bits'] - 1, name, rrc_release='r14')

    def test_r15_rejected_for_text_and_binary(self):
        for ext in ('asn1', 'uper'):
            with self.assertRaisesRegex(ValueError, 'Release 14'):
                wrap_file(HSPA / ('RadioBearerSetup.' + ext), 'dcch', 'RadioBearerSetup',
                          bits=384, rrc_release='r14')
        with self.assertRaisesRegex(ValueError, 'Release 14'):
            decode_value((HSPA / 'DL-DCCH-Message.uper').read_bytes(), 'DL-DCCH-Message', rrc_release='r14')

    def test_later_enum_and_opaque_extension_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Release 14'):
            encode_value('v AccessStratumReleaseIndicator ::= rel-15', rrc_release='r14')
        _, obj = parse_value((HSPA / 'RRCConnectionSetup.asn1').read_text())
        value = obj.get_val()
        current = value[1]['criticalExtensions']
        while current[0] == 'criticalExtensions':
            current = current[1]
        current[1]['rrcConnectionSetup-r12-add-ext'] = (1, 1)
        with self.assertRaisesRegex(ValueError, 'opaque extension'):
            encode_value(assignment('RRCConnectionSetup', value), rrc_release='r14')
