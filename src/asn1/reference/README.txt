Historical ASN.1 references

rrc-r11.asn1 and rrc-r14.asn1 contain the five section 11 modules extracted
from the official 3GPP TS 25.331 V11.18.0 and V14.5.0 archives. Each
release's provenance JSON records the source URL and SHA-256 hashes.
prepare.py compiles both into separate namespaces for compatibility checks.

Original Release-1999 ASN.1 reference

rrc-r3.asn1 contains the five ASN.1 modules in section 11 of ETSI TS 125 331
V3.21.0 (3GPP TS 25.331 Release 1999), obtained from the official ETSI PDF.
r3-provenance.json records its URL, PDF hash, extracted ASN.1 hash and extraction
steps. No ECN encoding-definition modules are used for UPER.

prepare_r3.py verifies the extracted text and compiles it using module names
prefixed R3Ref-. This changes only module namespaces, avoiding interference
with the R19 runtime. It does not change ASN.1 field order, values or wire bits.

The RRC setup generator checks the original R99 schema and its encoded bits
alongside the R19 compatibility branch and the independent asn1c C encoder.
The field/presence audit is separate because an ASN.1 OPTIONAL component can
still be forbidden or conditionally needed by the protocol's UE actions.
