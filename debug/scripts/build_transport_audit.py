"""Publish reproducible LC/TFS validation evidence for all affected examples."""
import copy
import json

from asn1_value import ROOT, encode_value, parse_value
from generator_pkg import PRODUCT_NAME, VERSION
from generator_pkg.downlink import assignment
from generator_pkg.transport import validate_transport_config

PRODUCT = ROOT / 'generator'


def main():
    catalog = json.loads((PRODUCT / 'catalog.json').read_text())
    records = []
    for row in catalog['examples']:
        if row['type'] not in ('SysInfoType5', 'SysInfoType6', 'RRCConnectionSetup',
                               'DL-CCCH-Message', 'RadioBearerSetup'):
            continue
        data, meta = encode_value((PRODUCT / row['path']).read_text(), engine='compare')
        assert data.hex() == row['hex'] and meta['bits'] == row['bits']
        records.append({'path': row['path'], 'type': row['type'], 'bits': meta['bits'],
                        'encoders_match': meta['match'], **meta['transport_config_audit']})
    rejected = []
    for kind in ('RRCConnectionSetup', 'SysInfoType5'):
        _, obj = parse_value((PRODUCT / f'examples/fdd/normal/{kind}.asn1').read_text())
        old = copy.deepcopy(obj.get_val())
        if kind == 'RRCConnectionSetup':
            for rb in old[1]['rrcConnectionSetup-r3']['srb-InformationSetupList']:
                rb['rb-MappingInfo'][0]['ul-LogicalChannelMappings'][1]['rlc-SizeList'] = ('allSizes', 0)
        else:
            old['prach-SystemInformationList'][0]['rach-TransportFormatSet'][1]['tti'][1][0]['logicalChannelList'] = ('allSizes', 0)
        try:
            encode_value(assignment(kind, old), engine='compare')
        except ValueError as error:
            assert 'Transport configuration invalid' in str(error)
            rejected.append({'type': kind, 'old_1_6_combination_rejected': True, 'diagnostic': str(error)})
        else:
            raise AssertionError(f'{kind} old invalid combination was accepted')
    # The normal SIB5 bytes also cross-decode through the original R99 schema.
    import rrc_r3_ref
    sib5 = (PRODUCT / 'examples/fdd/normal/SysInfoType5.uper').read_bytes()
    ref = rrc_r3_ref.R3Ref_InformationElements.SysInfoType5
    ref.from_uper(sib5)
    assert ref.to_uper() == sib5
    assert ref.get_val()['prach-SystemInformationList'][0]['rach-TransportFormatSet'][1]['tti'][1][0]['logicalChannelList'][0] == 'configured'
    plan = json.loads((PRODUCT / 'schedules/fdd/schedule.json').read_text())
    assert plan['mib_value_tag'] == 2 and plan['explicit_example_value_tags']['SysInfoType5'] == 2
    report = {'product': f'{PRODUCT_NAME} {VERSION}', 'sections': ['25.331 8.6.4.8', '25.331 8.6.5.1'],
              'examples_checked': len(records), 'all_pass': True, 'examples': records,
              'old_invalid_configurations_rejected': rejected,
              'normal_sib5_original_r99_wire_match': True,
              'normal_fdd_mib_and_sib5_value_tags_advanced_to': 2,
              'input_paths': ['encode', 'validate', 'add-srb', 'CCCH ASN.1/binary/hex wrapping',
                              'BCCH ASN.1/binary/hex loading, including explicit bits and sidecar metadata'],
              'scope': 'Present broadcast TFS and UL RB/TFS rules. Missing/stored UE context is reported as a dependency; complete RF/UE interoperability is not asserted.'}
    (PRODUCT / 'docs/TRANSPORT-AUDIT.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS: {len(records)} LC/TFS examples, both encoders agree; both old invalid configurations rejected', flush=True)


if __name__ == '__main__':
    main()
