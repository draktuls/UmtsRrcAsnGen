"""Encode and decode UMTS R19 RRC messages using ASN.1 value notation and UPER."""
import argparse
import copy
import json
from pathlib import Path
import sys

from asn1_value import encode_value, decode_value, parse_value, resolve_type
from generator_pkg import PRODUCT_NAME, VERSION
from generator_pkg.downlink import CONTAINERS
from generator_pkg.formats import FORMATS, render, write_outputs
from generator_pkg.identity import add_rnti_arguments, rnti_options
from generator_pkg.setup import add_setup_arguments, setup_options

WRAPPER_COMMANDS = {'bcch_wrapper': 'bcch', 'ccch_wrapper': 'ccch', 'dcch_wrapper': 'dcch',
                    'ul_dcch_wrapper': 'ul-dcch'}


def wrapper_name():
    return Path(sys.executable if getattr(sys, 'frozen', False) else sys.argv[0]).stem.lower()


def product_root():
    return Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1] / 'generator'


def main(argv=None):
    parser = argparse.ArgumentParser(description=f'{PRODUCT_NAME}. {__doc__}')
    parser.add_argument('--version', action='version', version=f'{PRODUCT_NAME} {VERSION} / UMTS R19 / PyCrate 0.8.1')
    commands = parser.add_subparsers(dest='command', required=True)
    enc = commands.add_parser('encode', help='ASN.1 value notation -> UPER bytes and source arrays')
    enc.add_argument('input', type=Path)
    enc.add_argument('--type', dest='type_name')
    enc.add_argument('--module')
    enc.add_argument('--imsi', help='Set InitialUE-Identity to this 6..15 digit IMSI; preserve leading zeros')
    add_rnti_arguments(enc)
    add_setup_arguments(enc)
    enc.add_argument('--engine', choices=['pycrate', 'asn1c', 'compare'], default='compare')
    enc.add_argument('--format', choices=['all', 'raw', *FORMATS], default='all')
    enc.add_argument('-o', '--output', type=Path, help='Write raw UPER bytes to this file')
    enc.add_argument('--out-dir', type=Path, help='Write .bin, .hex, C arrays, Python forms and metadata')
    enc.add_argument('--name', default='message', help='Variable name in C/Python output')
    dec = commands.add_parser('decode', help='Raw UPER bytes -> ASN.1 value notation')
    dec.add_argument('input', type=Path)
    dec.add_argument('--type', dest='type_name', required=True)
    dec.add_argument('--module')
    dec.add_argument('--rrc-release', choices=['r11', 'r14'], help='Verify historical wire compatibility')
    dec.add_argument('-o', '--output', type=Path)
    listing = commands.add_parser('list', help='List the shipped example catalog')
    listing.add_argument('--duplex', choices=['fdd', 'tdd', 'mixed'])
    listing.add_argument('--profile', choices=['minimal', 'normal', 'extreme'])
    listing.add_argument('--json', action='store_true')
    validate = commands.add_parser('validate', help='Validate a value, or every shipped example')
    validate.add_argument('input', nargs='?', type=Path)
    validate.add_argument('--type', dest='type_name')
    validate.add_argument('--rrc-release', choices=['r3', 'r11', 'r14', 'r19'], help='Schema policy for a single input')
    validate.add_argument('--all', action='store_true')
    edit = commands.add_parser('add-srb', help='Add/replace an SRB using an existing DCH in an r3 setup')
    edit.add_argument('input', type=Path)
    edit.add_argument('-o', '--output', type=Path, required=True)
    edit.add_argument('--id', type=int, default=4)
    edit.add_argument('--transport', type=int, default=1)
    edit.add_argument('--mode', choices=['am', 'um', 'tm'], default='am')
    edit.add_argument('--duplex', choices=['fdd', 'tdd'], default='fdd')
    edit.add_argument('--imsi', help='Also set InitialUE-Identity to this IMSI in the edited setup')
    add_rnti_arguments(edit)
    add_setup_arguments(edit)
    rb = commands.add_parser('data-bearer', help='Create RadioBearerSetup for RB5+ using an existing DCH')
    rb.add_argument('-o', '--output', type=Path, required=True)
    rb.add_argument('--id', type=int, default=5)
    rb.add_argument('--logical-id', type=int, default=5)
    rb.add_argument('--transport', type=int, default=1)
    rb.add_argument('--mode', choices=['am', 'um', 'tm'], default='am')
    rb.add_argument('--duplex', choices=['fdd', 'tdd'], default='fdd')
    parent_alias = wrapper_name() == 'bcch_wrapper'
    bcch = commands.add_parser('bcch', help='Wrap an information block in one or more 246-bit BCCH/BCH messages',
                              **({'prog': 'bcch_wrapper.exe' if getattr(sys, 'frozen', False) else 'bcch_wrapper.py'} if parent_alias else {}))
    bcch.add_argument('input', type=Path)
    bcch.add_argument('--rrc-release', choices=['r11', 'r14'], help='Check the complete SIB and each BCCH envelope against the selected release')
    bcch.add_argument('--type', dest='type_name', help='Required for raw input without generator metadata')
    bcch.add_argument('--input-format', choices=['auto', 'asn1', 'binary', 'hex'], default='auto')
    bcch.add_argument('--bits', type=int, help='Meaningful source bits, excluding UPER octet padding')
    bcch.add_argument('--bch', choices=['auto', '1', '2'], default='auto')
    timing = bcch.add_mutually_exclusive_group()
    timing.add_argument('--start-sfn', type=int, help='First even SFN; default 0 (SB3 defaults to 4)')
    timing.add_argument('--sfns', help='Explicit comma-separated SFNs, one per segment')
    timing.add_argument('--schedule', type=Path, help='Use the matching row of generator schedule.json')
    bcch.add_argument('--step', type=int, default=2, help='Segment offset in frames, even 2..32')
    bcch.add_argument('--duplex', choices=['fdd', 'tdd'], default='fdd')
    bcch.add_argument('--mib-period', type=int, default=8, help='MIB repetition: FDD 8; TDD 8/16/32')
    bcch.add_argument('--sb3-period', type=int, default=64, help='SB3 repetition: 8/16/32/64')
    bcch.add_argument('--engine', choices=['pycrate', 'asn1c', 'compare'], default='compare')
    bcch.add_argument('--format', choices=['all', 'raw', *FORMATS], default='all')
    bcch.add_argument('--out-dir', type=Path, help='Write per-message and combined buffers in all formats')
    bcch.add_argument('--name', default='bcch_messages')
    assemble = commands.add_parser('bcch-reassemble', help='Verify and reassemble a BCCH output manifest')
    assemble.add_argument('manifest', type=Path)
    assemble.add_argument('-o', '--output', type=Path, required=True)
    for channel, container in CONTAINERS.items():
        alias = WRAPPER_COMMANDS.get(wrapper_name()) == channel
        wrapper = commands.add_parser(channel, help=f'Wrap a payload in {container}',
            **({'prog': wrapper_name() + ('.exe' if getattr(sys, 'frozen', False) else '.py')} if alias else {}))
        wrapper.add_argument('input', type=Path)
        wrapper.add_argument('--type', dest='type_name', help='Payload type, required for bare/raw input without metadata')
        if channel != 'ul-dcch':
            add_rnti_arguments(wrapper)
        if channel == 'ccch':
            wrapper.add_argument('--imsi', help='Set the inner message InitialUE-Identity to this 6..15 digit IMSI')
            add_setup_arguments(wrapper)
        else:
            wrapper.add_argument('--rrc-release', choices=['r11', 'r14'], help='Check both payload and PDU against the selected release')
        wrapper.add_argument('--integrity-mac', help='Caller-computed four-byte MAC, eight hex digits; no MAC is computed here')
        wrapper.add_argument('--integrity-sequence', type=int, help='RRC message sequence number 0..15, used with --integrity-mac')
        _pdu_arguments(wrapper)
    unwrap = commands.add_parser('unwrap', aliases=['downlink-unwrap'], help='Extract the inner payload from a CCCH or DCCH PDU')
    unwrap.add_argument('input', type=Path)
    unwrap.add_argument('--channel', choices=CONTAINERS, required=True)
    _pdu_arguments(unwrap)
    args = parser.parse_args(argv)
    try:
        if args.command == 'encode':
            data, result = encode_value(args.input.read_text(encoding='utf-8-sig'), args.type_name,
                                        args.module, args.engine, args.imsi, **rnti_options(args), **setup_options(args))
            forms = render(data, result['bits'], args.name)
            if args.output:
                if args.output.resolve() == args.input.resolve():
                    raise ValueError('Input and output paths must differ')
                args.output.write_bytes(data)
            if args.out_dir:
                suffixes = ('.bin', '.hex', '.uint8.h', '.uchar.h', '.list.py', '.bytes.py', '.json')
                if any((args.out_dir / (args.input.stem + suffix)).resolve() == args.input.resolve()
                       for suffix in suffixes):
                    raise ValueError('The output directory would overwrite the ASN.1 input; choose another directory')
                write_outputs(args.out_dir, args.input.stem, data, result, args.name)
            if args.format == 'raw':
                if not args.output and not args.out_dir:
                    sys.stdout.buffer.write(data)
            elif args.format == 'all':
                print(json.dumps(result))
                for kind in FORMATS:
                    print(f'\n--- {kind} ---\n{forms[kind]}', end='')
            else:
                print(forms[args.format], end='')
        elif args.command == 'decode':
            text = decode_value(args.input.read_bytes(), args.type_name, args.module, rrc_release=args.rrc_release)
            if args.output:
                if args.output.resolve() == args.input.resolve():
                    raise ValueError('Input and output paths must differ')
                args.output.write_text(text, encoding='utf-8')
            else:
                print(text, end='')
        elif args.command == 'list':
            catalog = json.loads((product_root() / 'catalog.json').read_text(encoding='utf-8'))
            rows = [r for r in catalog['examples'] if
                    (not args.duplex or r['duplex'] == args.duplex) and
                    (not args.profile or r['profile'] == args.profile)]
            if args.json:
                print(json.dumps(rows, indent=2))
            else:
                for row in rows:
                    print(f'{row["duplex"]:5} {row["profile"]:7} {row["type"]:26} {row["bits"]:7} bits  {row["path"]}')
        elif args.command == 'validate':
            if args.all:
                if args.rrc_release:
                    raise ValueError('--rrc-release applies to a single setup input')
                catalog = json.loads((product_root() / 'catalog.json').read_text(encoding='utf-8'))
                for row in catalog['examples']:
                    data, result = encode_value((product_root() / row['path']).read_text(encoding='utf-8'), engine='compare')
                    if result['bits'] != row['bits'] or data.hex() != row['hex']:
                        raise ValueError(f'Changed example: {row["path"]}; update its expected output deliberately')
                print(f'PASS: {len(catalog["examples"])} ASN.1 examples, both UPER encoders agree')
            elif args.input:
                _, result = encode_value(args.input.read_text(encoding='utf-8-sig'), args.type_name,
                                         engine='compare', rrc_release=args.rrc_release)
                print(json.dumps(result))
            else:
                raise ValueError('Pass an input file or --all')
        elif args.command == 'bcch':
            from generator_pkg.bcch import load_block, wrap_block, write_packets, render_packets
            data, bits, type_name, validation = load_block(args.input, args.type_name, args.input_format, args.bits, args.engine)
            if (args.schedule or args.sfns) and args.step != 2:
                raise ValueError('--step applies only to a consecutive timeline, not --schedule or --sfns')
            bch_number = 2 if type_name == 'SysInfoTypeSB3' else 1
            if args.schedule and args.bch == 'auto':
                plan = json.loads(args.schedule.read_text(encoding='utf-8'))
                row = next((r for r in plan['rows'] if r['type'] == type_name), None)
                if row:
                    bch_number = row['bch']
            elif args.bch != 'auto':
                bch_number = int(args.bch)
            sfns = [int(v.strip()) for v in args.sfns.split(',')] if args.sfns else None
            packets, manifest = wrap_block(data, bits, type_name, bch_number, args.engine,
                start_sfn=args.start_sfn, step=args.step, sfns=sfns, schedule=args.schedule,
                mib_period=args.mib_period, sb3_period=args.sb3_period, duplex=args.duplex,
                rrc_release=args.rrc_release)
            manifest.update(source_validation=validation, input=str(args.input), duplex=args.duplex)
            forms = render_packets(packets, args.name)
            if args.out_dir:
                manifest = write_packets(args.out_dir, packets, manifest, args.name, args.input)
            if args.format == 'raw':
                if not args.out_dir:
                    sys.stdout.buffer.write(b''.join(p['data'] for p in packets))
            elif args.format == 'all':
                print(json.dumps({k: v for k, v in manifest.items() if k not in ('messages', 'source_hex')}))
                for kind in FORMATS:
                    print(f'\n--- {kind} ---\n{forms[kind]}', end='')
            else:
                print(forms[args.format], end='')
        elif args.command in CONTAINERS or args.command in ('unwrap', 'downlink-unwrap'):
            from generator_pkg.downlink import wrap_file, unwrap_file, write_downlink
            if args.command in ('unwrap', 'downlink-unwrap'):
                data, result, text = unwrap_file(args.input, args.channel, args.input_format, args.bits, args.engine)
            else:
                mac = bytes.fromhex(args.integrity_mac) if args.integrity_mac is not None else None
                data, result, text = wrap_file(args.input, args.command, args.type_name,
                    args.input_format, args.bits, args.engine, mac, args.integrity_sequence,
                    imsi=args.imsi if args.command == 'ccch' else None, **rnti_options(args), **setup_options(args))
            forms = render(data, result['bits'], args.name)
            if args.output and args.output.resolve() == args.input.resolve():
                raise ValueError('Input and output paths must differ')
            if args.out_dir:
                write_downlink(args.out_dir, data, result, text, args.name, args.input)
            if args.output:
                args.output.write_bytes(data)
            if args.format == 'raw':
                if not args.output and not args.out_dir:
                    sys.stdout.buffer.write(data)
            elif args.format == 'all':
                print(json.dumps(result))
                for kind in FORMATS:
                    print(f'\n--- {kind} ---\n{forms[kind]}', end='')
            else:
                print(forms[args.format], end='')
        elif args.command == 'bcch-reassemble':
            from generator_pkg.bcch import reassemble_manifest
            if args.output.resolve() == args.manifest.resolve():
                raise ValueError('Output must differ from the manifest')
            data, manifest = reassemble_manifest(args.manifest)
            if args.output.resolve() in {(args.manifest.parent / row['file']).resolve() for row in manifest['messages']}:
                raise ValueError('Output must not overwrite a BCCH input buffer')
            args.output.write_bytes(data)
            print(json.dumps({'type': manifest['sib_type'], 'bits': manifest['source_bits'],
                              'bytes': len(data), 'segments': manifest['segment_count'], 'round_trip': True}))
        elif args.command in ('add-srb', 'data-bearer'):
            from generator_pkg.channels import add_srb, data_bearer
            if args.command == 'add-srb':
                if args.input.resolve() == args.output.resolve():
                    raise ValueError('Choose a different output file so the source recipe stays available')
                _, obj = parse_value(args.input.read_text(encoding='utf-8-sig'), 'RRCConnectionSetup')
                value = add_srb(obj.get_val(), args.id, args.transport, args.mode, args.duplex)
                typename = 'RRCConnectionSetup'
            else:
                value = data_bearer(args.id, args.logical_id, args.transport, args.mode, args.duplex)
                typename = 'RadioBearerSetup'
            module, obj = resolve_type(typename)
            obj.set_val(copy.deepcopy(value))
            identity = {}
            if args.command == 'add-srb' and setup_options(args):
                from generator_pkg.setup import with_setup_options
                changed, info = with_setup_options(obj, obj.get_val(), **setup_options(args))
                obj.set_val(changed)
                identity.update(info)
            if args.command == 'add-srb' and args.imsi is not None:
                from generator_pkg.identity import with_imsi
                changed, info = with_imsi(obj, obj.get_val(), args.imsi)
                obj.set_val(changed)
                identity.update(info)
            if args.command == 'add-srb':
                options = rnti_options(args)
                transaction = options.pop('transaction_id', None)
                if options:
                    from generator_pkg.identity import with_rntis
                    changed, info = with_rntis(obj, obj.get_val(), **options)
                    obj.set_val(changed)
                    identity.update(info)
                if transaction is not None:
                    from generator_pkg.identity import with_transaction_id
                    changed, info = with_transaction_id(obj, obj.get_val(), transaction)
                    obj.set_val(changed)
                    identity.update(info)
            text = f'message {module}.{typename} ::= {obj.to_asn1()}\n'
            _, result = encode_value(text, engine='compare')
            result.update(identity)
            args.output.write_text(text, encoding='utf-8')
            print(json.dumps(result))
    except Exception as error:
        parser.exit(2, f'Error: {error}\n')


def _pdu_arguments(parser):
    parser.add_argument('--input-format', choices=['auto', 'asn1', 'binary', 'hex'], default='auto')
    parser.add_argument('--bits', type=int, help='Meaningful input bits; checked against the decoded value')
    parser.add_argument('--engine', choices=['pycrate', 'asn1c', 'compare'], default='compare')
    parser.add_argument('--format', choices=['all', 'raw', *FORMATS], default='all')
    parser.add_argument('-o', '--output', type=Path, help='Write raw UPER bytes')
    parser.add_argument('--out-dir', type=Path, help='Write the ASN.1 value, binary, hex, C/Python arrays and metadata')
    parser.add_argument('--name', default='message')


if __name__ == '__main__':
    arguments = sys.argv[1:]
    command = WRAPPER_COMMANDS.get(wrapper_name())
    if getattr(sys, 'frozen', False) and command and arguments != ['--version'] and arguments[:1] != [command]:
        arguments = [command, *arguments]
    main(arguments)
