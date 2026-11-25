"""Wrap every scheduled normal information block and publish BCCH buffer bundles."""
import json
from pathlib import Path

from asn1_value import ROOT, resolve_type
from generator_pkg.bcch import load_block, reassemble_manifest, wrap_block, write_packets
from generator_pkg.bridge import Bridge

PRODUCT = ROOT / 'generator'


def main():
    records = []
    c_decoder = Bridge()
    for duplex in ('fdd', 'tdd'):
        plan_path = PRODUCT / f'schedules/{duplex}/schedule.json'
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        for row in plan['rows']:
            name = row['type']
            source = PRODUCT / f'schedules/{duplex}/{name}.asn1'
            if not source.exists():
                source = PRODUCT / f'examples/{duplex}/normal/{name}.asn1'
            data, bits, typename, validation = load_block(source)
            packets, manifest = wrap_block(data, bits, typename, row['bch'], schedule=plan, duplex=duplex)
            manifest.update(source_validation=validation, input=source.relative_to(PRODUCT).as_posix(), duplex=duplex,
                            schedule=f'schedules/{duplex}/schedule.json')
            relative = Path('bcch-examples') / duplex / name
            folder = PRODUCT / relative
            write_packets(folder, packets, manifest)
            assert reassemble_manifest(folder / 'messages.json')[0] == data
            for packet in packets:
                der, consumed = c_decoder.decode(manifest['container_type'], packet['data'])
                obj = resolve_type(manifest['container_type'])[1]
                obj.from_ber(der)
                assert obj.to_uper() == packet['data'] and consumed == 246
            records.append({'type': name, 'duplex': duplex, 'bch': row['bch'], 'source_bits': bits,
                            'segments': len(packets), 'sfns': [p['result']['sfn'] for p in packets],
                            'manifest': (relative / 'messages.json').as_posix(),
                            'encoders_match': True, 'c_cross_decode': True, 'reassembly_matches': True})
    report = {'format': 'generator-bcch-examples-v1', 'block_bundles': len(records),
              'message_count': sum(r['segments'] for r in records), 'examples': records}
    (PRODUCT / 'bcch-examples/index.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    (PRODUCT / 'docs/BCCH-VALIDATION.json').write_text(json.dumps({
        'normal_scheduled_blocks': len(records), 'bcch_messages': report['message_count'],
        'all_encoders_match': True, 'all_c_cross_decodes_match': True, 'all_reassemblies_match': True,
        'meaningful_bits_per_message': 246, 'storage_bytes_per_message': 31,
        'boundary_tests': '1-bit payload, complete/fragment thresholds, exact 16-segment maxima, overflow rejection',
        'timing_tests': 'SFN-prime, MIB/SB3 rules, schedule segment counts, odd/out-of-range/duplicate SFNs',
        'source_input_tests': 'ASN.1, raw binary, sidecar metadata, bit-length inference',
        'integrity_tests': 'padding corruption, missing/reordered segments, byte-exact reconstruction'}, indent=2) + '\n')
    print(f'PASS: {len(records)} scheduled blocks -> {report["message_count"]} BCCH buffers; '
          'both encoders, C decoder and bit-exact reassembly agree', flush=True)


if __name__ == '__main__':
    main()
