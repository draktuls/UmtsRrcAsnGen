"""Convert UMTS R19 ASN.1 value notation to UPER bytes, or bytes back to text."""
import argparse
import copy
import json
from pathlib import Path
import re
import sys

from generator_pkg import release_schema

ROOT = Path(__file__).resolve().parents[1]
if not getattr(sys, 'frozen', False):
    sys.path[:0] = [str(ROOT / '.deps'), str(ROOT / 'build')]


def resolve_type(name, module=None):
    import rrc_r19
    modules = [v for v in vars(rrc_r19).values() if hasattr(v, '_type_')]
    matches = [(m, getattr(m, name.replace('-', '_'))) for m in modules
               if (module is None or m._name_ == module) and name in m._type_]
    if not matches:
        raise ValueError(f'Unknown R19 ASN.1 type: {module + "." if module else ""}{name}')
    if len(matches) != 1:
        raise ValueError(f'Type {name} is ambiguous; select --module explicitly')
    m, obj = matches[0]
    if obj._param:
        raise ValueError(f'{name} is parameterized; select a concrete message type')
    obj.reset_val()
    return m._name_, obj


def parse_value(text, type_name=None, module=None):
    from pycrate_asn1rt.utils import clean_text
    text = clean_text(text).strip()
    # Accept a normal value assignment (sib5 SysInfoType5 ::= {...}), a
    # type-labeled dump (SysInfoType5 ::= {...}), or just a bare value.
    assignment = re.match(
        r'^(?:[a-z][A-Za-z0-9-]*\s+)?'
        r'(?:(?P<module>[A-Za-z][A-Za-z0-9-]*)\.)?'
        r'(?P<type>[A-Z][A-Za-z0-9-]*)\s*::=\s*', text)
    if assignment:
        declared = assignment['type']
        if type_name and type_name != declared:
            raise ValueError(f'Input declares {declared}, but --type selects {type_name}')
        if module and assignment['module'] and module != assignment['module']:
            raise ValueError('Input module conflicts with --module')
        type_name = declared
        module = module or assignment['module']
        text = text[assignment.end():]
    if not type_name:
        raise ValueError('A bare value needs --type, for example --type SysInfoType5')
    module, obj = resolve_type(type_name, module)
    remaining = obj.from_asn1(text)
    if remaining.strip():
        raise ValueError(f'Unexpected text after the value: {remaining[:100]!r}')
    # Check completeness and all nested value/size/range constraints too.
    obj.set_val(copy.deepcopy(obj.get_val()))
    return module, obj


def encode_value(text, type_name=None, module=None, engine='pycrate', imsi=None, *,
                 srnc_identity=None, s_rnti=None, u_rnti=None, c_rnti=None,
                 address_u_rnti=None, transaction_id=None, rrc_release=None,
                 dpch_offset_chips=None, cell_identity=None, _setup_validation=True,
                 _transport_validation=True):
    if engine not in ('pycrate', 'asn1c', 'compare'):
        raise ValueError(f'Unknown UPER encoder: {engine}')
    identity = {}
    if imsi is not None:
        from generator_pkg.identity import validate_imsi
        validate_imsi(imsi)
    from generator_pkg.identity import normalize_rntis
    rntis = normalize_rntis(srnc_identity=srnc_identity, s_rnti=s_rnti,
                            u_rnti=u_rnti, c_rnti=c_rnti, address_u_rnti=address_u_rnti)
    module, obj = parse_value(text, type_name, module)
    historical = rrc_release in release_schema.STANDARDS
    if ((rrc_release is not None and not historical)
            or dpch_offset_chips is not None or cell_identity is not None):
        from generator_pkg.setup import with_setup_options
        changed, info = with_setup_options(obj, obj.get_val(), rrc_release, dpch_offset_chips, cell_identity)
        obj.set_val(changed)
        identity.update(info)
    if imsi is not None:
        from generator_pkg.identity import with_imsi
        changed, info = with_imsi(obj, obj.get_val(), imsi)
        obj.set_val(changed)
        identity.update(info)
    if rntis:
        from generator_pkg.identity import with_rntis
        changed, info = with_rntis(obj, obj.get_val(), **rntis)
        obj.set_val(changed)
        identity.update(info)
    if transaction_id is not None:
        from generator_pkg.identity import with_transaction_id
        changed, info = with_transaction_id(obj, obj.get_val(), transaction_id)
        obj.set_val(changed)
        identity.update(info)
    data = obj.to_uper()
    trace = obj._to_per_ws()  # Meaningful length, before outer octet padding.
    bits = trace.get_bl()
    if data != (trace.to_bytes() or b'\0'):
        raise ValueError('PyCrate normal and traced encoders disagree')
    result = {'module': module, 'type': obj._name, 'encoding': 'UPER',
              'engine': engine, 'bits': bits, 'bytes': len(data),
              'padding_bits': len(data) * 8 - bits, 'hex': data.hex()}
    result.update(identity)
    if historical:
        result.update(rrc_release=rrc_release, rrc_release_converted=False,
                      rrc_release_audit=release_schema.validate(rrc_release, module, obj._name, obj.get_val(), data, bits))
    if _setup_validation:
        from generator_pkg.r3 import validate_setup
        audit = validate_setup(obj._name, obj.get_val(), data, bits, rrc_release)
        if audit is not None:
            result.setdefault('rrc_release_audit', {}).update(audit)
    if _transport_validation:
        from generator_pkg.transport import validate_transport_config
        audit = validate_transport_config(obj._name, obj.get_val())
        if audit is not None:
            result['transport_config_audit'] = audit
    from generator_pkg.setup import timing_diagnostics
    timing = timing_diagnostics(obj._name, obj.get_val())
    if timing is not None:
        result['rrc_setup_timing'] = timing
    if engine in ('asn1c', 'compare'):
        # The previous comparison's C bridge has the SIB5 dependency types.
        # Text parsing still uses PyCrate; UPER is independently encoded by C.
        from generator_pkg.bridge import Bridge
        reference, refbits = Bridge().encode(obj._name, obj.to_cer())
        if historical and (reference != data or refbits != bits):
            raise ValueError('Native UPER differs from the verified historical encoding')
        if engine == 'compare':
            result['match'] = data == reference and bits == refbits
            if not result['match']:
                raise ValueError(f'UPER mismatch: PyCrate={data.hex()} ({bits} bits), '
                                 f'asn1c={reference.hex()} ({refbits} bits)')
        else:
            data, bits = reference, refbits
            result.update(bits=bits, bytes=len(data), padding_bits=len(data) * 8 - bits,
                          hex=data.hex())
    return data, result


def decode_value(data, type_name, module=None, *, rrc_release=None):
    from pycrate_core.charpy import Charpy
    module, obj = resolve_type(type_name, module)
    char = Charpy(data)
    obj.from_uper(char)
    if char.len_bit():
        raise ValueError(f'Trailing data after the UPER value: {char.len_bit()} bits')
    # A complete UPER encoding has zero padding in its final octet.
    if obj.to_uper() != data:
        raise ValueError('Input differs from its re-encoding (padding or noncanonical encoding)')
    if rrc_release is not None:
        if rrc_release not in release_schema.STANDARDS:
            raise ValueError('The optional decode compatibility check accepts r11 or r14')
        release_schema.validate(rrc_release, module, type_name, obj.get_val(), data, obj._to_per_ws().get_bl())
    return f'value {module}.{obj._name} ::= {obj.to_asn1()}\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for command in ('encode', 'decode'):
        cmd = commands.add_parser(command)
        cmd.add_argument('input', type=Path, help='ASN.1 value text' if command == 'encode' else 'Raw UPER file')
        cmd.add_argument('-o', '--output', type=Path, required=command == 'encode',
                         help='Output file (decode defaults to printing the text)')
        cmd.add_argument('--type', dest='type_name', required=command == 'decode',
                         help='ASN.1 type, e.g. SysInfoType5; inferred from a text assignment')
        cmd.add_argument('--module', help='ASN.1 module, e.g. InformationElements')
        if command == 'decode':
            cmd.add_argument('--rrc-release', choices=release_schema.STANDARDS)
        if command == 'encode':
            cmd.add_argument('--imsi', help='Set InitialUE-Identity to this 6..15 digit IMSI; preserve leading zeros')
            from generator_pkg.identity import add_rnti_arguments
            add_rnti_arguments(cmd)
            from generator_pkg.setup import add_setup_arguments
            add_setup_arguments(cmd)
            cmd.add_argument('--engine', choices=['pycrate', 'asn1c', 'compare'], default='pycrate',
                             help='UPER encoder; asn1c/compare support the types in codec_bridge.c')
    args = parser.parse_args(argv)
    if args.output and args.input.resolve() == args.output.resolve():
        parser.error('Input and output must be different files')
    try:
        if args.command == 'encode':
            from generator_pkg.identity import rnti_options
            from generator_pkg.setup import setup_options
            data, result = encode_value(args.input.read_text(encoding='utf-8-sig'),
                                        args.type_name, args.module, args.engine, args.imsi,
                                        **rnti_options(args), **setup_options(args))
            # No output is written until parsing, validation and comparison pass.
            args.output.write_bytes(data)
            print(json.dumps(result))
        else:
            text = decode_value(args.input.read_bytes(), args.type_name, args.module, rrc_release=args.rrc_release)
            if args.output:
                args.output.write_text(text, encoding='utf-8')
            else:
                print(text, end='')
    except Exception as error:
        parser.exit(2, f'Error: {error}\n')


if __name__ == '__main__':
    main()
