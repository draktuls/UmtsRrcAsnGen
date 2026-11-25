"""Procedure-level LC/TFS validation, including wire inputs and no-output failures."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from asn1_value import ROOT, decode_value, encode_value, parse_value
from build_generator_examples import source_value
from generator import main
from generator_pkg.bcch import load_block
from generator_pkg.channels import setup, data_bearer, configure_transport
from generator_pkg.downlink import assignment, unwrap_payload, wrap_payload
from generator_pkg.transport import (broadcast_tfs, configure_broadcast_lists, logical_lists,
                                     validate_transport_config)


def setup_value(rb_mode='configured', tfs_mode='allSizes'):
    value = setup('normal', 'fdd')[2]
    body = value[1]['rrcConnectionSetup-r3']
    for rb in body['srb-InformationSetupList']:
        mode = (rb_mode, [{'rlc-SizeIndex': 1}]) if rb_mode == 'explicitList' else (rb_mode, 0)
        rb['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['rlc-SizeList'] = mode
    tf = body['ul-AddReconfTransChInfoList'][0]['transportFormatSet'][1]['tti'][1][0]
    entries = [{'rb-Identity': i} for i in (1, 2, 3)] if tfs_mode == 'explicitList' else 0
    tf['logicalChannelList'] = (tfs_mode, entries)
    return value


def sib_value(kind='SysInfoType5'):
    value = source_value('SysInfoType5', 'normal', 'fdd')[2]
    if kind == 'SysInfoType6':
        return {'pich-PowerOffset': 0, 'modeSpecificInfo': ('fdd', {'aich-PowerOffset': 0}),
                'prach-SystemInformationList': copy.deepcopy(value['prach-SystemInformationList']),
                'sCCPCH-SystemInformationList': copy.deepcopy(value['sCCPCH-SystemInformationList'])}
    return value


class TransportTests(unittest.TestCase):
    def test_original_all_all_failure_and_valid_pairings_in_each_engine(self):
        for rb, tf, valid in (('allSizes', 'allSizes', False),
                              ('allSizes', 'configured', True),
                              ('configured', 'allSizes', True),
                              ('configured', 'configured', False),
                              ('explicitList', 'configured', True),
                              ('explicitList', 'allSizes', False),
                              ('configured', 'explicitList', True),
                              ('allSizes', 'explicitList', False)):
            text = assignment('RRCConnectionSetup', setup_value(rb, tf))
            for engine in ('pycrate', 'asn1c', 'compare'):
                with self.subTest(rb=rb, tf=tf, engine=engine):
                    if valid:
                        _, meta = encode_value(text, engine=engine)
                        self.assertEqual(meta['transport_config_audit']['uplink_rb_tfs_pairs_checked'], 3)
                    else:
                        with self.assertRaisesRegex(ValueError, 'Transport configuration invalid'):
                            encode_value(text, engine=engine)

    def test_explicit_rb_lists_and_rlc_indices_are_resolved(self):
        value = setup_value('configured', 'explicitList')
        tf = value[1]['rrcConnectionSetup-r3']['ul-AddReconfTransChInfoList'][0]['transportFormatSet'][1]['tti'][1][0]
        tf['logicalChannelList'][1][0]['rb-Identity'] = 4
        with self.assertRaisesRegex(ValueError, 'containing this RB'):
            encode_value(assignment('RRCConnectionSetup', value))
        value = setup_value('explicitList', 'configured')
        value[1]['rrcConnectionSetup-r3']['srb-InformationSetupList'][0]['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['rlc-SizeList'][1][0]['rlc-SizeIndex'] = 2
        with self.assertRaisesRegex(ValueError, 'index does not exist'):
            encode_value(assignment('RRCConnectionSetup', value))
        value = setup_value()
        body = value[1]['rrcConnectionSetup-r3']
        body['srb-InformationSetupList'][0]['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['ul-TransportChannelType'] = ('dch', 2)
        with self.assertRaisesRegex(ValueError, 'not established'):
            encode_value(assignment('RRCConnectionSetup', value))

    def test_two_ul_logical_channels_are_checked_separately(self):
        value = setup_value('configured', 'explicitList')
        body = value[1]['rrcConnectionSetup-r3']
        option = body['srb-InformationSetupList'][1]['rb-MappingInfo'][0]
        first = option['ul-LogicalChannelMappings'][1]
        second = copy.deepcopy(first); second['logicalChannelIdentity'] = 4
        option['ul-LogicalChannelMappings'] = ('twoLogicalChannels', {
            'rlc-LogicalChannelMappingIndicator': True, 'ul-LogicalChannelMapping': [first, second]})
        tf = body['ul-AddReconfTransChInfoList'][0]['transportFormatSet'][1]['tti'][1][0]
        with self.assertRaisesRegex(ValueError, 'containing this RB'):
            validate_transport_config('RRCConnectionSetup', value)
        tf['logicalChannelList'][1].append({'rb-Identity': 2, 'logChOfRb': 1})
        self.assertEqual(validate_transport_config('RRCConnectionSetup', value)['uplink_rb_tfs_pairs_checked'], 4)
        tf['logicalChannelList'][1].append({'rb-Identity': 9})
        with self.assertRaisesRegex(ValueError, 'unmapped RB'):
            validate_transport_config('RRCConnectionSetup', value)

    def test_mixed_tfs_lists_are_invalid(self):
        value = setup_value()
        entries = value[1]['rrcConnectionSetup-r3']['ul-AddReconfTransChInfoList'][0]['transportFormatSet'][1]['tti'][1]
        entries.append(copy.deepcopy(entries[0]))
        entries[1]['logicalChannelList'] = ('configured', 0)
        with self.assertRaisesRegex(ValueError, 'cannot mix'):
            encode_value(assignment('RRCConnectionSetup', value))

    def test_broadcast_rach_and_downlink_have_distinct_rules(self):
        for kind in ('SysInfoType5', 'SysInfoType6'):
            value = sib_value(kind)
            _, meta = encode_value(assignment(kind, value), engine='compare')
            self.assertGreater(meta['transport_config_audit']['broadcast_tfs_logical_lists_checked'], 0)
            for role, path, tfs in broadcast_tfs(value):
                bad = copy.deepcopy(value)
                # Locate the corresponding TFS in this copied value by path.
                target = next(v for r, p, v in broadcast_tfs(bad) if p == path)
                tf = target[1]['tti'][1][0]
                tf['logicalChannelList'] = ('allSizes' if role == 'rach' else 'configured', 0)
                with self.subTest(kind=kind, role=role), self.assertRaisesRegex(ValueError, 'broadcast TFS'):
                    encode_value(assignment(kind, bad), engine='compare')

    def test_nested_broadcast_extension_and_authored_profiles(self):
        # The diagnostic traverses extension groups, rather than just the base list.
        nested = {'extension': sib_value()}
        nested['extension']['prach-SystemInformationList'][0]['rach-TransportFormatSet'][1]['tti'][1][0]['logicalChannelList'] = ('allSizes', 0)
        with self.assertRaisesRegex(ValueError, 'extension'):
            validate_transport_config('SysInfoType5', nested)
        self.assertEqual(len(configure_broadcast_lists(nested)), 1)
        validate_transport_config('SysInfoType5', nested)
        for duplex in ('fdd', 'tdd'):
            for profile in ('minimal', 'normal', 'extreme'):
                for kind in ('SysInfoType5', 'SysInfoType6', 'RRCConnectionSetup'):
                    value = source_value(kind, profile, duplex)[2]
                    self.assertEqual(validate_transport_config(kind, value)['status'], 'pass')

    def test_raw_hex_and_metadata_cannot_bypass_broadcast_rules(self):
        value = sib_value()
        value['prach-SystemInformationList'][0]['rach-TransportFormatSet'][1]['tti'][1][0]['logicalChannelList'] = ('allSizes', 0)
        text = assignment('SysInfoType5', value)
        raw, meta = encode_value(text, engine='compare', _transport_validation=False)
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as temp:
            folder = Path(temp)
            for suffix, content in (('.asn1', text.encode()), ('.uper', raw), ('.hex', raw.hex().encode())):
                path = folder / ('invalid' + suffix); path.write_bytes(content)
                for bits in (None, meta['bits']):
                    with self.subTest(suffix=suffix, bits=bits), self.assertRaisesRegex(ValueError, 'rach broadcast TFS'):
                        load_block(path, 'SysInfoType5', bits=bits)
                path.with_suffix('.json').write_text(json.dumps(meta))
                with self.assertRaisesRegex(ValueError, 'rach broadcast TFS'):
                    load_block(path)

    def test_decode_and_capture_extraction_remain_available(self):
        value = setup_value('allSizes', 'allSizes')
        text = assignment('RRCConnectionSetup', value)
        raw, meta = encode_value(text, engine='compare', _transport_validation=False)
        self.assertIn('rlc-SizeList allSizes', decode_value(raw, 'RRCConnectionSetup'))
        with self.assertRaisesRegex(ValueError, 'Transport configuration invalid'):
            wrap_payload(raw, 'RRCConnectionSetup', 'ccch')
        outer = assignment('DL-CCCH-Message', {'message': ('rrcConnectionSetup', value)})
        wrapped, _ = encode_value(outer, engine='compare', _transport_validation=False)
        self.assertEqual(unwrap_payload(wrapped, 'ccch')[0], raw)

    def test_cli_rejects_bad_inputs_before_output_and_preserves_existing_files(self):
        bad_setup = assignment('RRCConnectionSetup', setup_value('allSizes', 'allSizes'))
        bad_sib = sib_value()
        bad_sib['prach-SystemInformationList'][0]['rach-TransportFormatSet'][1]['tti'][1][0]['logicalChannelList'] = ('allSizes', 0)
        with tempfile.TemporaryDirectory(dir=ROOT / 'debug') as temp:
            folder = Path(temp)
            setup_path = folder / 'setup.asn1'; setup_path.write_text(bad_setup)
            sib_path = folder / 'sib5.asn1'; sib_path.write_text(assignment('SysInfoType5', bad_sib))
            for command, path in (('encode', setup_path), ('validate', setup_path), ('ccch', setup_path),
                                  ('encode', sib_path), ('validate', sib_path), ('bcch', sib_path)):
                args = [command, str(path)]
                if command != 'validate':
                    args += ['--out-dir', str(folder / 'must-not-exist')]
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    main(args)
                self.assertFalse((folder / 'must-not-exist').exists())
            output = folder / 'keep.asn1'; output.write_text('keep original output')
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(['add-srb', str(setup_path), '--id', '4', '-o', str(output)])
            self.assertEqual(output.read_text(), 'keep original output')

    def test_changed_fdd_broadcast_payload_has_new_value_tags(self):
        _, obj = parse_value((ROOT / 'generator/schedules/fdd/MasterInformationBlock.asn1').read_text())
        mib = obj.get_val()
        self.assertEqual(mib['mib-ValueTag'], 2)
        reference = next(r for r in mib['sibSb-ReferenceList'] if r['sibSb-Type'][0] == 'sysInfoType5')
        self.assertEqual(reference['sibSb-Type'][1], 2)

    def test_existing_bearer_context_is_deferred_for_radio_bearer_setup(self):
        value = data_bearer()
        body = value[1]['radioBearerSetup-r3']
        configure_transport(body, 1)
        tf = body['ul-AddReconfTransChInfoList'][0]['transportFormatSet'][1]['tti'][1][0]
        tf['logicalChannelList'] = ('explicitList', [{'rb-Identity': 5}, {'rb-Identity': 6}])
        _, meta = encode_value(assignment('RadioBearerSetup', value), engine='compare')
        self.assertEqual(meta['transport_config_audit']['stored_or_broadcast_tfs_dependencies'], 1)
        body['rab-InformationSetupList'][0]['rb-InformationSetupList'][0]['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['rlc-SizeList'] = ('allSizes', 0)
        with self.assertRaisesRegex(ValueError, 'requires every TFS'):
            encode_value(assignment('RadioBearerSetup', value), engine='compare')


if __name__ == '__main__':
    unittest.main()
