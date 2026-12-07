"""Check text-to-UPER conversion against the independent C fixture bytes."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from asn1_value import ROOT, encode_value, decode_value
from generator_pkg.bridge import native_executable
from compare_codecs import LABELS


class ValueNotationTests(unittest.TestCase):
    def test_historical_codec_only_fixtures_match_independent_c_bytes(self):
        for case, label in enumerate(LABELS):
            with self.subTest(case=case):
                name = ROOT / 'tests/fixtures/sib5' / f'{case:02d}-{label}'
                text = name.with_suffix('.asn1.txt').read_text()
                # Preserve the original differential corpus, including values
                # now rejected by the public procedure-level validator.
                data, result = encode_value(text, 'SysInfoType5', engine='compare', _transport_validation=False)
                self.assertEqual(data, name.with_suffix('.asn1c.uper').read_bytes())
                self.assertTrue(result['match'])
                decoded = decode_value(data, 'SysInfoType5')
                self.assertEqual(encode_value(decoded, _transport_validation=False)[0], data)

    def test_small_ie_uses_exact_uper_bit_length(self):
        data, result = encode_value('blocks NumberOfTransportBlocks ::= large : 512', engine='compare')
        self.assertEqual((data.hex(), result['bits'], result['padding_bits']), ('fdc0', 11, 5))

    def test_unknown_engine_raises_before_encoding(self):
        with self.assertRaisesRegex(ValueError, 'Unknown UPER encoder'):
            encode_value('NumberOfTransportBlocks ::= one : NULL', engine='comparison')

    def test_accepts_type_label_and_explicit_module(self):
        self.assertEqual(encode_value('InformationElements.NumberOfTransportBlocks ::= one : NULL')[0], b'\x40')

    def test_accepts_comments_and_binary_bit_strings(self):
        text = (ROOT / 'tests/fixtures/sib5/00-minimal-control.asn1.txt').read_text()
        text = text.replace("'FFFF'H", "'1111111111111111'B")
        data, _ = encode_value('-- message\n' + text + '\n-- done', 'SysInfoType5')
        self.assertEqual(data, (ROOT / 'tests/fixtures/sib5/00-minimal-control.asn1c.uper').read_bytes())

    def test_rejects_invalid_or_ambiguous_input(self):
        for text, selected in [
            ('{}', None),
            ('SysInfoType5 ::= {}', 'TransportFormatSet'),
            ('NumberOfTransportBlocks ::= large : 513', None),
            ('NumberOfTransportBlocks ::= one : NULL garbage', None),
            ('NumberOfTransportBlocks ::= one : NULL; NumberOfTransportBlocks ::= zero : NULL', None),
            ('SysInfoType5 ::= { sib6indicator FALSE }', None),
            ('MadeUpType ::= {}', None),
        ]:
            with self.subTest(text=text), self.assertRaises(Exception):
                encode_value(text, selected)

    def test_rejects_trailing_bytes_and_nonzero_padding(self):
        for data in [b'\x40\x00', b'\x41']:
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_value(data, 'NumberOfTransportBlocks')

    def test_native_cli_handles_paths_with_spaces_and_preserves_output_on_error(self):
        exe = native_executable('asn1_value')
        with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='text codec ') as directory:
            folder = Path(directory)
            source, output = folder / 'input message.asn1', folder / 'output bytes.uper'
            source.write_text('blocks NumberOfTransportBlocks ::= one : NULL')
            run = subprocess.run([str(exe), 'encode', str(source), '-o', str(output), '--engine', 'compare'],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue(json.loads(run.stdout)['match'])
            self.assertEqual(output.read_bytes(), b'\x40')
            source.write_text('blocks NumberOfTransportBlocks ::= small : 18')
            run = subprocess.run([str(exe), 'encode', str(source), '-o', str(output)],
                                 capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Error:', run.stderr)
            self.assertEqual(output.read_bytes(), b'\x40')


if __name__ == '__main__':
    unittest.main()
