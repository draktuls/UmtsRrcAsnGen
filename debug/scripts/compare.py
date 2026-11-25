"""Run the C frontends and differential UPER tests; save all evidence in debug/results/."""
import copy
import ctypes as ct
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import random
import subprocess
import sys

from sib5_pycrate import ROOT, rrc, fixture, transport, tfcs
from pycrate_asn1dir import RRC3G

OUT = ROOT / 'debug/results'
NATIVE = ROOT / 'build/ninja'
LABELS = ['minimal-control', 'rach-fach-one-tb', 'zero-and-one-tb', 'all-tb-count-choices',
          'rlc-size-type2', 'rlc-size-type3', 'explicit-logical-channel', 'multiple-dynamic-tfs',
          'full-fdd-configuration']


def normalized(obj, value):
    if obj.TYPE == 'SEQUENCE':
        return {k: normalized(obj._cont[k], v) for k, v in value.items()
                if getattr(obj._cont[k], '_def', None) != v}
    if obj.TYPE in ('SEQUENCE OF', 'SET OF'):
        return [normalized(obj._cont, v) for v in value]
    if obj.TYPE == 'CHOICE':
        return (value[0], normalized(obj._cont[value[0]], value[1]))
    return value


def trace_rows(node, offset=0, path=''):
    path += '/' + node._name
    if hasattr(node, '_content'):
        for i, child in enumerate(node._content):
            yield from trace_rows(child, offset, path + f'[{i}]')
            offset += child.get_bl()
    else:
        length = node.get_bl()
        bits = ''.join(f'{b:08b}' for b in node.to_bytes())[:length]
        yield f'{offset}\t{length}\t{path}\t{bits}\t{node.get_val()}'


class Bridge:
    def __init__(self, fixed=False):
        stem = 'codec_bridge_fixed' if fixed else 'codec_bridge'
        libname = stem + '.dll' if os.name == 'nt' else 'lib' + stem + '.so'
        self.lib = ct.CDLL(str(NATIVE / libname))
        self.buf = ct.create_string_buffer(262144)
        self.bits = ct.c_size_t()
        self.length = ct.c_size_t()
        self.lib.ber_to_uper.argtypes = [ct.c_char_p, ct.c_char_p, ct.c_size_t, ct.c_void_p,
                                         ct.c_size_t, ct.POINTER(ct.c_size_t)]
        self.lib.uper_to_der.argtypes = [ct.c_char_p, ct.c_char_p, ct.c_size_t, ct.c_void_p,
                                        ct.c_size_t, ct.POINTER(ct.c_size_t), ct.POINTER(ct.c_size_t)]

    def encode(self, name, ber):
        status = self.lib.ber_to_uper(name.encode(), ber, len(ber), self.buf, len(self.buf), ct.byref(self.bits))
        if status:
            raise AssertionError(f'asn1c BER->UPER {name}: {status}')
        return self.buf.raw[:(self.bits.value + 7) // 8], self.bits.value

    def decode(self, name, uper):
        status = self.lib.uper_to_der(name.encode(), uper, len(uper), self.buf, len(self.buf),
                                     ct.byref(self.length), ct.byref(self.bits))
        if status:
            raise AssertionError(f'asn1c UPER->DER {name}: {status}')
        return self.buf.raw[:self.length.value], self.bits.value


def main():
    OUT.mkdir(exist_ok=True)
    exe = '.exe' if os.name == 'nt' else ''
    env = dict(os.environ, SIB5_PYTHON=sys.executable)
    rows, failures, checks, decoder_findings = [], [], [], []
    bridge = Bridge()
    fixed_bridge = Bridge(fixed=True)
    sib = rrc.InformationElements.SysInfoType5
    for case, label in enumerate(LABELS):
        results = {}
        for encoder in ('asn1c', 'pycrate'):
            target = OUT / f'{case:02d}-{label}.{encoder}.uper'
            run = subprocess.run([str(NATIVE / ('sib5_' + encoder + exe)), str(case), str(target)],
                                 check=True, capture_output=True, text=True, env=env)
            results[encoder] = json.loads(run.stdout)
        same = results['asn1c'] == results['pycrate']
        if not same:
            failures.append({'case': case, 'results': results})
        sib.set_val(fixture(case))
        expected = normalized(sib, fixture(case))
        (OUT / f'{case:02d}-{label}.asn1.txt').write_text(sib.to_asn1() + '\n')
        tree = sib._to_per_ws()
        (OUT / f'{case:02d}-{label}.bits.tsv').write_text(
            'bit_offset\tbit_length\tfield_path\tbits\tvalue\n' + '\n'.join(trace_rows(tree)) + '\n')
        data = bytes.fromhex(results['asn1c']['hex'])
        sib.from_uper(data)
        assert normalized(sib, sib.get_val()) == expected
        decoded = subprocess.run([str(NATIVE / ('sib5_asn1c' + exe)), '--decode',
                                  str(OUT / f'{case:02d}-{label}.pycrate.uper')],
                                 capture_output=True, text=True, check=True)
        (OUT / f'{case:02d}-{label}.asn1c-decoded.xer').write_text(decoded.stdout)
        assert f'consumed_bits={results["asn1c"]["bits"]}' in decoded.stderr
        der, consumed = bridge.decode('SysInfoType5', data)
        sib.from_ber(der)
        assert normalized(sib, sib.get_val()) == expected
        # Also check the precompiled module shipped by PyCrate, separately from R19.
        shipped = RRC3G.InformationElements.SysInfoType5
        shipped.set_val(fixture(case))
        assert shipped.to_uper() == data
        rows.append({'case': case, 'name': label, 'match': same, **results['asn1c'],
                     'sha256': hashlib.sha256(data).hexdigest(), 'cross_decode': True,
                     'shipped_module_matches': True})
        print(f'{case}: {label}: {results["asn1c"]["bits"]} bits {"MATCH" if same else "DIFF"}')

    # An independent X.691 bit calculation for case 1's RACH TFS. This is not
    # constructed from either codec's output or generated ASN.1 definitions.
    oracle_fields = [
        ('TransportFormatSet.commonTransChTFS', '1'),
        ('CommonTransChTFS.tti.tti10', '000'),
        ('CommonDynamicTF-InfoList count=1 (1..32)', '00000'),
        ('rlc-Size.fdd', '0'),
        ('OctetModeRLC-SizeInfoType2.sizeType1', '00'),
        ('sizeType1=18 (0..31)', '10010'),
        ('numberOfTbSizeList count=1 (1..32)', '00000'),
        ('NumberOfTransportBlocks.one', '01'),
        ('LogicalChannelList.allSizes', '00'),
        ('ChannelCodingType.convolutional', '01'),
        ('CodingRate.half', '0'),
        ('RateMatchingAttribute=256 (1..256)', '11111111'),
        ('CRC-Size.crc16', '011')]
    oracle = ''.join(bits for _, bits in oracle_fields)
    case1_bits = ''.join(f'{b:08b}' for b in bytes.fromhex(rows[1]['hex']))
    assert len(oracle) == 40 and case1_bits[67:107] == oracle
    oracle_report = {'sib5_bit_offset': 67, 'length': 40,
                     'hex': int(oracle, 2).to_bytes(5, 'big').hex(),
                     'bits': oracle, 'fields': oracle_fields}
    (OUT / 'manual-transport-oracle.json').write_text(json.dumps(oracle_report, indent=2) + '\n')
    boundary_rows = []
    for n in [0, 1, 2, 17, 18, 512]:
        v = ('zero', 0) if n == 0 else ('one', 0) if n == 1 else ('small', n) if n < 18 else ('large', n)
        bits = '00' if n == 0 else '01' if n == 1 else '10' + f'{n-2:04b}' if n < 18 else '11' + f'{n-18:09b}'
        obj = rrc.InformationElements.NumberOfTransportBlocks
        obj.set_val(v)
        data = obj.to_uper()
        reference, refbits = bridge.encode('NumberOfTransportBlocks', obj.to_cer())
        assert data == reference and refbits == len(bits)
        assert ''.join(f'{b:08b}' for b in data) == bits + '0' * (-len(bits) % 8)
        boundary_rows.append({'count': n, 'branch': v[0], 'bits': bits, 'bit_length': len(bits),
                              'hex': data.hex(), 'padding_bits': -len(bits) % 8})
    (OUT / 'number-of-transport-blocks.json').write_text(json.dumps(boundary_rows, indent=2) + '\n')

    def test(name, value, label):
        obj = getattr(rrc.InformationElements, name.replace('-', '_'))
        obj.set_val(copy.deepcopy(value))
        expected = normalized(obj, value)
        py = obj.to_uper()
        trace = obj._to_per_ws()
        pybits = trace.get_bl()
        assert trace.to_bytes() == py
        # CER is BER with indefinite constructed lengths. The supplied Windows
        # asn1c runtime rejects long-form definite BER lengths (RSSIZE_MAX).
        # This value-transfer detail does not alter either UPER encoder.
        ber = obj.to_cer()
        reference, refbits = bridge.encode(name, ber)
        try:
            der, consumed = bridge.decode(name, py)
        except AssertionError as error:
            # A supplied asn1c runtime guard rejects lists >200 when the member
            # decoder returns consumed=0, even when it actually consumed bits.
            fixed_der, fixed_consumed = fixed_bridge.decode(name, py)
            obj.from_ber(fixed_der)
            assert normalized(obj, obj.get_val()) == expected and fixed_consumed == refbits
            decoder_findings.append({'type': name, 'label': label, 'error': str(error),
                                     'identical_encoding': py == reference, 'fixed_decoder_passes': True})
            der, consumed = None, None
        equivalent = True
        if der is not None:
            obj.from_ber(der)
            equivalent = normalized(obj, obj.get_val()) == expected
        obj.from_uper(reference)
        equivalent &= normalized(obj, obj.get_val()) == expected
        passed = py == reference and pybits == refbits and consumed in (None, refbits) and equivalent
        entry = {'type': name, 'label': label, 'bits': pybits, 'match': passed,
                 'asn1c_cross_decode': der is not None}
        if not passed:
            entry.update({'value': value, 'pycrate': py.hex(), 'asn1c': reference.hex(),
                          'asn1c_bits': refbits, 'consumed_bits': consumed})
            failures.append(entry)
        checks.append(entry)

    # Exhaust every permitted NumberOfTransportBlocks value, including 17/18 and 511/512.
    for n in range(513):
        value = ('zero', 0) if n == 0 else ('one', 0) if n == 1 else ('small', n) if n < 18 else ('large', n)
        test('NumberOfTransportBlocks', value, f'count-{n}')
    # Exhaust all FDD RLC size encodings and TDD size alternatives.
    for kind, maximum in [('sizeType1', 31), ('sizeType2', 63), ('sizeType3', 56)]:
        for n in range(maximum + 1):
            test('OctetModeRLC-SizeInfoType2', (kind, n), f'{kind}-{n}')
    for kind, maximum in [('sizeType1', 127), ('sizeType2', 15), ('sizeType3', 47), ('sizeType4', 62)]:
        for n in sorted({0, 1, maximum}):
            if kind == 'sizeType1':
                test('BitModeRLC-SizeInfo', (kind, n), f'{kind}-{n}')
            else:
                for part2 in [None, 1, {'sizeType2': 7, 'sizeType3': 15, 'sizeType4': 63}[kind]]:
                    payload = {'part1': n}
                    if part2 is not None:
                        payload['part2'] = part2
                    test('BitModeRLC-SizeInfo', (kind, payload), f'{kind}-{n}-{part2}')
    test('OctetModeRLC-SizeInfoType1', ('sizeType1', 31), 'type1-upper')
    for kind, maximum, pmax in [('sizeType2', 23, 3), ('sizeType3', 61, 7)]:
        for part1 in [0, maximum]:
            for part2 in [None, 1, pmax]:
                v = {'part1': part1}
                if part2 is not None:
                    v['part2'] = part2
                test('OctetModeRLC-SizeInfoType1', (kind, v), f'{kind}-{part1}-{part2}')
    # Exercise every TFCS width and size boundaries, avoiding invalid combination indices.
    for width in [2, 4, 6, 8, 12, 16, 24]:
        for count in [1, 2, 31, 32, 33, 200, 201, 255, 256, 511, 512, 1023, 1024]:
            value = ('normalTFCI-Signalling', ('complete', {'ctfcSize': (
                f'ctfc{width}Bit', [{f'ctfc{width}': i % (1 << width)} for i in range(count)])}))
            test('TFCS', value, f'ctfc{width}-{count}')
            if width == 4 and count in (200, 201):
                obj = rrc.InformationElements.TFCS
                obj.set_val(value)
                (OUT / f'asn1c-decoder-tfcs-{count}.uper').write_bytes(obj.to_uper())
                (OUT / f'asn1c-decoder-tfcs-{count}.asn1.txt').write_text(obj.to_asn1() + '\n')
    for tti in ['tti10', 'tti20', 'tti40', 'tti80']:
        for count in [1, 2, 15, 16, 31, 32]:
            value = copy.deepcopy(transport(2))
            payload = value[1]
            dyn = payload['tti'][1][0]
            payload['tti'] = (tti, [copy.deepcopy(dyn) for _ in range(count)])
            test('TransportFormatSet', value, f'{tti}-dynamic-count-{count}')
            # Same transport fields embedded in a real SIB5, away from bit offset 0.
            sibval = fixture(8)
            sibval['prach-SystemInformationList'][0]['rach-TransportFormatSet'] = value
            test('SysInfoType5', sibval, f'embedded-{tti}-{count}')
    # Reproducible combinations catch nesting/alignment/state effects.
    rng = random.Random(25331)
    for i in range(500):
        value = copy.deepcopy(transport(1))
        payload = value[1]
        dynamic = []
        for _ in range(rng.randint(1, 8)):
            d = copy.deepcopy(payload['tti'][1][0])
            kind, maximum = rng.choice([('sizeType1', 31), ('sizeType2', 63), ('sizeType3', 56)])
            d['rlc-Size'] = ('fdd', {'octetModeRLC-SizeInfoType2': (kind, rng.randint(0, maximum))})
            d['numberOfTbSizeList'] = [rng.choice([('zero', 0), ('one', 0), ('small', rng.randint(2, 17)),
                                                 ('large', rng.randint(18, 512))]) for _ in range(rng.randint(1, 32))]
            d['logicalChannelList'] = rng.choice([('allSizes', 0), ('configured', 0),
                ('explicitList', [{'rb-Identity': rng.randint(1, 32), 'logChOfRb': rng.randint(0, 1)}])])
            dynamic.append(d)
        payload['tti'] = (rng.choice(['tti10', 'tti20', 'tti40', 'tti80']), dynamic)
        semi = payload['semistaticTF-Information']
        semi['channelCodingType'] = rng.choice([('convolutional', 'half'), ('convolutional', 'third'), ('turbo', 0)])
        semi['rateMatchingAttribute'] = rng.randint(1, 256)
        semi['crc-Size'] = rng.choice(['crc0', 'crc8', 'crc12', 'crc16', 'crc24'])
        sibval = fixture(8)
        sibval['prach-SystemInformationList'][0]['rach-TransportFormatSet'] = copy.deepcopy(value)
        sibval['sCCPCH-SystemInformationList'][0]['fach-PCH-InformationList'][0]['transportFormatSet'] = value
        test('SysInfoType5', sibval, f'seed25331-{i}')

    # Isolate the separate definite-BER failure of the supplied Windows runtime.
    ber_finding = None
    if os.name == 'nt':
        obj = rrc.InformationElements.TFCS
        obj.set_val(('normalTFCI-Signalling', ('complete', {
            'ctfcSize': ('ctfc4Bit', [{'ctfc4': i % 16} for i in range(31)])})))
        definite = obj.to_ber()
        indefinite = obj.to_cer()
        bridge.lib.asn1c_rssize_max.restype = ct.c_longlong
        limit = bridge.lib.asn1c_rssize_max()
        try:
            bridge.encode('TFCS', definite)
            rejected = False
        except AssertionError:
            rejected = True
        bridge.encode('TFCS', indefinite)
        ber_finding = {'RSSIZE_MAX': limit, 'definite_ber_rejected': rejected,
                       'indefinite_ber_accepted': True, 'definite_ber_hex': definite.hex()}
    report = {'pycrate_version': importlib.metadata.version('pycrate'),
              'provenance': json.loads((ROOT / 'build/provenance.json').read_text()),
              'fixtures': rows, 'differential_count': len(checks), 'differential': checks,
              'failures': failures, 'asn1c_decoder_findings': decoder_findings,
              'windows_ber_finding': ber_finding}
    (OUT / 'comparison.json').write_text(json.dumps(report, indent=2) + '\n')
    from report import write_report
    write_report(report, oracle_report, boundary_rows)
    print(f'{len(rows)} independent C fixtures; {len(checks)} differential vectors; {len(failures)} mismatches')
    print(f'{len(decoder_findings)} separate asn1c decoder failures (identical encoder output)')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
