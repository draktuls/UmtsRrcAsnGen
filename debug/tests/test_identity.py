"""IMSI overrides preserve identity digits, message contents and UPER agreement."""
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

from asn1_value import ROOT, encode_value, parse_value, resolve_type
from generator import main
from generator_pkg.bridge import Bridge, native_executable
from generator_pkg.downlink import assignment, unwrap_payload, wrap_file, wrap_payload
from generator_pkg.identity import validate_imsi, with_imsi
from generator_pkg.profiles import Builder

PRODUCT = ROOT / 'generator'
IMSI = '001010123456789'


def setup_identity(value):
    body = value[1]['rrcConnectionSetup-r3'] if value[0] == 'r3' else value[1]
    return body['initialUE-Identity']


class IdentityTests(unittest.TestCase):
    def test_ascii_digits_lengths_and_leading_zeros(self):
        for imsi in ('000001', IMSI, '123456789012345'):
            self.assertEqual(validate_imsi(imsi), imsi)
        for invalid in ('', '12345', '1234567890123456', '123456789012345678901',
                        ' 001010123456789', '001010123456789 ', '00101 0123456789',
                        '+001010123456789', '00101012345678a', '001010123456789\n',
                        '\u0660\u0660\u0661\u0660\u0661\u0660', '\uff10' * 15, 123456, None):
            with self.subTest(value=repr(invalid)), self.assertRaisesRegex(ValueError, '6..15 ASCII'):
                validate_imsi(invalid)

    def test_all_setup_profiles_and_release_paths_change_only_the_identity(self):
        catalog = json.loads((PRODUCT / 'catalog.json').read_text())
        rows = [r for r in catalog['examples'] if r['type'] == 'RRCConnectionSetup']
        self.assertEqual(len(rows), 12)
        for row in rows:
            with self.subTest(path=row['path']):
                text = (PRODUCT / row['path']).read_text()
                _, obj = parse_value(text)
                before = copy.deepcopy(obj.get_val())
                expected = copy.deepcopy(before)
                body = expected[1]['rrcConnectionSetup-r3'] if expected[0] == 'r3' else expected[1]
                body['initialUE-Identity'] = ('imsi', [int(d) for d in IMSI])
                changed, info = with_imsi(obj, obj.get_val(), IMSI)
                self.assertEqual(changed, expected)
                self.assertEqual(obj.get_val(), before)
                self.assertEqual((info['imsi'], len(info['imsi_fields'])), (IMSI, 1))
                data, result = encode_value(text, engine='compare', imsi=IMSI)
                self.assertTrue(result['match'])
                der, bits = Bridge(fixed=True).decode('RRCConnectionSetup', data)
                _, decoded = resolve_type('RRCConnectionSetup')
                decoded.from_ber(der)
                # DER may omit explicitly supplied ASN.1 DEFAULT values.
                # Check the identity and the full canonical UPER production.
                self.assertEqual(setup_identity(decoded.get_val()), ('imsi', list(map(int, IMSI))))
                self.assertEqual(decoded.to_uper(), data)
                self.assertEqual(bits, result['bits'])

    def test_temporary_identity_is_replaced_by_the_imsi_choice(self):
        text = (PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1').read_text()
        _, obj = parse_value(text)
        value = copy.deepcopy(obj.get_val())
        temporary = ('tmsi-and-LAI', {'tmsi': (0xDEADBEEF, 32), 'lai': {
            'plmn-Identity': {'mcc': [0, 0, 1], 'mnc': [0, 1]}, 'lac': (0x1234, 16)}})
        value[1]['rrcConnectionSetup-r3']['initialUE-Identity'] = temporary
        text = assignment('RRCConnectionSetup', value)
        data, result = encode_value(text, engine='compare', imsi=IMSI)
        der, _ = Bridge().decode('RRCConnectionSetup', data)
        _, obj = resolve_type('RRCConnectionSetup')
        obj.from_ber(der)
        self.assertEqual(setup_identity(obj.get_val()), ('imsi', list(map(int, IMSI))))
        self.assertTrue(result['imsi_overridden'])
        self.assertEqual(value[1]['rrcConnectionSetup-r3']['initialUE-Identity'], temporary)

    def test_already_wrapped_ccch_and_connection_reject(self):
        for name in ('RRCConnectionSetup', 'RRCConnectionReject'):
            value = Builder('minimal').build(name)[2]
            text = assignment(name, value)
            source, _ = encode_value(text, engine='compare')
            wrapped, result, container_text = wrap_payload(source, name, 'ccch', imsi=IMSI)
            prewrapped, _, plain_container = wrap_payload(source, name, 'ccch')
            direct, direct_result = encode_value(plain_container, engine='compare', imsi=IMSI)
            self.assertEqual(direct, wrapped)
            self.assertTrue(direct_result['match'])
            extracted, _, _ = unwrap_payload(wrapped, 'ccch')
            self.assertEqual(extracted, encode_value(text, engine='compare', imsi=IMSI)[0])
            self.assertNotEqual(prewrapped, wrapped)
            self.assertEqual(result['imsi'], IMSI)

    def test_asn1_binary_hex_inputs_recompute_lengths_after_override(self):
        source_text = (PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1').read_text()
        source, before = encode_value(source_text, engine='compare', imsi='000001')
        expected, after = encode_value(source_text, engine='compare', imsi=IMSI)
        self.assertNotEqual(before['bits'], after['bits'])
        from asn1_value import decode_value
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            folder = Path(tmp).resolve()
            self.assertTrue(folder.is_relative_to((ROOT / 'debug').resolve()))
            raw, hexfile, asn = (folder / ('source' + s) for s in ('.uper', '.hex', '.asn1'))
            raw.write_bytes(source)
            hexfile.write_text(source.hex(' '))
            asn.write_text(decode_value(source, 'RRCConnectionSetup'))
            raw.with_suffix('.json').write_text(json.dumps(before))
            outputs = []
            for path in (asn, raw, hexfile):
                data, result, _ = wrap_file(path, 'ccch', imsi=IMSI)
                outputs.append(data)
                recovered, meta, _ = unwrap_payload(data, 'ccch')
                self.assertEqual(recovered, expected)
                self.assertEqual(meta['bits'], after['bits'])
                self.assertEqual(result['source_payload_bits'], before['bits'])
                self.assertEqual(result['source_payload_hex'], source.hex())
                self.assertEqual(result['payload_hex'], expected.hex())
                self.assertEqual(result['bits'], after['bits'] + 4)
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(outputs[1], outputs[2])
            with self.assertRaisesRegex(ValueError, 'bit count'):
                wrap_payload(source, 'RRCConnectionSetup', 'ccch', bits=after['bits'], imsi=IMSI)

    def test_inapplicable_messages_reject_imsi(self):
        for name in ('SysInfoType5', 'CellUpdateConfirm-CCCH', 'RRCConnectionRelease-CCCH', 'URAUpdateConfirm-CCCH'):
            value = Builder('minimal').build(name)[2]
            text = assignment(name, value)
            with self.subTest(type=name), self.assertRaisesRegex(ValueError, 'no InitialUE-Identity'):
                encode_value(text, engine='compare', imsi=IMSI)
        with self.assertRaisesRegex(ValueError, 'CCCH wrapper'):
            wrap_payload(b'\0', 'RadioBearerSetup', 'dcch', imsi=IMSI)

    def test_cli_encode_ccch_add_srb_and_errors_before_output(self):
        source = PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1'
        original = source.read_bytes()
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            folder = Path(tmp).resolve()
            self.assertTrue(folder.is_relative_to((ROOT / 'debug').resolve()))
            with contextlib.redirect_stdout(io.StringIO()):
                main(['encode', str(source), '--imsi', IMSI, '--out-dir', str(folder / 'raw')])
                main(['ccch', str(source), '--imsi', IMSI, '--out-dir', str(folder / 'ccch')])
                main(['add-srb', str(source), '--id', '4', '--imsi', IMSI, '-o', str(folder / 'edited.asn1')])
            raw = (folder / 'raw/RRCConnectionSetup.bin').read_bytes()
            wrapped = (folder / 'ccch/DL-CCCH-Message.bin').read_bytes()
            self.assertEqual(unwrap_payload(wrapped, 'ccch')[0], raw)
            _, edited = parse_value((folder / 'edited.asn1').read_text())
            self.assertEqual(setup_identity(edited.get_val()), ('imsi', list(map(int, IMSI))))
            self.assertEqual(len(edited.get_val()[1]['rrcConnectionSetup-r3']['srb-InformationSetupList']), 4)
            sentinel = folder / 'existing.bin'
            sentinel.write_bytes(b'unchanged')
            for command, path, imsi in [('encode', source, '12345'), ('ccch', source, 'bad'),
                    ('encode', PRODUCT / 'examples/fdd/normal/SysInfoType5.asn1', IMSI)]:
                out = folder / 'must-not-exist'
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    main([command, str(path), '--imsi', imsi, '-o', str(sentinel), '--out-dir', str(out)])
                self.assertEqual(error.exception.code, 2)
                self.assertFalse(out.exists())
                self.assertEqual(sentinel.read_bytes(), b'unchanged')
        self.assertEqual(source.read_bytes(), original)

    def test_original_c_value_frontend_accepts_imsi(self):
        native = native_executable('asn1_value')
        if not native.is_file():
            self.skipTest('Build the original C value frontend first')
        source = PRODUCT / 'examples/fdd/normal/RRCConnectionSetup.asn1'
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as tmp:
            folder = Path(tmp).resolve()
            self.assertTrue(folder.is_relative_to((ROOT / 'debug').resolve()))
            output = folder / 'setup with IMSI.uper'
            env = {**os.environ, 'SIB5_PYTHON': sys.executable}
            result = subprocess.run([str(native), 'encode', str(source), '--imsi', IMSI,
                                     '--engine', 'compare', '-o', str(output)],
                                    cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['imsi'], IMSI)
            self.assertEqual(output.read_bytes(), encode_value(source.read_text(), engine='compare', imsi=IMSI)[0])


if __name__ == '__main__':
    unittest.main()
