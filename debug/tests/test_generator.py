"""Product-level validation: formats, schema catalog, scheduling and channel edits."""
import copy
import json
from pathlib import Path
import sys
import unittest

from asn1_value import ROOT, parse_value, resolve_type, encode_value
from generator_pkg.bridge import Bridge
from generator_pkg.channels import setup, add_srb, data_bearer
from generator_pkg.formats import render
from generator_pkg.profiles import sib_types


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads((ROOT / 'generator/catalog.json').read_text())

    def test_python_representations_preserve_all_256_byte_values(self):
        data = bytes(range(256))
        forms = render(data, 2048, 'payload')
        self.assertEqual(bytes.fromhex(forms['hex']), data)
        for kind in ('python-list', 'python-bytes'):
            namespace = {}
            exec(compile(forms[kind], '<generated ' + kind + '>', 'exec'), namespace)
            self.assertEqual(bytes(namespace['payload']), data)
            self.assertEqual(namespace['payload_bits'], 2048)

    def test_all_profiles_cover_every_sib_type(self):
        for duplex in ('fdd', 'tdd', 'mixed'):
            for profile in ('minimal', 'normal', 'extreme'):
                names = {r['type'] for r in self.catalog['examples']
                         if r['duplex'] == duplex and r['profile'] == profile}
                self.assertTrue(set(sib_types()) <= names, (duplex, profile))

    def test_reference_decode_and_corrected_der_export(self):
        baseline, corrected = Bridge(), Bridge(fixed=True)
        known_findings = []
        for row in self.catalog['examples']:
            with self.subTest(path=row['path']):
                data = bytes.fromhex(row['hex'])
                der, consumed = corrected.decode(row['type'], data)
                obj = resolve_type(row['type'], row['module'])[1]
                obj.from_ber(der)
                self.assertEqual((obj.to_uper(), consumed), (data, row['bits']))
                try:
                    der, consumed = baseline.decode(row['type'], data)
                    obj = resolve_type(row['type'], row['module'])[1]
                    obj.from_ber(der)
                    self.assertEqual((obj.to_uper(), consumed), (data, row['bits']))
                except Exception as error:
                    known_findings.append({'path': row['path'], 'type': row['type'], 'error': str(error)})
        self.assertTrue(all(r['type'] == 'SysInfoType15' for r in known_findings), known_findings)
        # The packaged report records Windows ABI results. Keep host-specific
        # findings from other test runs with their local build products.
        folder = ROOT / ('generator/docs' if sys.platform == 'win32' else 'build')
        folder.mkdir(exist_ok=True)
        (folder / 'ASN1C-DER-FINDINGS.json').write_text(json.dumps({
            'note': 'UPER encoder bytes agree. The unmodified Windows asn1c NativeInteger DER export '
                    'loses the positive leading zero for unsigned values above LONG_MAX. '
                    'The public generator decode command uses PyCrate. The separate local '
                    'corrected codec passes every catalog cross-decode.',
            'baseline_der_findings': known_findings, 'corrected_passes': len(self.catalog['examples'])}, indent=2))

    def test_extreme_sib_lists_respect_cap_or_schema_required_length(self):
        def check(obj, value):
            if obj.TYPE in ('SEQUENCE', 'SET'):
                for name, item in value.items():
                    check(obj._cont[name], item)
            elif obj.TYPE == 'CHOICE':
                check(obj._cont[value[0]], value[1])
            elif obj.TYPE in ('SEQUENCE OF', 'SET OF'):
                minimum = obj._const_sz.lb if obj._const_sz else 0
                self.assertLessEqual(len(value), max(8, minimum or 0))
                for item in value:
                    check(obj._cont, item)
        for row in self.catalog['examples']:
            if row['profile'] == 'extreme' and row['type'] in sib_types():
                with self.subTest(path=row['path']):
                    _, obj = parse_value((ROOT / 'generator' / row['path']).read_text())
                    check(obj, obj.get_val())

    def test_scheduling_has_no_collisions_and_covers_normal_payload_sizes(self):
        for duplex in ('fdd', 'tdd'):
            plan = json.loads((ROOT / f'generator/schedules/{duplex}/schedule.json').read_text())
            occupied = set()
            for row in plan['rows']:
                self.assertLessEqual(row['seg_count'], 16)
                self.assertEqual(row['first_start_ms'], 10 * row['first_sfn'])
                for start in range(0, plan['period_frames'], row['period_frames']):
                    for position in row['segment_sfn']:
                        self.assertLess(position, row['period_frames'])
                        key = row['bch'], start + position
                        self.assertNotIn(key, occupied, (duplex, row['type'], key))
                        occupied.add(key)
            if duplex == 'tdd':
                sb3 = next(r for r in plan['rows'] if r['type'] == 'SysInfoTypeSB3')
                for row in plan['rows']:
                    if row['bch'] == 2 and row['type'] != 'SysInfoTypeSB3':
                        self.assertGreaterEqual(row['first_start_ms'], sb3['complete_at_ms'])

    def test_three_to_four_srb_edit_preserves_transport_references(self):
        for duplex in ('fdd', 'tdd'):
            value = setup('normal', duplex)[2]
            changed = add_srb(value, 4, 1, 'am', duplex)
            body = changed[1]['rrcConnectionSetup-r3']
            self.assertEqual(len(body['srb-InformationSetupList']), 4)
            obj = resolve_type('RRCConnectionSetup')[1]
            obj.set_val(copy.deepcopy(changed))
            self.assertTrue(encode_value(obj.to_asn1(), 'RRCConnectionSetup', engine='compare')[1]['match'])
            with self.assertRaises(ValueError):
                add_srb(changed, 5, 1, 'am', duplex)
            with self.assertRaises(ValueError):
                add_srb(value, 4, 31, 'am', duplex)
            with self.assertRaises(ValueError):
                add_srb(value, 1, 1, 'am', duplex)

    def test_data_bearer_modes_and_separate_identity_namespaces(self):
        for duplex in ('fdd', 'tdd'):
            for mode in ('am', 'um', 'tm'):
                value = data_bearer(31, 7, 1, mode, duplex)
                rb = value[1]['radioBearerSetup-r3']['rab-InformationSetupList'][0]['rb-InformationSetupList'][0]
                self.assertEqual(rb['rb-Identity'], 31)
                self.assertEqual(rb['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['logicalChannelIdentity'], 7)
                obj = resolve_type('RadioBearerSetup')[1]
                obj.set_val(value)
                self.assertTrue(encode_value(obj.to_asn1(), 'RadioBearerSetup', engine='compare')[1]['match'])


if __name__ == '__main__':
    unittest.main()
