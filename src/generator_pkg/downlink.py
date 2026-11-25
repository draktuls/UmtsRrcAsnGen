"""R19 CCCH and dedicated-channel PDU wrapping and exact extraction."""
import copy
from pathlib import Path

from asn1_value import decode_value, encode_value, parse_value, resolve_type
from generator_pkg.bcch import load_block
from generator_pkg.formats import render, write_outputs

CONTAINERS = {'ccch': 'DL-CCCH-Message', 'dcch': 'DL-DCCH-Message',
              'ul-dcch': 'UL-DCCH-Message'}


def message_types(channel):
    """Map concrete payload types to CHOICE labels from the supplied schema."""
    if channel not in CONTAINERS:
        raise ValueError(f'Unknown channel {channel!r}. Choose from {", ".join(CONTAINERS)}')
    _, obj = resolve_type(CONTAINERS[channel])
    return {child._typeref.called[1]: label
            for label, child in obj._cont['message']._cont.items()
            if child._typeref is not None and child.TYPE != 'NULL' and label != 'dummy'}


def assignment(type_name, value):
    module, obj = resolve_type(type_name)
    obj.set_val(copy.deepcopy(value))
    return f'message {module}.{type_name} ::= {obj.to_asn1()}\n'


def wrap_payload(data, type_name, channel, bits=None, engine='compare',
                 integrity_mac=None, integrity_sequence=None, imsi=None, transaction_id=None,
                 rrc_release=None, dpch_offset_chips=None, cell_identity=None, **rntis):
    from generator_pkg.identity import normalize_rntis
    rntis = normalize_rntis(**rntis)
    override = (imsi is not None or bool(rntis) or any(v is not None for v in
                (transaction_id, rrc_release, dpch_offset_chips, cell_identity)))
    if imsi is not None:
        from generator_pkg.identity import validate_imsi
        validate_imsi(imsi)
        if channel != 'ccch':
            raise ValueError('--imsi is supported by the CCCH wrapper; DCCH payloads do not use this override')
    choices = message_types(channel)
    if type_name not in choices:
        raise ValueError(f'{type_name} is not a payload of {CONTAINERS[channel]}; '
                         f'accepted types: {", ".join(choices)}')
    # Decode the basic production and discard only its outer octet padding.
    # Concatenating the original bytes would insert padding into the PDU.
    payload_text = decode_value(data, type_name)
    encoded, payload_result = encode_value(payload_text, engine=engine, _setup_validation=False,
                                           _transport_validation=False)
    if encoded != data or (bits is not None and bits != payload_result['bits']):
        raise ValueError('Source bytes/meaningful bit count do not match the decoded R19 payload')
    source_identity = {}
    if override:
        source_identity = {'source_payload_bits': payload_result['bits'], 'source_payload_hex': data.hex()}
        data, payload_result = encode_value(payload_text, engine=engine, imsi=imsi,
                                            transaction_id=transaction_id, rrc_release=rrc_release,
                                            dpch_offset_chips=dpch_offset_chips, cell_identity=cell_identity, **rntis)
        payload_text = decode_value(data, type_name)
    _, payload = parse_value(payload_text)
    value = {'message': (choices[type_name], copy.deepcopy(payload.get_val()))}
    if (integrity_mac is None) != (integrity_sequence is None):
        raise ValueError('--integrity-mac and --integrity-sequence must be supplied together')
    if integrity_mac is not None:
        if not isinstance(integrity_mac, bytes) or len(integrity_mac) != 4:
            raise ValueError('Integrity MAC must be exactly four bytes (eight hex digits)')
        if not isinstance(integrity_sequence, int) or not 0 <= integrity_sequence <= 15:
            raise ValueError('Integrity message sequence number must be 0..15')
        value['integrityCheckInfo'] = {
            'messageAuthenticationCode': (int.from_bytes(integrity_mac, 'big'), 32),
            'rrc-MessageSequenceNumber': integrity_sequence}
    container = CONTAINERS[channel]
    text = assignment(container, value)
    wrapped, result = encode_value(text, engine=engine, rrc_release=rrc_release)
    result.update(channel=container.removesuffix('-Message'), message_choice=choices[type_name],
                  payload_type=type_name, payload_bits=payload_result['bits'],
                  payload_bytes=len(data), payload_hex=data.hex(),
                  integrity_present=integrity_mac is not None,
                  integrity_mac_computed=False)
    if override:
        result.update(source_identity)
        for key in ('imsi', 'imsi_fields', 'imsi_overridden', 'rnti_overrides', 'rnti_values',
                    'rnti_fields', 'rnti_overridden', 'transaction_id', 'transaction_id_fields', 'transaction_id_overridden',
                    'rrc_release', 'rrc_release_converted', 'dpch_offset_chips', 'default_dpch_offset_ie',
                    'first_rl_frame_offset_ie', 'cell_identity'):
            if key in payload_result:
                result[key] = payload_result[key]
    if integrity_mac is not None:
        result.update(integrity_mac=integrity_mac.hex(), integrity_sequence=integrity_sequence)
    extracted, check, _ = unwrap_payload(wrapped, channel, engine=engine)
    if extracted != data or check['bits'] != payload_result['bits']:
        raise ValueError(f'{container} wrapper changed its payload')
    result['payload_round_trip'] = True
    return wrapped, result, text


def wrap_file(path, channel, type_name=None, input_format='auto', bits=None,
              engine='compare', integrity_mac=None, integrity_sequence=None, imsi=None, transaction_id=None,
              rrc_release=None, dpch_offset_chips=None, cell_identity=None, **rntis):
    data, source_bits, type_name, validation = load_block(path, type_name, input_format, bits, engine,
                                                        setup_validation=False, transport_validation=False)
    wrapped, result, text = wrap_payload(data, type_name, channel, source_bits, engine,
                                         integrity_mac, integrity_sequence, imsi, transaction_id,
                                         rrc_release, dpch_offset_chips, cell_identity, **rntis)
    result.update(input=str(path), source_loading=validation,
                  source_validation='canonical R19 payload decoded; bytes and meaningful length verified')
    return wrapped, result, text


def unwrap_payload(data, channel, bits=None, engine='compare'):
    choices = message_types(channel)
    container = CONTAINERS[channel]
    text = decode_value(data, container)
    _, outer = parse_value(text)
    value = copy.deepcopy(outer.get_val())
    label, payload = value['message']
    type_name = next((name for name, branch in choices.items() if label == branch), None)
    if type_name is None:
        raise ValueError(f'{container} choice {label} is reserved; it has no payload')
    _, outer_result = encode_value(text, engine=engine, _setup_validation=False, _transport_validation=False)
    if bits is not None and bits != outer_result['bits']:
        raise ValueError(f'Meaningful bit count does not match the decoded {container} PDU')
    payload_text = assignment(type_name, payload)
    extracted, result = encode_value(payload_text, engine=engine, _setup_validation=False, _transport_validation=False)
    result.update(extracted_from=container, container_bits=outer_result['bits'],
                  channel=container.removesuffix('-Message'), message_choice=label,
                  integrity_present='integrityCheckInfo' in value)
    if 'integrityCheckInfo' in value:
        info = value['integrityCheckInfo']
        result.update(integrity_mac=f'{info["messageAuthenticationCode"][0]:08x}',
                      integrity_sequence=info['rrc-MessageSequenceNumber'],
                      integrity_mac_verified=False)
    return extracted, result, payload_text


def unwrap_file(path, channel, input_format='auto', bits=None, engine='compare'):
    data, source_bits, _, _ = load_block(path, CONTAINERS[channel], input_format, bits, engine,
                                        setup_validation=False, transport_validation=False)
    return unwrap_payload(data, channel, source_bits, engine)


def write_downlink(folder, data, result, text, name='message', source=None):
    """All representations describe a single PDU, with meaningful bit metadata."""
    folder = Path(folder)
    stem = result['type']
    suffixes = ('.asn1', '.bin', '.hex', '.uint8.h', '.uchar.h', '.list.py', '.bytes.py', '.json')
    if source is not None and Path(source).resolve() in {
            (folder / (stem + suffix)).resolve() for suffix in suffixes}:
        raise ValueError('The output directory would overwrite the input; choose another directory')
    # Validate all output options before creating any files.
    render(data, result['bits'], name)
    write_outputs(folder, stem, data, result, name)
    (folder / (stem + '.asn1')).write_text(text, encoding='utf-8')
