"""Cross-codec logical-channel wrapping, bit boundaries and payload recovery."""
import json
from pathlib import Path
import tempfile
import unittest

from asn1_value import ROOT, encode_value, resolve_type
from generator_pkg.bridge import Bridge
from generator_pkg.channels import data_bearer, setup
from generator_pkg.downlink import (assignment, message_types, unwrap_file, unwrap_payload,
                                     wrap_file, wrap_payload, write_downlink)
from generator_pkg.profiles import Builder

PRODUCT = ROOT / 'generator'


class DownlinkTests(unittest.TestCase):
    def test_ul_dcch_round_trip_and_direction(self):
        name = 'SecurityModeComplete'
        source = PRODUCT / 'post-setup-examples' / name / (name + '.asn1')
        pdu, meta, _ = wrap_file(source, 'ul-dcch', integrity_mac=b'\x55\x66\x77\x88',
                                 integrity_sequence=0)
        self.assertEqual(pdu, source.with_name('UL-DCCH-Message.uper').read_bytes())
        self.assertEqual((meta['channel'], meta['message_choice']), ('UL-DCCH', 'securityModeComplete'))
        payload, extracted, _ = unwrap_payload(pdu, 'ul-dcch', bits=meta['bits'])
        self.assertEqual(payload, source.with_suffix('.uper').read_bytes())
        self.assertEqual(extracted['integrity_mac'], '55667788')
        with self.assertRaisesRegex(ValueError, 'not a payload of DL-DCCH-Message'):
            wrap_file(source, 'dcch')
        with self.assertRaisesRegex(ValueError, 'not a payload of UL-DCCH-Message'):
            wrap_file(PRODUCT / 'examples/tutorial/RadioBearerSetup-RB5-fdd.asn1', 'ul-dcch')

    def cross_decode(self, data, result):
        der, bits = Bridge(fixed=True).decode(result['type'], data)
        _, obj = resolve_type(result['type'])
        obj.from_ber(der)
        self.assertEqual(obj.to_uper(), data)
        self.assertEqual(bits, result['bits'])

    def test_all_connection_setups_match_existing_ccch_examples(self):
        catalog = json.loads((PRODUCT / 'catalog.json').read_text())
        setups = [r for r in catalog['examples'] if r['type'] == 'RRCConnectionSetup']
        self.assertEqual(len(setups), 12)
        for row in setups:
            with self.subTest(path=row['path']):
                source = PRODUCT / row['path']
                data, result, _ = wrap_file(source, 'ccch')
                recovered, meta, _ = unwrap_payload(data, 'ccch')
                self.assertEqual(recovered.hex(), row['hex'])
                self.assertEqual(meta['bits'], row['bits'])
                self.assertEqual(result['bits'], row['bits'] + 4)
                self.cross_decode(data, result)
                if row['profile'] in ('minimal', 'normal', 'extreme'):
                    expected = source.with_name(source.name.replace('RRCConnectionSetup', 'DL-CCCH-Message')).with_suffix('.uper')
                    self.assertEqual(data, expected.read_bytes())

    def test_dcch_am_um_tm_radio_bearer_setup(self):
        for duplex in ('fdd', 'tdd'):
            for mode in ('am', 'um', 'tm'):
                with self.subTest(duplex=duplex, mode=mode):
                    text = assignment('RadioBearerSetup', data_bearer(mode=mode, duplex=duplex))
                    payload, expected = encode_value(text, engine='compare')
                    data, result, _ = wrap_payload(payload, 'RadioBearerSetup', 'dcch')
                    self.assertEqual(result['bits'], expected['bits'] + 6)
                    self.assertEqual(unwrap_payload(data, 'dcch')[0], payload)
                    self.cross_decode(data, result)

    def test_every_active_choice_is_supported_by_both_codecs(self):
        self.assertEqual((len(message_types('ccch')), len(message_types('dcch'))), (5, 31))
        for channel in ('ccch', 'dcch'):
            for name in message_types(channel):
                with self.subTest(channel=channel, type=name):
                    value = setup('minimal', 'fdd')[2] if name == 'RRCConnectionSetup' else Builder('minimal').build(name)[2]
                    payload, _ = encode_value(assignment(name, value), engine='compare')
                    data, result, _ = wrap_payload(payload, name, channel)
                    self.assertTrue(result['match'])
                    self.assertEqual(unwrap_payload(data, channel)[0], payload)
                    self.cross_decode(data, result)

    def test_raw_hex_asn1_inputs_and_all_exported_forms(self):
        source = PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1'
        expected, meta, _ = wrap_file(source, 'ccch')
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            folder = Path(tmp)
            raw = folder / 'payload.uper'
            raw.write_bytes(source.with_suffix('.uper').read_bytes())
            hexf = folder / 'payload.hex'
            hexf.write_text('0x' + raw.read_bytes().hex(' '))
            raw.with_suffix('.json').write_text(json.dumps({'type': 'RRCConnectionSetup', 'bits': meta['payload_bits']}))
            for path in (raw, hexf):
                data, result, text = wrap_file(path, 'ccch')
                self.assertEqual(data, expected)
                out = folder / 'output'
                write_downlink(out, data, result, text, 'wrapped')
                for suffix in ('.list.py', '.bytes.py'):
                    namespace = {}
                    exec((out / ('DL-CCCH-Message' + suffix)).read_text(), namespace)
                    self.assertEqual(bytes(namespace['wrapped']), expected)
                    self.assertEqual(namespace['wrapped_bits'], result['bits'])
                self.assertEqual(bytes.fromhex((out / 'DL-CCCH-Message.hex').read_text()), expected)
                for suffix in ('.asn1', '.bin', '.hex'):
                    recovered, recovered_meta, _ = unwrap_file(out / ('DL-CCCH-Message' + suffix), 'ccch')
                    self.assertEqual(recovered, raw.read_bytes())
                    self.assertEqual(recovered_meta['bits'], meta['payload_bits'])

    def test_integrity_fields_are_preserved_without_claiming_authentication(self):
        payload, source = encode_value("v DownlinkDirectTransfer ::= r3 : { downlinkDirectTransfer-r3 { rrc-TransactionIdentifier 2, cn-DomainIdentity ps-domain, nas-Message '0080FF'H } }", engine='compare')
        data, result, _ = wrap_payload(payload, 'DownlinkDirectTransfer', 'dcch',
            integrity_mac=bytes.fromhex('89abcdef'), integrity_sequence=15)
        self.assertEqual(result['bits'], source['bits'] + 42)
        self.assertFalse(result['integrity_mac_computed'])
        recovered, meta, _ = unwrap_payload(data, 'dcch')
        self.assertEqual(recovered, payload)
        self.assertEqual((meta['integrity_mac'], meta['integrity_sequence']), ('89abcdef', 15))
        self.assertFalse(meta['integrity_mac_verified'])
        self.cross_decode(data, result)

    def test_wrong_channel_reserved_and_nested_values_are_rejected(self):
        for channel, name in [('ccch', 'RadioBearerSetup'), ('dcch', 'RRCConnectionSetup'),
                              ('ccch', 'DL-CCCH-Message'), ('dcch', 'DL-DCCH-Message'),
                              ('ccch', 'ETWSPrimaryNotificationWithSecurity'), ('dcch', 'SysInfoType5')]:
            with self.subTest(channel=channel, type=name), self.assertRaisesRegex(ValueError, 'not a payload'):
                wrap_payload(b'\0', name, channel)
        for channel, branch in [('ccch', 'spare1'), ('dcch', 'spare1')]:
            container = 'DL-' + channel.upper() + '-Message'
            data, _ = encode_value(assignment(container, {'message': (branch, 0)}), engine='compare')
            with self.assertRaisesRegex(ValueError, 'reserved'):
                unwrap_payload(data, channel)

    def test_incorrect_bits_padding_and_integrity_fail_before_writing(self):
        source = PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1'
        payload, meta = encode_value("v DownlinkDirectTransfer ::= r3 : { downlinkDirectTransfer-r3 { rrc-TransactionIdentifier 2, cn-DomainIdentity ps-domain, nas-Message '0080FF'H } }", engine='compare')
        self.assertNotEqual(meta['padding_bits'], 0)
        for data, bits in [(payload, meta['bits'] + 1), (payload + b'\0', None),
                            (payload[:-1] + bytes([payload[-1] | 1]), None)]:
            with self.subTest(bits=bits), self.assertRaises(ValueError):
                wrap_payload(data, 'DownlinkDirectTransfer', 'dcch', bits)
        for kwargs in [{'integrity_mac': b'1234'}, {'integrity_sequence': 0},
                       {'integrity_mac': b'123', 'integrity_sequence': 0},
                       {'integrity_mac': b'1234', 'integrity_sequence': 16}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                wrap_payload(payload, 'DownlinkDirectTransfer', 'dcch', **kwargs)
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            raw = Path(tmp) / 'DL-CCCH-Message.bin'
            data, result, text = wrap_file(source, 'ccch')
            raw.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                write_downlink(raw.parent, data, result, text, source=raw)
            self.assertEqual(raw.read_bytes(), data)


if __name__ == '__main__':
    unittest.main()
