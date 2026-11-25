"""Encode the adjacent SIB5 fixture to UPER and decode it back to ASN.1."""
from pathlib import Path

from asn1_value import decode_value, encode_value


def main():
    source = Path(__file__).with_name("sib5.asn1").read_text(encoding="utf-8")
    payload, meta = encode_value(source, type_name="SysInfoType5")
    print(f"Encoded {meta['type']}: {meta['bits']} meaningful bits in {len(payload)} bytes")
    print(payload.hex())

    # Raw UPER carries no type name. Use the type identified during encoding.
    decoded = decode_value(payload, meta["type"], module=meta["module"])
    print(decoded, end="")

    recovered, recovered_meta = encode_value(decoded)
    if recovered != payload or recovered_meta["bits"] != meta["bits"]:
        raise ValueError("Re-encoding the decoded SIB5 changed its UPER encoding")
    print("Round trip verified.")


if __name__ == "__main__":
    main()
