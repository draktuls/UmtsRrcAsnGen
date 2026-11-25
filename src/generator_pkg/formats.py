"""Lossless, copyable representations of one encoded byte buffer."""
import json
import keyword
import re

FORMATS = ('hex', 'c', 'char', 'python-list', 'python-bytes')


def render(data, bits, name='message'):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name) or keyword.iskeyword(name) or name in {
        'char', 'int', 'long', 'short', 'signed', 'unsigned', 'const', 'static', 'void', 'float', 'double', 'sizeof'}:
        raise ValueError('The output variable must be a valid C/Python identifier')
    lines = ['    ' + ', '.join(f'0x{x:02X}' for x in data[i:i+16]) + ',' for i in range(0, len(data), 16)]
    array = '\n'.join(lines)
    metadata = f'static const size_t {name}_len = {len(data)};\nstatic const size_t {name}_bits = {bits};\n'
    pylist = f'{name} = [\n' + array + f'\n]\n{name}_bits = {bits}\n'
    pybytes = f'{name} = (\n' + '\n'.join(
        '    b"' + ''.join(f'\\x{x:02x}' for x in data[i:i+16]) + '"' for i in range(0, len(data), 16))
    pybytes += f'\n)\n{name}_bits = {bits}\n'
    return {
        'hex': data.hex() + '\n',
        'c': '#include <stdint.h>\n#include <stddef.h>\n' +
             f'static const uint8_t {name}[] = {{\n{array}\n}};\n' + metadata,
        'char': '#include <stddef.h>\n' + f'static const unsigned char {name}[] = {{\n{array}\n}};\n' + metadata,
        'python-list': pylist, 'python-bytes': pybytes}


def write_outputs(folder, stem, data, result, name='message'):
    folder.mkdir(parents=True, exist_ok=True)
    text = render(data, result['bits'], name)
    suffixes = {'hex': '.hex', 'c': '.uint8.h', 'char': '.uchar.h',
                'python-list': '.list.py', 'python-bytes': '.bytes.py'}
    (folder / (stem + '.bin')).write_bytes(data)
    for key, suffix in suffixes.items():
        (folder / (stem + suffix)).write_text(text[key], encoding='utf-8')
    (folder / (stem + '.json')).write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
