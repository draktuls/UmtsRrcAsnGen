"""Encode the connection setup and connected-mode RRC example payloads."""
import json

from asn1_value import ROOT, encode_value, resolve_type
from generator_pkg.bridge import Bridge
from generator_pkg.downlink import CONTAINERS, wrap_payload
from rrc_r3_ref import R3Ref_Class_definitions


FOLDER = ROOT / 'generator/post-setup-examples'
MESSAGES = {
    'RRCConnectionSetup': 'ccch',
    'RRCConnectionSetupComplete': 'ul-dcch',
    'InitialDirectTransfer': 'ul-dcch',
    'DownlinkDirectTransfer': 'dcch',
    'UplinkDirectTransfer': 'ul-dcch',
    'SecurityModeCommand': 'dcch',
    'SecurityModeComplete': 'ul-dcch',
    'SecurityModeFailure': 'ul-dcch',
    'UECapabilityEnquiry': 'dcch',
    'UECapabilityInformation': 'ul-dcch',
    'RadioBearerSetup': 'dcch',
    'RadioBearerSetupComplete': 'ul-dcch',
    'RadioBearerSetupFailure': 'ul-dcch',
    'MeasurementControl': 'dcch',
    'MeasurementReport': 'ul-dcch',
    'RRCConnectionReleaseComplete': 'ul-dcch',
}

# Fixed test data for the outer integrityCheckInfo field on protected examples.
TEST_MACS = {'SecurityModeCommand': bytes.fromhex('11223344'),
             'SecurityModeComplete': bytes.fromhex('55667788')}


def main():
    reference = Bridge(fixed=True)
    rows = []
    for name, channel in MESSAGES.items():
        folder = FOLDER / name
        source = (folder / (name + '.asn1')).read_text(encoding='utf-8')
        payload, meta = encode_value(source, name, engine='compare')
        mac = TEST_MACS.get(name)
        pdu, info, text = wrap_payload(payload, name, channel, meta['bits'],
                                       integrity_mac=mac, integrity_sequence=0 if mac else None)
        container = CONTAINERS[channel]
        der, consumed = reference.decode(container, pdu)
        _, outer = resolve_type(container)
        outer.from_ber(der)
        if consumed != info['bits'] or outer.to_uper() != pdu:
            raise ValueError(f'{name}: native PDU decode disagrees with the encoded value')
        r3_outer = getattr(R3Ref_Class_definitions, container.replace('-', '_'))
        r3_outer.reset_val()
        r3_outer.from_uper(pdu)
        if (r3_outer.get_val()['message'][0] != info['message_choice'] or
                r3_outer.to_uper() != pdu or r3_outer._to_per_ws().get_bl() != info['bits']):
            raise ValueError(f'{name}: Release-1999 PDU round trip failed')
        (folder / (name + '.uper')).write_bytes(payload)
        (folder / (container + '.asn1')).write_text(text, encoding='utf-8')
        (folder / (container + '.uper')).write_bytes(pdu)
        rows.append({'type': name, 'channel': info['channel'], 'choice': info['message_choice'],
                     'payload_asn1': f'{name}/{name}.asn1', 'payload_uper': f'{name}/{name}.uper',
                     'payload_bits': meta['bits'], 'payload_hex': payload.hex(),
                     'pdu_asn1': f'{name}/{container}.asn1', 'pdu_uper': f'{name}/{container}.uper',
                     'pdu_bits': info['bits'], 'pdu_hex': pdu.hex(),
                     'test_integrity_mac': mac.hex() if mac else None})
    (FOLDER / 'index.json').write_text(json.dumps(rows, indent=2) + '\n', encoding='utf-8')
    print(f'PASS: {len(rows)} message examples, two encoders, native and R99 PDU decode, exact extraction')


if __name__ == '__main__':
    main()
