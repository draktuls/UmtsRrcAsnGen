"""Check the R11 ceiling and the HSPA fixtures used by the portable wrappers."""
import unittest

from asn1_value import ROOT, decode_value, encode_value
from generator_pkg.bcch import wrap_block
from generator_pkg.downlink import wrap_file


HSPA = ROOT / 'generator/hspa-examples'


class Release11Tests(unittest.TestCase):
    def test_setup_and_bearers_decode_in_release_11(self):
        import rrc_r11_ref
        for folder, name, channel, container, bits in (
            (HSPA / 'r11', 'RRCConnectionSetup', 'ccch', 'DL-CCCH-Message', 1365),
            (HSPA / 'r11', 'RadioBearerSetup', 'dcch', 'DL-DCCH-Message', 379),
            (HSPA / 'r11/cs-tm', 'RadioBearerSetup', 'dcch', 'DL-DCCH-Message', 388),
        ):
            with self.subTest(folder=folder, name=name):
                data, info, _ = wrap_file(folder / (name + '.asn1'), channel, rrc_release='r11')
                self.assertEqual(info['rrc_release_audit']['reference_bits'], bits)
                self.assertEqual(info['payload_hex'], (folder / (name + '.uper')).read_bytes().hex())
                self.assertEqual(data, (folder / (container + '.uper')).read_bytes())
                ref = getattr(rrc_r11_ref.R11Ref_Class_definitions, container.replace('-', '_'))
                ref.from_uper(data)
                self.assertEqual((ref.to_uper(), ref._to_per_ws().get_bl()), (data, bits))
                self.assertIn('-r11 {', decode_value(data, container, rrc_release='r11'))

    def test_shared_broadcast_vectors(self):
        folder = HSPA / 'common-hsdsch'
        for name, subdir in [('SysInfoType5', 'sib5-bcch'), ('MasterInformationBlock', 'mib-bcch')]:
            data, info = encode_value((folder / (name + '.asn1')).read_text(), engine='compare', rrc_release='r11')
            packets, report = wrap_block(data, info['bits'], name, schedule=folder / 'schedule.json', rrc_release='r11')
            self.assertEqual(report['source_release_audit']['standard'], '3GPP TS 25.331 V11.18.0')
            self.assertEqual(data, (folder / (name + '.uper')).read_bytes())
            for i, packet in enumerate(packets):
                self.assertEqual(packet['data'], (folder / subdir / f'bcch_{i:03}.bin').read_bytes())

    def test_rejects_newer_critical_extensions_and_enumerators(self):
        for folder, name, channel in [(HSPA, 'RRCConnectionSetup', 'ccch'),
                                      (HSPA / 'r14', 'RadioBearerSetup', 'dcch')]:
            for ext in ('asn1', 'uper'):
                with self.subTest(name=name, ext=ext), self.assertRaisesRegex(ValueError, 'Release 11'):
                    wrap_file(folder / (name + '.' + ext), channel, name, rrc_release='r11')
        with self.assertRaisesRegex(ValueError, 'Release 11'):
            encode_value('v AccessStratumReleaseIndicator ::= rel-12', rrc_release='r11')
