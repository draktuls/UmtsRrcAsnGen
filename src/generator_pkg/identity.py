"""Set initial UE identities and explicitly selected RNTI fields."""
import copy
import re

RNTI_WIDTHS = {'srnc_identity': 12, 's_rnti': 20, 'u_rnti': 32,
               'c_rnti': 16, 'address_u_rnti': 32}


def add_rnti_arguments(parser):
    parser.add_argument('--srnc-identity', '--srnc-id', dest='srnc_identity',
                        help='12-bit SRNC identity in new-U-RNTI, decimal or 0x hex')
    parser.add_argument('--s-rnti', help='20-bit S-RNTI in new-U-RNTI, decimal or 0x hex')
    parser.add_argument('--u-rnti', help='Complete new 32-bit U-RNTI; alternative to SRNC/S-RNTI components')
    parser.add_argument('--c-rnti', help='16-bit new-c-RNTI, decimal or 0x hex; adds the optional IE when needed')
    parser.add_argument('--address-u-rnti', help='Current 32-bit addressing u-RNTI; separate from newly assigned U-RNTI')
    parser.add_argument('--transaction-id', '--rrc-transaction-id', dest='transaction_id',
                        help='RRC transaction identifier 0..3; use the ID allocated for this transaction')


def rnti_options(args):
    return {key: getattr(args, key) for key in (*RNTI_WIDTHS, 'transaction_id') if getattr(args, key, None) is not None}


def with_transaction_id(obj, value, transaction_id):
    identifier = unsigned_identifier(transaction_id, 2, '--transaction-id')
    changed = copy.deepcopy(value)
    paths = []

    def visit(node, item, path):
        if node.TYPE in ('SEQUENCE', 'SET'):
            for name, child in node._cont.items():
                called = child._typeref.called if child._typeref is not None else None
                if name == 'rrc-TransactionIdentifier' and called == ('InformationElements', 'RRC-TransactionIdentifier'):
                    item[name] = identifier
                    paths.append(path + '.' + name)
            for name in list(item):
                visit(node._cont[name], item[name], path + '.' + name)
        elif node.TYPE == 'CHOICE':
            visit(node._cont[item[0]], item[1], path + ':' + item[0])
        elif node.TYPE in ('SEQUENCE OF', 'SET OF'):
            for i, child in enumerate(item):
                visit(node._cont, child, f'{path}[{i}]')

    visit(obj, changed, obj._name)
    if not paths:
        raise ValueError(f'--transaction-id cannot be applied: no rrc-TransactionIdentifier in {obj._name}')
    if len(paths) > 1:
        raise ValueError('--transaction-id is ambiguous: multiple transaction identifiers in the selected message')
    return changed, {'transaction_id': identifier, 'transaction_id_fields': paths,
                     'transaction_id_overridden': True}


def unsigned_identifier(value, bits, label):
    error = f'{label} must be a {bits}-bit unsigned value, 0..{(1 << bits) - 1} (decimal or 0x hex)'
    if isinstance(value, str):
        if re.fullmatch(r'[0-9]+', value):
            value = int(value, 10)
        elif re.fullmatch(r'0[xX][0-9a-fA-F]+', value):
            value = int(value, 16)
        else:
            raise ValueError(error)
    if type(value) is not int or not 0 <= value < (1 << bits):
        raise ValueError(error)
    return value


def normalize_rntis(**options):
    result = {}
    for key, value in options.items():
        if key not in RNTI_WIDTHS:
            raise ValueError(f'Unknown RNTI option: {key}')
        if value is None:
            continue
        result[key] = unsigned_identifier(value, RNTI_WIDTHS[key], '--' + key.replace('_', '-'))
    if 'u_rnti' in result and any(k in result for k in ('srnc_identity', 's_rnti')):
        raise ValueError('Use --u-rnti or --srnc-identity/--s-rnti; the combined value and components cannot be supplied together')
    return result


def with_rntis(obj, value, **options):
    """Set new allocations and current addressing IDs independently.

    Only visit the selected ASN.1 value. Optional leaf IEs may be inserted in
    existing sequences, but absent extension parents/CHOICEs are not invented.
    An addressing u-RNTI is never changed by an allocation option.
    """
    requested = normalize_rntis(**options)
    changed = copy.deepcopy(value)
    if not requested:
        return changed, {}
    srnc = requested.get('srnc_identity')
    srnti = requested.get('s_rnti')
    if 'u_rnti' in requested:
        srnc, srnti = requested['u_rnti'] >> 20, requested['u_rnti'] & 0xFFFFF
    allocate = srnc is not None or srnti is not None
    fields = {key: [] for key in requested}
    values = {}
    targets = {'new-U-RNTI': [], 'new-c-RNTI': [], 'u-RNTI': []}

    def record(target, path):
        targets[target].append(path)
        if len(targets[target]) > 1:
            raise ValueError(f'RNTI override is ambiguous: multiple {target} fields in the selected message')

    def visit(node, item, path):
        if node.TYPE in ('SEQUENCE', 'SET'):
            for name, field in node._cont.items():
                called = field._typeref.called if field._typeref is not None else None
                target_path = path + '.' + name
                if name == 'new-U-RNTI' and called == ('InformationElements', 'U-RNTI') and allocate:
                    record(name, target_path)
                    if name not in item and (srnc is None or srnti is None):
                        raise ValueError('Creating an absent new-U-RNTI requires both --srnc-identity and --s-rnti, or --u-rnti')
                    previous = item.get(name, {})
                    a = srnc if srnc is not None else previous['srnc-Identity'][0]
                    b = srnti if srnti is not None else previous['s-RNTI'][0]
                    item[name] = {'srnc-Identity': (a, 12), 's-RNTI': (b, 20)}
                    values.update(srnc_identity=a, s_rnti=b, u_rnti=(a << 20) | b)
                    for key, suffix in [('srnc_identity', '.srnc-Identity'), ('s_rnti', '.s-RNTI'), ('u_rnti', '')]:
                        if key in requested:
                            fields[key].append(target_path + suffix)
                elif name in ('new-c-RNTI', 'new-C-RNTI') and called == ('InformationElements', 'C-RNTI') and 'c_rnti' in requested:
                    record('new-c-RNTI', target_path)
                    item[name] = (requested['c_rnti'], 16)
                    fields['c_rnti'].append(target_path)
                    values['c_rnti'] = requested['c_rnti']
                elif name == 'u-RNTI' and called == ('InformationElements', 'U-RNTI') and 'address_u_rnti' in requested:
                    record(name, target_path)
                    current = requested['address_u_rnti']
                    item[name] = {'srnc-Identity': (current >> 20, 12), 's-RNTI': (current & 0xFFFFF, 20)}
                    fields['address_u_rnti'].append(target_path)
                    values['address_u_rnti'] = current
            for name in list(item):
                visit(node._cont[name], item[name], path + '.' + name)
        elif node.TYPE == 'CHOICE':
            visit(node._cont[item[0]], item[1], path + ':' + item[0])
        elif node.TYPE in ('SEQUENCE OF', 'SET OF'):
            for i, child in enumerate(item):
                visit(node._cont, child, f'{path}[{i}]')

    visit(obj, changed, obj._name)
    for key, paths in fields.items():
        if not paths:
            target = 'u-RNTI' if key == 'address_u_rnti' else 'new-c-RNTI' if key == 'c_rnti' else 'new-U-RNTI'
            raise ValueError(f'--{key.replace("_", "-")} cannot be applied: no {target} in the selected message; '
                             'use --address-u-rnti for an existing UE addressing identity')
    return changed, {'rnti_overrides': requested, 'rnti_values': values,
                     'rnti_fields': fields, 'rnti_overridden': True}


def validate_imsi(imsi):
    # R19's InitialUE-Identity.imsi has a six-digit ASN.1 minimum. TS 23.003
    # limits an actual IMSI to fifteen digits; keep leading zeros as text.
    if not isinstance(imsi, str) or re.fullmatch(r'[0-9]{6,15}', imsi) is None:
        raise ValueError('--imsi must contain 6..15 ASCII decimal digits, including any leading zeros')
    return imsi


def with_imsi(obj, value, imsi):
    """Return a changed copy and the paths of the actual selected identity IEs.

    Inspect the schema alongside the selected value so this covers r3 and
    later extension branches, as well as an enclosing CCCH message. Do not
    create missing optional fields or add IMSI to RNTI-addressed messages.
    """
    validate_imsi(imsi)
    paths = []

    def visit(node, item, path):
        called = node._typeref.called if node._typeref is not None else None
        if called == ('InformationElements', 'InitialUE-Identity') or (
                node is obj and node._name == 'InitialUE-Identity'):
            paths.append(path)
            return 'imsi', [int(digit) for digit in imsi]
        if node.TYPE in ('SEQUENCE', 'SET'):
            for name in item:
                item[name] = visit(node._cont[name], item[name], path + '.' + name)
        elif node.TYPE == 'CHOICE':
            name, child = item
            return name, visit(node._cont[name], child, path + ':' + name)
        elif node.TYPE in ('SEQUENCE OF', 'SET OF'):
            for i in range(len(item)):
                item[i] = visit(node._cont, item[i], f'{path}[{i}]')
        return item

    changed = visit(obj, copy.deepcopy(value), obj._name)
    if not paths:
        raise ValueError(f'--imsi cannot be applied: {obj._name} has no InitialUE-Identity '
                         'in its selected message; this message may use a U-RNTI instead')
    return changed, {'imsi': imsi, 'imsi_fields': paths, 'imsi_overridden': True}
