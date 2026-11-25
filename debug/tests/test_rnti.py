"""Allocated U/C-RNTIs, current addressing U-RNTI, and transaction IDs."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from asn1_value import ROOT, decode_value, encode_value, parse_value, resolve_type
from generator import main
from generator_pkg.bridge import Bridge, native_executable
from generator_pkg.downlink import assignment, unwrap_payload, wrap_file, wrap_payload
from generator_pkg.identity import normalize_rntis, unsigned_identifier, with_rntis, with_transaction_id
from generator_pkg.profiles import Builder

PRODUCT = ROOT / 'generator'
SETTINGS = {'srnc_identity': 1, 's_rnti': 1, 'c_rnti': 1, 'transaction_id': 0}


def setup_bodies(value):
    if value[0] == 'r3':
        body = value[1]['rrcConnectionSetup-r3']
        return body, body
    extensions = value[1]['criticalExtensions']
    while extensions[0] == 'criticalExtensions':
        extensions = extensions[1]
    body = next(v for k, v in extensions[1].items() if k.startswith('rrcConnectionSetup-r'))
    return body, value[1]


class RNTITests(unittest.TestCase):
    def test_numeric_ranges_formats_conflicts_and_transaction_zero(self):
        limits = {'srnc_identity': 0xFFF, 's_rnti': 0xFFFFF, 'u_rnti': 0xFFFFFFFF,
                  'c_rnti': 0xFFFF, 'address_u_rnti': 0xFFFFFFFF}
        for key, limit in limits.items():
            for value in (0, limit, str(limit), hex(limit), '000001'):
                with self.subTest(key=key, value=value):
                    self.assertEqual(normalize_rntis(**{key: value})[key], int(value, 16) if isinstance(value, str) and value.startswith('0x') else int(value))
            for value in (-1, limit + 1, str(limit + 1), '1.0', '0x', '0xGG', ' 1', '1 ', True, 1.0, '\uff11'):
                with self.subTest(key=key, invalid=value), self.assertRaisesRegex(ValueError, '--' + key.replace('_', '-')):
                    normalize_rntis(**{key: value})
        with self.assertRaisesRegex(ValueError, 'cannot be supplied together'):
            normalize_rntis(u_rnti=0x00100001, srnc_identity=1)
        self.assertEqual(unsigned_identifier('0', 2, '--transaction-id'), 0)
        for invalid in (-1, 4, '4', '0x4', 'bad', True):
            with self.assertRaisesRegex(ValueError, '--transaction-id'):
                unsigned_identifier(invalid, 2, '--transaction-id')

    def test_all_setups_keep_other_fields_and_match_both_encoders(self):
        rows = json.loads((PRODUCT / 'catalog.json').read_text())['examples']
        rows = [r for r in rows if r['type'] == 'RRCConnectionSetup']
        self.assertEqual(len(rows), 12)
        for row in rows:
            with self.subTest(path=row['path']):
                text = (PRODUCT / row['path']).read_text()
                _, obj = parse_value(text)
                original = copy.deepcopy(obj.get_val())
                expected = copy.deepcopy(original)
                body, transaction_body = setup_bodies(expected)
                body['new-U-RNTI'] = {'srnc-Identity': (1, 12), 's-RNTI': (1, 20)}
                body['new-c-RNTI'] = (1, 16)
                transaction_body['rrc-TransactionIdentifier'] = 0
                changed, _ = with_rntis(obj, obj.get_val(), srnc_identity=1, s_rnti=1, c_rnti=1)
                changed, _ = with_transaction_id(obj, changed, 0)
                self.assertEqual(changed, expected)
                self.assertEqual(obj.get_val(), original)
                data, result = encode_value(text, engine='compare', **SETTINGS)
                der, bits = Bridge(fixed=True).decode('RRCConnectionSetup', data)
                _, decoded = resolve_type('RRCConnectionSetup')
                decoded.from_ber(der)
                body, transaction_body = setup_bodies(decoded.get_val())
                self.assertEqual(body['new-U-RNTI'], expected_urnti(1, 1))
                self.assertEqual(body['new-c-RNTI'], (1, 16))
                self.assertEqual(transaction_body['rrc-TransactionIdentifier'], 0)
                self.assertEqual(decoded.to_uper(), data)
                self.assertEqual(bits, result['bits'])
                self.assertEqual(result['rnti_values']['u_rnti'], 0x00100001)
                self.assertEqual(result['transaction_id'], 0)

    def test_full_urnti_components_preservation_and_bit_boundaries(self):
        text = (PRODUCT / 'examples/fdd/minimal/RRCConnectionSetup.asn1').read_text()
        for srnc, srnti in ((0, 0), (1, 1), (0xABC, 0x54321), (0xFFF, 0xFFFFF)):
            parts, meta = encode_value(text, engine='compare', srnc_identity=srnc, s_rnti=srnti)
            combined, _ = encode_value(text, engine='compare', u_rnti=(srnc << 20) | srnti)
            self.assertEqual(parts, combined)
            self.assertEqual(meta['rnti_values']['u_rnti'], (srnc << 20) | srnti)
        _, obj = parse_value(text)
        changed, _ = with_rntis(obj, obj.get_val(), srnc_identity=0x123)
        body, _ = setup_bodies(changed)
        self.assertEqual(body['new-U-RNTI'], expected_urnti(0x123, 1))
        changed, _ = with_rntis(obj, obj.get_val(), s_rnti=0x12345)
        self.assertEqual(setup_bodies(changed)[0]['new-U-RNTI'], expected_urnti(1, 0x12345))
        _, obj = parse_value(text)
        value = copy.deepcopy(obj.get_val())
        setup_bodies(value)[0].pop('new-c-RNTI')
        obj.set_val(value)
        changed, _ = with_rntis(obj, obj.get_val(), c_rnti=1)
        self.assertEqual(setup_bodies(changed)[0]['new-c-RNTI'], (1, 16))

    def test_addressing_and_new_allocation_remain_independent(self):
        value = Builder('minimal').build('CellUpdateConfirm-CCCH')[2]
        text = assignment('CellUpdateConfirm-CCCH', value)
        data, _ = encode_value(text, engine='compare', address_u_rnti=0x00100001, u_rnti=0x00200003)
        _, obj = parse_value(decode_value(data, 'CellUpdateConfirm-CCCH'))
        changed = obj.get_val()[1]
        self.assertEqual(changed['u-RNTI'], expected_urnti(1, 1))
        self.assertEqual(changed['cellUpdateConfirm-r3']['new-U-RNTI'], expected_urnti(2, 3))
        data, _ = encode_value(text, engine='compare', u_rnti=0x00200003)
        _, obj = parse_value(decode_value(data, 'CellUpdateConfirm-CCCH'))
        self.assertEqual(obj.get_val()[1]['u-RNTI'], expected_urnti(0, 0))
        with self.assertRaisesRegex(ValueError, 'requires both'):
            encode_value(text, engine='compare', srnc_identity=1)
        value = Builder('minimal').build('RRCConnectionRelease-CCCH')[2]
        text = assignment('RRCConnectionRelease-CCCH', value)
        with self.assertRaisesRegex(ValueError, 'no new-U-RNTI'):
            encode_value(text, engine='compare', srnc_identity=1)
        self.assertTrue(encode_value(text, engine='compare', address_u_rnti=0x00100001)[1]['match'])

    def test_wrapping_raw_hex_and_existing_ccch_with_all_overrides(self):
        source = PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1'
        expected, _ = encode_value(source.read_text(), engine='compare', imsi='001010123456789', **SETTINGS)
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            folder = Path(tmp).resolve()
            self.assertTrue(folder.is_relative_to((ROOT / 'debug').resolve()))
            raw, hexf = folder / 'setup.uper', folder / 'setup.hex'
            raw.write_bytes(source.with_suffix('.uper').read_bytes())
            hexf.write_text(raw.read_bytes().hex())
            wrapped = []
            for path in (source, raw, hexf):
                data, meta, _ = wrap_file(path, 'ccch', 'RRCConnectionSetup', imsi='001010123456789', **SETTINGS)
                self.assertTrue(meta['match'])
                self.assertEqual(meta['rnti_values']['c_rnti'], 1)
                self.assertEqual(meta['transaction_id'], 0)
                self.assertEqual(unwrap_payload(data, 'ccch')[0], expected)
                wrapped.append(data)
            self.assertTrue(all(data == wrapped[0] for data in wrapped))
            existing = PRODUCT / 'examples/fdd/normal/DL-CCCH-Message.asn1'
            self.assertEqual(encode_value(existing.read_text(), engine='compare', imsi='001010123456789', **SETTINGS)[0], wrapped[0])

    def test_dcch_optional_allocations_and_capitalized_c_rnti(self):
        source = PRODUCT / 'examples/tutorial/RadioBearerSetup-RB5-fdd.asn1'
        data, meta, _ = wrap_file(source, 'dcch', u_rnti=0x00100001, c_rnti=1, transaction_id=3)
        self.assertTrue(meta['match'])
        payload, _, _ = unwrap_payload(data, 'dcch')
        _, obj = parse_value(decode_value(payload, 'RadioBearerSetup'))
        body = obj.get_val()[1]['radioBearerSetup-r3']
        self.assertEqual(body['new-U-RNTI'], expected_urnti(1, 1))
        self.assertEqual(body['new-C-RNTI'], (1, 16))
        self.assertEqual(body['rrc-TransactionIdentifier'], 3)
        self.assertTrue(meta['rnti_fields']['c_rnti'][0].endswith('.new-C-RNTI'))

    def test_cli_aliases_edited_recipe_native_frontend_and_invalid_output(self):
        source = PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1'
        options = ['--srnc-id', '1', '--s-rnti', '0x1', '--c-rnti', '0001', '--rrc-transaction-id', '0']
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            folder = Path(tmp).resolve()
            self.assertTrue(folder.is_relative_to((ROOT / 'debug').resolve()))
            edited = folder / 'edited.asn1'
            with contextlib.redirect_stdout(io.StringIO()):
                main(['encode', str(source), *options, '--out-dir', str(folder / 'raw')])
                main(['ccch', str(source), *options, '--out-dir', str(folder / 'ccch')])
                main(['add-srb', str(source), *options, '-o', str(edited)])
            _, obj = parse_value(edited.read_text())
            body, transaction_body = setup_bodies(obj.get_val())
            self.assertEqual(body['new-U-RNTI'], expected_urnti(1, 1))
            self.assertEqual(body['new-c-RNTI'], (1, 16))
            self.assertEqual(transaction_body['rrc-TransactionIdentifier'], 0)
            self.assertEqual(len(body['srb-InformationSetupList']), 4)
            data = (folder / 'ccch/DL-CCCH-Message.bin').read_bytes()
            self.assertEqual(unwrap_payload(data, 'ccch')[0], (folder / 'raw/RRCConnectionSetup.bin').read_bytes())
            native = native_executable('asn1_value')
            if native.is_file():
                run = subprocess.run([str(native), 'encode', str(source), *options, '--engine', 'compare', '-o', str(folder / 'native.uper')],
                    env={**os.environ, 'SIB5_PYTHON': sys.executable}, capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual((folder / 'native.uper').read_bytes(), (folder / 'raw/RRCConnectionSetup.bin').read_bytes())
            sentinel = folder / 'existing.bin'
            sentinel.write_bytes(b'unchanged')
            for bad in (['--srnc-identity', '4096'], ['--s-rnti', '1048576'], ['--c-rnti', '65536'],
                        ['--transaction-id', '4'], ['--u-rnti', '0x100000000'],
                        ['--u-rnti', '1', '--s-rnti', '1'], ['--address-u-rnti', '1']):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    main(['ccch', str(source), *bad, '-o', str(sentinel), '--out-dir', str(folder / 'bad')])
                self.assertEqual(error.exception.code, 2)
                self.assertFalse((folder / 'bad').exists())
                self.assertEqual(sentinel.read_bytes(), b'unchanged')


def expected_urnti(srnc, srnti):
    return {'srnc-Identity': (srnc, 12), 's-RNTI': (srnti, 20)}


if __name__ == '__main__':
    unittest.main()
