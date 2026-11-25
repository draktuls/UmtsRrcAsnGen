"""Bit-exact UMTS BCCH/BCH wrapping, segmentation, export and reassembly.

TS 25.331 V19.0.1: 10.2.48, 10.3.8.17-22, 12.1.3. Fixed-size
complete/first/subsequent/last alternatives fill one 246-bit BCH block.
"""
import copy
import json
import math
from pathlib import Path

from asn1_value import encode_value, parse_value, resolve_type
from generator_pkg.formats import render, write_outputs
from generator_pkg.profiles import sib_types

TRANSPORT_BITS = 246
STORAGE_BYTES = 31
LEGACY = {'SysInfoType8', 'SysInfoType9', 'SysInfoType10'}


def sib_tag(type_name, bch):
    if type_name in LEGACY:
        raise ValueError(f'{type_name} has only an obsolete dummy broadcast tag in R19; it cannot be broadcast')
    valid = set(sib_types()) | {'MasterInformationBlock', 'SysInfoTypeSB1', 'SysInfoTypeSB2', 'SysInfoTypeSB3'}
    if type_name not in valid:
        raise ValueError(f'{type_name} is not an information block; RRC connection messages use other logical channels')
    if bch not in (1, 2):
        raise ValueError('BCH must be 1 or 2')
    if type_name == 'MasterInformationBlock':
        key = 'masterInformationBlock'
    elif type_name.startswith('SysInfoTypeSB'):
        key = 'schedulingBlock' + type_name[-1]
    else:
        key = 'systemInformationBlockType' + type_name[len('SysInfoType'):]
    enum = resolve_type('SIB-Type' if bch == 1 else 'SIB-Type2')[1]
    if key in enum._cont:
        return key
    if bch == 1 and type_name.startswith('SysInfoType') and not type_name.startswith('SysInfoTypeSB'):
        return 'extensionType'
    raise ValueError(f'{type_name} is not defined on BCH{bch}; select the other BCH')


def unpack_bits(data, bits):
    if not isinstance(bits, int) or bits < 1:
        raise ValueError('The information block must have a positive meaningful bit count')
    if len(data) != (bits + 7) // 8:
        raise ValueError('Byte count does not match the meaningful bit count')
    padding = len(data) * 8 - bits
    number = int.from_bytes(data, 'big')
    if padding and number & ((1 << padding) - 1):
        raise ValueError('Nonzero bits after the supplied meaningful bit count')
    return number >> padding


def pack_bits(number, bits):
    return (number << (-bits % 8)).to_bytes((bits + 7) // 8, 'big')


def load_block(path, type_name=None, input_format='auto', bits=None, engine='compare', setup_validation=True,
               transport_validation=True):
    path = Path(path)
    if input_format == 'auto':
        input_format = 'asn1' if path.suffix.lower() in ('.asn1', '.asn', '.txt') else 'hex' if path.suffix.lower() == '.hex' else 'binary'
    if input_format == 'asn1':
        text = path.read_text(encoding='utf-8-sig')
        data, result = encode_value(text, type_name, engine=engine, _setup_validation=setup_validation,
                                    _transport_validation=transport_validation)
        if bits is not None and bits != result['bits']:
            raise ValueError('--bits conflicts with the ASN.1 value encoding')
        return data, result['bits'], result['type'], 'ASN.1 parsed and encoded'
    if not type_name:
        # generator's metadata is available next to its binary/hex exports.
        sidecar = path.with_suffix('.json')
        if sidecar.is_file():
            meta = json.loads(sidecar.read_text(encoding='utf-8'))
            type_name = meta.get('type')
            if bits is None:
                bits = meta.get('bits')
    if not type_name:
        raise ValueError('Binary/hex input needs --type or generator metadata beside it')
    if input_format == 'hex':
        text = path.read_text(encoding='utf-8-sig').strip()
        if text.lower().startswith('0x'):
            text = text[2:]
        try:
            data = bytes.fromhex(text)
        except ValueError as error:
            raise ValueError('Hex input must contain hexadecimal bytes, optionally separated by spaces') from error
    else:
        data = path.read_bytes()
    check_transport = transport_validation and type_name in ('SysInfoType5', 'SysInfoType6')
    if bits is None or check_transport:
        # Decode to determine the basic production's bit length, rather than
        # accidentally segmenting the outer PER octet padding as SIB data.
        from pycrate_core.charpy import Charpy
        _, obj = resolve_type(type_name)
        char = Charpy(data)
        obj.from_uper(char)
        if char.len_bit() or obj.to_uper() != data:
            raise ValueError('Input is not one canonical UPER value; supply exact --bits for an opaque external encoding')
        actual_bits = obj._to_per_ws().get_bl()
        if bits is not None and bits != actual_bits:
            raise ValueError('Supplied meaningful bit count does not match the decoded information block')
        bits = actual_bits
        validation = 'bit count inferred by decoding the R19 value'
        if check_transport:
            from generator_pkg.transport import validate_transport_config
            validate_transport_config(type_name, obj.get_val())
            validation += '; transport logical-channel rules checked'
    else:
        validation = 'explicit/metadata bit count; payload bytes treated as opaque'
    unpack_bits(data, bits)
    return data, bits, type_name, validation


def fragment_count(bits, bch):
    complete, fragment = (226, 222) if bch == 1 else (236, 232)
    return 1 if bits <= complete else math.ceil(bits / fragment)


def choose_sfns(type_name, count, bch, start_sfn=None, step=2, sfns=None,
                schedule=None, mib_period=8, sb3_period=64, duplex='fdd'):
    origin = 'consecutive demonstration; align with your MIB/SB schedule before transmission'
    if schedule is not None:
        plan = json.loads(Path(schedule).read_text(encoding='utf-8')) if isinstance(schedule, (str, Path)) else schedule
        row = next((r for r in plan['rows'] if r['type'] == type_name), None)
        if row is None:
            raise ValueError(f'{type_name} is not in that broadcast schedule')
        if row['bch'] != bch:
            raise ValueError(f'The schedule places {type_name} on BCH{row["bch"]}; select that BCH')
        sfns = list(row['segment_sfn'])
        if row['seg_count'] != count:
            raise ValueError('Payload segment count changed; update the MIB/SB scheduling information before wrapping')
        if type_name == 'MasterInformationBlock':
            mib_period = row['period_frames']
        if type_name == 'SysInfoTypeSB3':
            sb3_period = row['period_frames']
        origin = 'supplied MIB/SB schedule'
    if not isinstance(step, int) or step not in range(2, 33, 2):
        raise ValueError('SFN step must be an even number from 2 through 32')
    if sfns is None:
        start = (4 if type_name == 'SysInfoTypeSB3' else 0) if start_sfn is None else start_sfn
        sfns = [start + i * step for i in range(count)]
    if len(sfns) != count:
        raise ValueError(f'Expected {count} SFNs, got {len(sfns)}')
    if any(not isinstance(sfn, int) or sfn < 0 or sfn > 4094 or sfn % 2 for sfn in sfns):
        raise ValueError('Every BCH transmission must start at an even SFN in 0..4094; segments cannot cross the SFN cycle boundary')
    if any(b - a not in range(2, 33, 2) for a, b in zip(sfns, sfns[1:])):
        raise ValueError('Consecutive segment offsets must be even and in 2..32 frames')
    if type_name == 'MasterInformationBlock':
        if mib_period not in ((8,) if duplex == 'fdd' else (8, 16, 32)):
            raise ValueError('FDD MIB repetition is 8 frames; TDD allows 8, 16 or 32')
        if sfns[0] % mib_period or sfns != [sfns[0] + 2*i for i in range(count)] or 2*count > mib_period:
            raise ValueError('MIB segments must start at position 0 and be consecutive within its fixed repetition period')
    if type_name == 'SysInfoTypeSB3':
        if sb3_period not in (8, 16, 32, 64) or sfns[0] % sb3_period != 4 or sfns != [sfns[0] + 2*i for i in range(count)] or 4 + 2*(count-1) >= sb3_period:
            raise ValueError('SB3 must start at position 4, with consecutive segments inside its 8/16/32/64-frame period')
    return sfns, origin


def wrap_block(data, bits, type_name, bch=1, engine='compare', rrc_release=None, **timing):
    if rrc_release is not None:
        from asn1_value import decode_value
        _, checked = encode_value(decode_value(data, type_name), engine=engine, rrc_release=rrc_release)
        if checked['bits'] != bits:
            raise ValueError('Meaningful bit count differs from the release-checked payload')
    tag = sib_tag(type_name, bch)
    number = unpack_bits(data, bits)
    count = fragment_count(bits, bch)
    capacity = 222 if bch == 1 else 232
    if count > 16:
        raise ValueError(f'{type_name} needs {count} segments, but R19 permits only 16; '
                         f'BCH{bch} supports at most {16*capacity} segmented payload bits '
                         f'({bits} supplied). Reduce the information block; it cannot be split into multiple fake SIBs.')
    sfns, timing_origin = choose_sfns(type_name, count, bch, **timing)
    wrapper_type = 'BCCH-BCH-Message' if bch == 1 else 'BCCH-BCH2-Message'
    packets = []
    offset = 0
    for index, sfn in enumerate(sfns):
        if count == 1:
            kind, choice, field_size = 'complete', 'completeSIB' if bch == 1 else 'combination10', 226 if bch == 1 else 236
        else:
            kind = 'first' if index == 0 else 'last' if index == count-1 else 'subsequent'
            choice = {'first': 'firstSegment', 'last': 'lastSegment', 'subsequent': 'subsequentSegment'}[kind] if bch == 1 else {
                'first': 'combination2', 'last': 'combination11', 'subsequent': 'combination3'}[kind]
            field_size = capacity
        take = min(field_size, bits - offset)
        fragment = (number >> (bits - offset - take)) & ((1 << take) - 1)
        part = {'sib-Type': tag, 'sib-Data-fixed': (fragment << (field_size - take), field_size)}
        if kind == 'first':
            part['seg-Count'] = count
        elif kind in ('last', 'subsequent'):
            part['segmentIndex'] = index
        message = {'sfn-Prime': sfn // 2, 'payload': (choice, part)} if bch == 1 else {'segmentCombination': (choice, part)}
        value = {'message': message}
        _, obj = resolve_type(wrapper_type)
        obj.set_val(copy.deepcopy(value))
        notation = f'bcch {wrapper_type} ::= {obj.to_asn1()}\n'
        encoded, result = encode_value(notation, engine=engine, rrc_release=rrc_release)
        if result['bits'] != TRANSPORT_BITS or len(encoded) != STORAGE_BYTES:
            raise ValueError('Internal error: fixed BCH message did not encode to 246 meaningful bits')
        result.update(index=index, segment_kind=kind, sfn=sfn, sfn_prime=sfn // 2 if bch == 1 else None,
                      sib_type=type_name, sib_tag=tag, bch=bch, source_bit_offset=offset,
                      source_fragment_bits=take, sib_data_field_bits=field_size,
                      sib_fixed_padding_bits=field_size - take)
        packets.append({'data': encoded, 'result': result, 'asn1': notation})
        offset += take
    manifest = {'format': 'generator-bcch-v1', 'sib_type': type_name, 'bch': bch,
                'container_type': wrapper_type, 'source_bits': bits, 'source_bytes': len(data),
                'segment_count': count, 'transport_bits_per_message': TRANSPORT_BITS,
                'storage_bytes_per_message': STORAGE_BYTES, 'storage_padding_bits_per_message': 2,
                'timing_source': timing_origin,
                'type_identified_by_schedule': tag == 'extensionType',
                'source_hex': data.hex(), 'messages': [p['result'] for p in packets]}
    if rrc_release is not None:
        manifest['source_release_audit'] = checked['rrc_release_audit']
    if reassemble([p['data'] for p in packets], type_name, bits, bch) != data:
        raise ValueError('Internal error: BCCH segmentation round trip failed')
    return packets, manifest


def reassemble(buffers, type_name, source_bits, bch=1):
    if not isinstance(source_bits, int) or source_bits < 1:
        raise ValueError('Reassembly needs a positive meaningful source bit count')
    tag = sib_tag(type_name, bch)
    wrapper_type = 'BCCH-BCH-Message' if bch == 1 else 'BCCH-BCH2-Message'
    if len(buffers) != fragment_count(source_bits, bch) or not 1 <= len(buffers) <= 16:
        raise ValueError('Message count does not match the source length')
    collected, length = 0, 0
    for index, data in enumerate(buffers):
        if len(data) != 31 or data[-1] & 3:
            raise ValueError('Each BCH buffer must contain 246 bits in 31 bytes with two zero storage bits')
        obj = resolve_type(wrapper_type)[1]
        obj.from_uper(data)
        value = obj.get_val()['message']
        kind, part = value['payload' if bch == 1 else 'segmentCombination']
        expected = ('completeSIB' if bch == 1 else 'combination10') if len(buffers) == 1 else (
            ('firstSegment' if index == 0 else 'lastSegment' if index == len(buffers)-1 else 'subsequentSegment')
            if bch == 1 else ('combination2' if index == 0 else 'combination11' if index == len(buffers)-1 else 'combination3'))
        if kind != expected or part['sib-Type'] != tag:
            raise ValueError('Wrong message kind, order or SIB tag during reassembly')
        if index == 0 and len(buffers) > 1 and part['seg-Count'] != len(buffers):
            raise ValueError('First-segment SEG_COUNT does not match the supplied messages')
        if index and part.get('segmentIndex') != index:
            raise ValueError('Segment index is missing, duplicated or out of order')
        number, size = part['sib-Data-fixed']
        collected = (collected << size) | number
        length += size
    padding = length - source_bits
    if padding < 0 or collected & ((1 << padding) - 1):
        raise ValueError('Reassembled fixed-field padding is not zero')
    return pack_bits(collected >> padding, source_bits)


def render_packets(packets, name='bcch_messages'):
    # Reuse identifier validation and the byte formatter used by information blocks.
    render(packets[0]['data'], 246, name)
    count = len(packets)
    sfns = [p['result']['sfn'] for p in packets]
    arrays = ['    {' + ', '.join(f'0x{x:02X}' for x in p['data']) + '},' for p in packets]
    common = f'static const size_t {name}_count = {count};\nstatic const size_t {name}_bits = 246;\n'
    common += f'static const unsigned short {name}_sfn[{count}] = {{' + ', '.join(map(str, sfns)) + '};\n'
    forms = {'hex': ''.join(p['data'].hex() + '\n' for p in packets)}
    for key, typename, includes in [('c', 'uint8_t', '#include <stdint.h>\n#include <stddef.h>\n'),
                                     ('char', 'unsigned char', '#include <stddef.h>\n')]:
        forms[key] = includes + f'static const {typename} {name}[{count}][31] = {{\n' + '\n'.join(arrays) + '\n};\n' + common
    forms['python-list'] = name + ' = [\n' + '\n'.join(
        '    [' + ', '.join(f'0x{x:02x}' for x in p['data']) + '],' for p in packets) + '\n]\n'
    forms['python-bytes'] = name + ' = [\n' + '\n'.join(
        '    b"' + ''.join(f'\\x{x:02x}' for x in p['data']) + '",' for p in packets) + '\n]\n'
    for key in ('python-list', 'python-bytes'):
        forms[key] += f'{name}_bits = 246\n{name}_sfn = {sfns!r}\n'
    return forms


def write_packets(folder, packets, manifest, name='bcch_messages', input_path=None):
    folder = Path(folder)
    forms = render_packets(packets, name)
    names = ['messages.bin', 'messages.hex', 'messages.uint8.h', 'messages.uchar.h',
             'messages.list.py', 'messages.bytes.py', 'messages.json', 'source.uper']
    for index in range(len(packets)):
        names += [f'bcch_{index:03d}' + suffix for suffix in
                  ('.bin', '.hex', '.uint8.h', '.uchar.h', '.list.py', '.bytes.py', '.json', '.asn1')]
    if input_path is not None and Path(input_path).resolve() in {(folder / n).resolve() for n in names}:
        raise ValueError('The output folder would overwrite the information-block input')
    folder.mkdir(parents=True, exist_ok=True)
    manifest = copy.deepcopy(manifest)
    for index, packet in enumerate(packets):
        stem = f'bcch_{index:03d}'
        write_outputs(folder, stem, packet['data'], packet['result'], f'{name}_{index:03d}')
        (folder / (stem + '.asn1')).write_text(packet['asn1'], encoding='utf-8')
        manifest['messages'][index]['file'] = stem + '.bin'
    suffixes = {'hex': '.hex', 'c': '.uint8.h', 'char': '.uchar.h', 'python-list': '.list.py', 'python-bytes': '.bytes.py'}
    for kind, suffix in suffixes.items():
        (folder / ('messages' + suffix)).write_text(forms[kind], encoding='utf-8')
    (folder / 'messages.bin').write_bytes(b''.join(p['data'] for p in packets))
    (folder / 'source.uper').write_bytes(bytes.fromhex(manifest['source_hex']))
    (folder / 'messages.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


def reassemble_manifest(path):
    path = Path(path).resolve()
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if manifest.get('format') != 'generator-bcch-v1':
        raise ValueError('Not a generator BCCH manifest')
    buffers = []
    for record in manifest['messages']:
        message_file = (path.parent / record['file']).resolve()
        if not message_file.is_relative_to(path.parent):
            raise ValueError('BCCH message file is outside its manifest folder')
        buffers.append(message_file.read_bytes())
    data = reassemble(buffers, manifest['sib_type'], manifest['source_bits'], manifest['bch'])
    if data.hex() != manifest['source_hex']:
        raise ValueError('Reassembled bytes differ from the original information block')
    return data, manifest
