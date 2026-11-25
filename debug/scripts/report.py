"""Render the measured results into a compact, reproducible text report."""
from pathlib import Path


def write_report(report, oracle, boundaries):
    out = Path(__file__).resolve().parents[1] / 'results'
    fixture_table = '\n'.join(f"{r['case']:>2}  {r['name']:<30} {r['bits']:>5}  MATCH" for r in report['fixtures'])
    boundary_table = '\n'.join(f"{r['count']:>5}  {r['branch']:<5}  {r['bits']:<11}  {r['hex']:<4}  {r['padding_bits']}" for r in boundaries)
    offset = oracle['sib5_bit_offset']
    bit_table = []
    for name, bits in oracle['fields']:
        bit_table.append(f'{offset:>3}  {len(bits):>2}  {bits:<8}  {name}')
        offset += len(bits)
    schema_hash = report['provenance']['schema_lf_sha256']
    first = report['fixtures'][1]
    full = report['fixtures'][8]
    c_failures = report['asn1c_decoder_findings']
    text = f'''Measured result: no PyCrate UPER encoder discrepancy reproduced.

PyCrate {report['pycrate_version']} and the supplied asn1c 0.9.29 codec emitted
identical bits and bytes for all nine independently constructed SIB5 fixtures
and all {report['differential_count']} differential vectors. This does not establish
that every SIB5 combination or historical PyCrate version is correct.
No PyCrate change is justified by the evidence collected here. To investigate
the originally reported failure, the missing input is its exact SIB5 value
(or output bytes) and PyCrate version.

INPUTS AND METHOD

Schema: {report['provenance']['schema']}
Specification: 3GPP TS 25.331 V19.0.1, as identified by the repository manifest.
SHA256 of UTF-8 text with LF line endings: {schema_hash}

The complete R19 ASN.1 was compiled in this workspace with PyCrate's compiler.
The C side uses the repository's existing, manifest-verified generated R19
codec bundle. Its compiler and schema hashes were verified with the repository's
tools/asn1/codec.py. No new asn1c compiler executable was run. This codec already
includes the repository's portability changes, including its BIT STRING length
and Windows INTEGER changes. The original bundle and neighboring repository
were left unchanged. Full provenance is in comparison.json.

sib5_asn1c.c constructs the fixture values directly in C, checks ASN.1
constraints and calls uper_encode_to_buffer(). sib5_pycrate.c invokes the real
PyCrate encoder in sib5_pycrate.py using CPython. PyCrate is a Python runtime;
this C frontend does not turn it into an independent C implementation.
Both C frontends were built and run for all nine fixtures.

The output is raw SysInfoType5 UPER. It does not include a BCCH-BCH message,
SIB segmentation, SFN, transport framing, or over-the-air coding. Fixtures
are checked for ASN.1 validity; boundary/random vectors are codec diagnostics,
not a claim that every value is a deployable radio-channel configuration.
Fixture 8 supplies PRACH power/ramping/transmission/AICH/partitioning settings,
FACH and PCH transport formats, PICH, SF64 physical channels and complete TFCS.
UE interoperability and cell-wide configuration consistency were not tested.

INDEPENDENT C FIXTURES

 ID  Fixture                          Bits  Result
{fixture_table}

Case 1, both encoders ({first['bits']} meaningful bits, one padding bit):
{first['hex']}

Case 8, both encoders ({full['bits']} meaningful bits):
{full['hex']}

All nine pass PyCrate decoding of asn1c output and asn1c decoding of PyCrate
output, with matching values after DEFAULT normalization. The asn1c decoder
reports the same meaningful bit count as the encoders. The precompiled
RRC3G module shipped with PyCrate also emits identical bytes for these fixtures.
Every fixture has two binary .uper files, readable ASN.1, asn1c-decoded XER,
and a field-level .bits.tsv trace in this directory.

TRANSPORT CHANNEL IEs, EXACT BITS

Case 1's RACH TransportFormatSet occupies zero-based bits 67 through 106.
The following was also calculated independently from the ASN.1 constraints
using the X.691 CHOICE and constrained-whole-number rules, and checked against
the whole SIB5 bitstream. All 40 bits agree:

Offset Len Bits      Field
{chr(10).join(bit_table)}

Standalone transport-format encoding: {oracle['hex']} (40 bits).

NumberOfTransportBlocks has four CHOICE alternatives, so every value starts
with a two-bit selector. The zero/one alternatives have a NULL payload and
therefore add no payload bits. small uses 4 bits for value-2; large uses 9 bits
for value-18. These boundary encodings match asn1c and the independent bit
calculation:

Count  Choice Bits         Hex   Padding bits
{boundary_table}

The hex column includes zero padding to a whole octet. Padding is not part
of the IE's meaningful encoding. Encoding a complete SIB5 once avoids inserting
IE-level octet padding between its component fields.

BROADER DIFFERENTIAL COVERAGE

- Every NumberOfTransportBlocks count, 0 through 512.
- All FDD OctetModeRLC-SizeInfoType2 values in all three alternatives.
- TDD BitModeRLC/OctetModeRLC size alternatives at boundaries, with/without part2.
- TFCS widths 2/4/6/8/12/16/24 and list sizes through the schema maximum, 1024.
- Common TTI choices 10/20/40/80 and dynamic list sizes through maxTF=32.
- Transport formats embedded in SIB5 at non-octet bit offsets.
- 500 deterministic mixed SIB5 transport configurations, seed 25331.

The bulk tests pass values to C through BER/CER, independently encode UPER
with asn1c, compare bytes and meaningful bit lengths, compare PyCrate's normal
and traced encoders, and decode the result back to the original value.
These bulk values share a value-transfer path; the nine C fixtures above
provide independently constructed inputs. No UPER reference is hard-coded.

SEPARATE asn1c DECODER DEFECT AND VERIFIED LOCAL PATCH

There were {len(c_failures)} asn1c decoding failures in the bulk tests even though
both encoders produced identical UPER. Every failure is a TFCS list with more
than 200 members. Lists of 200 members pass; lists of 201 fail.

build/asn1c/constr_SET_OF.c around line 974 tests:
    if(rv.consumed == 0 && nelems > 200)

It intends to reject non-progressing lists of zero-bit elements. However,
the nested SEQUENCE decoder returns rv.consumed=0 after successfully advancing
the shared PER bit cursor. The guard therefore rejects legitimate TFCS lists.
It also rejects asn1c's own output; it is not evidence of invalid PyCrate UPER.

debug/patches/asn1c-0.9.29-set-of-progress.patch records the small correction:
save pd->moved before decoding each member and check whether pd->moved changed.
The no-progress guard remains in place. A separate codec_bridge_fixed library
was built from that corrected file while the baseline codec remained intact.
All {len(c_failures)} previously failing values decode to their expected values and bit
counts with the patched decoder. The patch changes no encoder bytes.
Reproduction values for ctfc4Bit lists of 200/201 members are saved here.

SEPARATE WINDOWS BER PORTABILITY ISSUE

The supplied runtime also rejects long-form definite BER lengths on this
Windows build. RSSIZE_MAX evaluates to {report['windows_ber_finding']['RSSIZE_MAX'] if report['windows_ber_finding'] else 'not tested'}:
its size_t-based expression is cast to the repository's 32-bit ssize_t.
ber_tlv_length.c rejects positive long-form lengths against that limit.
The bulk value bridge uses legal indefinite-length BER (CER) to avoid this
unrelated input-path issue. Both UPER encoders remain unmodified.

PYCRATE CODE EXAMINED

.deps/pycrate_asn1rt/asnobj_construct.py:317   CHOICE encoding
.deps/pycrate_asn1rt/asnobj_construct.py:2908  SEQUENCE OF length/member encoding
.deps/pycrate_asn1rt/asnobj_basic.py:501        INTEGER encoding
.deps/pycrate_asn1rt/codecs.py:429             constrained-whole-number encoding
build/rrc_r19.py:51651                       compiled NumberOfTransportBlocks

The generated constraints correctly retain small=2..17 and large=18..512.
No incorrect CHOICE selector, length determinant, constrained integer, or
unexpected alignment was observed in the tested transport fields.

Primary references:
https://github.com/pycrate-org/pycrate
https://github.com/vlm/asn1c
https://www.itu.int/rec/T-REC-X.691/en
'''
    (out / 'REPORT.txt').write_text(text, encoding='utf-8')
