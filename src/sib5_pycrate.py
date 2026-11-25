"""Actual PyCrate encoder; called by the C frontend or imported by compare.py."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / '.deps'), str(ROOT / 'build')]
import rrc_r19 as rrc


def transport(variant):
    blocks = [('zero', 0), ('one', 0), ('small', 2), ('small', 17), ('large', 18), ('large', 512)]
    dynamic = []
    for i in range(2 if variant == 7 else 1):
        size = ('sizeType2', 63) if variant == 4 else ('sizeType3', 56) if variant == 5 else ('sizeType1', 31 if i else 18)
        dynamic.append({
            'rlc-Size': ('fdd', {'octetModeRLC-SizeInfoType2': size}),
            'numberOfTbSizeList': blocks if variant == 3 else blocks[:2] if variant == 2 else [('one', 0)],
            'logicalChannelList': ('explicitList', [{'rb-Identity': 1, 'logChOfRb': 1}]) if variant == 6 else ('allSizes', 0)})
    return ('commonTransChTFS', {
        'tti': ('tti10', dynamic),
        'semistaticTF-Information': {'channelCodingType': ('convolutional', 'half'),
                                    'rateMatchingAttribute': 256, 'crc-Size': 'crc16'}})


def tfcs(variant):
    count = 4 if variant == 8 else 6 if variant == 3 else 2 if variant in (2, 7) else 1
    return ('normalTFCI-Signalling', ('complete', {
        'ctfcSize': ('ctfc4Bit', [{'ctfc4': i} for i in range(count)])}))


def fixture(variant):
    prach = {
        'prach-RACH-Info': {'modeSpecificInfo': ('fdd', {
            'availableSignatures': (0xffff, 16), 'availableSF': 'sfpr256',
            'preambleScramblingCodeWordNumber': 0, 'puncturingLimit': 'pl1',
            'availableSubChannelNumbers': (0xfff, 12)})},
        'transportChannelIdentity': 1, 'modeSpecificInfo': ('fdd', {})}
    sccpch = {'secondaryCCPCH-Info': {'modeSpecificInfo': ('fdd', {
        'dummy1': 'mayBeUsed', 'sttd-Indicator': False, 'sf-AndCodeNumber': ('sf256', 3),
        'pilotSymbolExistence': False, 'tfci-Existence': True, 'positionFixedOrFlexible': 'fixed'})}}
    if variant:
        prach.update({'rach-TransportFormatSet': transport(variant), 'rach-TFCS': tfcs(variant)})
        sccpch.update({'tfcs': tfcs(variant), 'fach-PCH-InformationList': [{
            'transportFormatSet': transport(variant), 'transportChannelIdentity': 2, 'ctch-Indicator': False}]})
    if variant == 8:
        prach['prach-RACH-Info']['modeSpecificInfo'][1]['availableSF'] = 'sfpr64'
        sccpch['secondaryCCPCH-Info']['modeSpecificInfo'][1]['sf-AndCodeNumber'] = ('sf64', 8)
        prach.update({
            'prach-Partitioning': ('fdd', [{'accessServiceClass-FDD': {
                'availableSignatureStartIndex': 0, 'availableSignatureEndIndex': 15,
                'assignedSubChannelNumber': (15, 4)}}]),
            'ac-To-ASC-MappingTable': [0] * 7,
            'rach-TransportFormatSet': transport(2), 'rach-TFCS': tfcs(2),
            'modeSpecificInfo': ('fdd', {
                'primaryCPICH-TX-Power': 30, 'constantValue': -10,
                'prach-PowerOffset': {'powerRampStep': 2, 'preambleRetransMax': 8},
                'rach-TransmissionParameters': {'mmax': 4, 'nb01Min': 0, 'nb01Max': 10},
                'aich-Info': {'channelisationCode256': 2, 'sttd-Indicator': False,
                              'aich-TransmissionTiming': 'e0'}})})
        sccpch['fach-PCH-InformationList'][0]['transportFormatSet'] = transport(2)
        sccpch['fach-PCH-InformationList'].append({
            'transportFormatSet': transport(2), 'transportChannelIdentity': 3, 'ctch-Indicator': False})
        sccpch['tfcs'] = tfcs(8)
        sccpch['pich-Info'] = ('fdd', {'channelisationCode256': 4, 'pi-CountPerFrame': 'e18',
                                     'sttd-Indicator': False})
    return {'sib6indicator': False, 'pich-PowerOffset': 0,
            'modeSpecificInfo': ('fdd', {'aich-PowerOffset': 0}),
            'prach-SystemInformationList': [prach], 'sCCPCH-SystemInformationList': [sccpch]}


def main():
    obj = rrc.InformationElements.SysInfoType5
    if len(sys.argv) == 3 and sys.argv[1] == '--decode':
        obj.from_uper(Path(sys.argv[2]).read_bytes())
        print(obj.to_asn1())
        return
    if len(sys.argv) != 3 or sys.argv[1] not in [str(i) for i in range(9)]:
        raise SystemExit('Usage: sib5_pycrate CASE(0..8) OUTPUT.bin | --decode INPUT.bin')
    obj.set_val(fixture(int(sys.argv[1])))
    data = obj.to_uper()
    trace = obj._to_per_ws()  # Unpadded structure; to_uper_ws() adds octet padding.
    bits = trace.get_bl()
    if trace.to_bytes() != data:
        raise RuntimeError('PyCrate normal and traced encoders disagree')
    Path(sys.argv[2]).write_bytes(data)
    print(json.dumps({'bits': bits, 'hex': data.hex()}))


if __name__ == '__main__':
    main()
