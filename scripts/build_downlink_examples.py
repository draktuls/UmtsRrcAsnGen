"""Generate ready-made DL-CCCH/DCCH bundles, verified against both codecs."""
import json

from asn1_value import ROOT, encode_value, resolve_type
from generator_pkg.bridge import Bridge
from generator_pkg.channels import data_bearer
from generator_pkg.downlink import (assignment, message_types, unwrap_payload, wrap_payload,
                                     write_downlink)
from generator_pkg.profiles import Builder
from generator_pkg.channels import setup

PRODUCT = ROOT / 'generator'


def main():
    catalog = json.loads((PRODUCT / 'catalog.json').read_text())
    entries = []
    reference = Bridge(fixed=True)

    def cross_decode(data, result):
        der, bits = reference.decode(result['type'], data)
        _, obj = resolve_type(result['type'])
        obj.from_ber(der)
        if bits != result['bits'] or obj.to_uper() != data:
            raise ValueError('Independent downlink decode failed: ' + result['type'])

    def save(channel, relative, source_text, source=None, **kwargs):
        payload, meta = encode_value(source_text, engine='compare')
        data, result, text = wrap_payload(payload, meta['type'], channel, meta['bits'], **kwargs)
        cross_decode(data, result)
        recovered, recovered_meta, recovered_text = unwrap_payload(data, channel)
        if recovered != payload or recovered_meta['bits'] != meta['bits']:
            raise ValueError('Downlink round trip failed')
        folder = PRODUCT / 'downlink-examples' / relative
        write_downlink(folder, data, result, text)
        (folder / (meta['type'] + '.asn1')).write_text(recovered_text, encoding='utf-8')
        (folder / (meta['type'] + '.uper')).write_bytes(payload)
        entries.append({'path': folder.relative_to(PRODUCT).as_posix(),
                        'source': source, **result, 'independent_c_decode': True})

    for row in catalog['examples']:
        if row['type'] != 'RRCConnectionSetup':
            continue
        source = PRODUCT / row['path']
        relative = f'ccch/{row["duplex"]}/{row["profile"]}/{source.stem}'
        save('ccch', relative, source.read_text(encoding='utf-8'), source=row['path'])
        if row['profile'] in ('minimal', 'normal', 'extreme'):
            expected = source.with_name(source.name.replace('RRCConnectionSetup', 'DL-CCCH-Message')).with_suffix('.uper')
            if entries[-1]['hex'] != expected.read_bytes().hex():
                raise ValueError('CCCH differs from the independently authored catalog wrapper')
    for duplex in ('fdd', 'tdd'):
        for mode in ('am', 'um', 'tm'):
            save('dcch', f'dcch/{duplex}/RadioBearerSetup-{mode}',
                 assignment('RadioBearerSetup', data_bearer(mode=mode, duplex=duplex)))
    for domain in ('cs-domain', 'ps-domain'):
        text = ("message DownlinkDirectTransfer ::= r3 : { downlinkDirectTransfer-r3 { "
                f"rrc-TransactionIdentifier 2, cn-DomainIdentity {domain}, nas-Message '0080FF'H "
                "} }\n")
        save('dcch', 'dcch/shared/DownlinkDirectTransfer-' + domain, text)
        if domain == 'ps-domain':
            save('dcch', 'dcch/shared/DownlinkDirectTransfer-integrity-fields', text,
                 integrity_mac=bytes.fromhex('89abcdef'), integrity_sequence=15)
    # Exercise the complete active message catalog, independently of the more
    # practical channel recipes shipped above. These are ASN.1 codec skeletons.
    branches = []
    for channel in ('ccch', 'dcch'):
        for name, branch in message_types(channel).items():
            value = setup('minimal', 'fdd')[2] if name == 'RRCConnectionSetup' else Builder('minimal').build(name)[2]
            payload, source_meta = encode_value(assignment(name, value), engine='compare')
            data, result, _ = wrap_payload(payload, name, channel)
            cross_decode(data, result)
            if unwrap_payload(data, channel)[0] != payload:
                raise ValueError('Choice round trip failed')
            branches.append({'channel': channel, 'payload_type': name, 'choice': branch,
                             'payload_bits': source_meta['bits'], 'pdu_bits': result['bits'],
                             'encoders_match': result['match'], 'independent_c_decode': True})
    index = {'specification': '3GPP TS 25.331 V19.0.1', 'examples': entries}
    old_index = PRODUCT / 'downlink-examples/index.json'
    if old_index.exists():
        old = json.loads(old_index.read_text())
        expected = {r['path'] for r in entries}
        base = (PRODUCT / 'downlink-examples').resolve()
        for row in old['examples']:
            if row['path'] in expected:
                continue
            folder = (PRODUCT / row['path']).resolve()
            assert folder.is_relative_to(base)
            names = {'DL-CCCH-Message' + suffix for suffix in
                     ('.asn1', '.bin', '.hex', '.uint8.h', '.uchar.h', '.list.py', '.bytes.py', '.json')}
            names |= {'RRCConnectionSetup.asn1', 'RRCConnectionSetup.uper'}
            if folder.is_dir():
                for file in folder.iterdir():
                    assert file.resolve().is_relative_to(base)
                    if file.is_file() and file.name in names:
                        file.unlink()
                if not any(folder.iterdir()):
                    folder.rmdir()
    (PRODUCT / 'downlink-examples/index.json').write_text(json.dumps(index, indent=2) + '\n')
    report = {'ccch_example_count': sum(r['channel'] == 'DL-CCCH' for r in entries),
              'dcch_example_count': sum(r['channel'] == 'DL-DCCH' for r in entries),
              'all_examples_match_both_encoders': all(r['match'] for r in entries),
              'all_payloads_recovered_exactly': all(r['payload_round_trip'] for r in entries),
              'active_ccch_choices': len(message_types('ccch')), 'active_dcch_choices': len(message_types('dcch')),
              'every_active_choice_cross_encoded_and_c_decoded': True, 'choice_tests': branches,
              'integrity_example': 'Field serialization only; MAC 89abcdef is a test value, not an authenticated MAC.'}
    (PRODUCT / 'docs/DOWNLINK-VALIDATION.json').write_text(json.dumps(report, indent=2) + '\n')
    catalog['provenance'] = json.loads((ROOT / 'build/provenance.json').read_text())
    (PRODUCT / 'catalog.json').write_text(json.dumps(catalog, indent=2) + '\n')
    print(f'PASS: {len(entries)} downlink bundles, {len(branches)} active choices, both encoders + independent C decode + exact extraction')


if __name__ == '__main__':
    main()
