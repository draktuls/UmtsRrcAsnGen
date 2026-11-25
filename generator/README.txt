UMTS RRC Codec 1.7.0 - UMTS R19 ASN.1 message workbench

1.7 fixes both setup and SIB5 logical-channel/TFS combinations. See
docs\TRANSPORT.txt and docs\TRANSPORT-AUDIT.json. Invalid combinations are
rejected in encoding and wrapping, including raw/hex SIB5 BCCH inputs.
Use the regenerated FDD MIB/SIB5 bundle with value tags advanced to 2.

START HERE: README.md is the step-by-step usage guide. Its commands are ready
to copy into PowerShell, including the required .\ prefix for executables.
It covers every command, output format, wrapper, channel recipe and rebuild.

Start here

For connection setup and connected-mode messages, see post-setup-examples/README.md.
Use ul_dcch_wrapper.exe or generator.exe ul-dcch for uplink dedicated control.
Use generator.exe unwrap --channel ul-dcch to recover its payload.

generator.exe is a self-contained Windows x64 executable. It includes Python,
PyCrate, the compiled R19 schema and the asn1c reference codec. Installing Python
or setting PATH is not required to run the delivered executable.

    .\generator.exe --help
    .\generator.exe list --duplex fdd --profile normal
    .\generator.exe encode examples\fdd\normal\SysInfoType5.asn1 --out-dir output
    .\generator.exe encode examples\tdd\normal\RRCConnectionSetup.asn1 --format c
    .\generator.exe decode output\SysInfoType5.bin --type SysInfoType5 -o decoded.asn1
    .\generator.exe validate --all
    .\bcch_wrapper.exe examples\fdd\normal\SysInfoType5.asn1 --schedule schedules\fdd\schedule.json --out-dir output-bcch
    .\ccch_wrapper.exe examples\fdd\normal\RRCConnectionSetup.asn1 --out-dir output-ccch
    .\dcch_wrapper.exe examples\tutorial\RadioBearerSetup-RB5-fdd.asn1 --out-dir output-dcch

Run these commands from this product directory, or use absolute paths.
bcch_wrapper.exe is the dedicated information-block -> BCCH parent program.
generator.exe bcch provides the same function. See docs\BCCH.txt for inputs,
segmentation, per-message/combined arrays, SFNs and reassembly. bcch-examples
contains 80 scheduled information blocks wrapped into 91 ready-made buffers.
ccch_wrapper.exe / dcch_wrapper.exe wrap downlink payloads in DL-CCCH-Message /
DL-DCCH-Message. generator.exe ccch / dcch provides the same functions. Both
accept ASN.1 or raw UPER, export every buffer format, and recover the exact
inner payload with generator.exe downlink-unwrap. See docs\DOWNLINK.txt for
examples, all 36 active message choices, integrity fields and transport context.
The encoding command defaults to comparing both UPER encoders before output.
--engine pycrate / asn1c / compare selects the encoder. PyCrate parses the value
notation in all three modes; asn1c independently serializes the parsed value.
The C codec catalog includes all shipped message examples. Other R19 types can
be encoded with --engine pycrate.

Output representations

--format all prints every text representation plus the meaningful UPER bit
length. --out-dir writes all seven files below from exactly the same buffer:
    .bin       Raw bytes, suitable for binary input elsewhere
    .hex       Contiguous hexadecimal buffer
    .uint8.h   C uint8_t array, length and meaningful bit count
    .uchar.h   C unsigned char array, length and meaningful bit count
    .list.py   Python list of byte-valued integers
    .bytes.py  Python b"\x00..." byte string
    .json      Type, bit/byte lengths, padding and encoder-comparison result

Select one text representation with --format hex / c / char / python-list /
python-bytes. --name my_buffer changes its variable name. -o raw.bin writes
binary output without requiring an output directory. --format raw emits binary
on stdout only when neither -o nor --out-dir is provided. Raw UPER is octet
padded; the metadata preserves its meaningful bit count. The char array uses
unsigned char and no extra NUL terminator, preserving bytes above 0x7F.

Examples

examples\fdd\{minimal,normal,extreme}
examples\tdd\{minimal,normal,extreme}
examples\mixed\{minimal,normal,extreme}

Every set covers all 41 SIB payload types defined by the supplied R19 schema,
plus the three scheduling-block types, MIB, RRCConnectionSetup and its DL-CCCH
wrapper. .asn1 files are editable; matching .uper files are reference outputs.
catalog.json records expected bytes, meaningful lengths, hashes and provenance.

Minimal: mandatory fields, smallest ASN.1 values and list lengths. Connection
setup uses a complete explicit channel recipe rather than empty optional RLC
configurations. FDD channel coding uses convolutional coding, since noCoding
is a TDD-only alternative in the supplied standard.

Normal: readable representative values. Most uncommon assistance/measurement
IEs use constrained middle values, not values captured from an operator. SIB5
FDD and the connection/channel examples have authored recipes. The normal MIB
and scheduling blocks use the concrete all-blocks acquisition plan.

Extreme: populate optional fields within selected CHOICE branches and extension
paths, combining low/middle/high scalar values. Variable lists have at most
eight entries; fixed-size vectors or mandatory minimum lengths retain the length
required by the schema. RRCConnectionSetup uses a conservative R3 plan with
four SRBs and four UL/DL DCHs, without later extensions or arbitrary optional
features; its sixteen TFC combinations are required by four two-format channels.
This is not a maximum-size encoding. Obsolete/reserved optional fields and opaque
later-release containers are omitted rather than filled with invented content.
Compressed per-example coverage audits identify selections, omissions and caps.

FDD and TDD are exclusive alternatives in serving-mode CHOICE fields. The mixed
set therefore contains shared values where bytes are mode-independent and paired
*-fdd / *-tdd values otherwise. No file pretends to select both alternatives at
once. TDD here means the TDD family of ASN.1 alternatives; feature-specific
stress fields can involve 3.84, 1.28 or 7.68 Mcps structures. They are not a
single interoperable multi-rate cell configuration.

SIB8, SIB9 and SIB10 are retained legacy ASN.1 payload types, while their current
scheduling alternatives are dummy fields that must not be sent. FDD copies of
TDD-only SIB5bis/SIB14/SIB17 are explicitly marked not applicable. These files
are codec references, not claims of valid serving-FDD provisioning.

MIB and time of reception

schedules\fdd and schedules\tdd contain a concrete MasterInformationBlock,
SB1/SB2 (and TDD SB3), plus schedule.csv and schedule.json. They advertise every
active, applicable normal SIB in the catalog without placing more than eight
entries in an individual reference list. Legacy SIB8/9/10 are excluded. The FDD
plan also excludes TDD-only SIB5bis/SIB14/SIB17.

The fields you were looking for are scheduling information, SIB repetition
period, segment count, SIB position and subsequent segment offsets. A radio
frame is 10 ms: SFN mod SIB_REP = SIB_POS(i). The CSV gives BCH number, every
segment's SFN, first receive time and earliest completion time. MIB repeats every
8 frames. The deliberately spacious catalog cycle is 1024 frames (10.24 seconds).
TDD SB3 is on the second BCH at its specified position; see docs\SCHEDULING.txt.

Scope of validation

The shipped examples were parsed, range/size/completeness checked, encoded by
both projects and round-tripped. The catalog schedule checks payload sizes,
segment counts and occupied SFNs. LC/TFS procedure rules are checked as described
in TRANSPORT.txt. These checks do not cover all cross-IE conditions, equipment capabilities, cell services
or RF resource budgets. In particular the populated stress examples are codec
inputs rather than ready-to-transmit cell configurations. FDD/TDD-only fields,
conditional features, mutually exclusive services and older release branches
still need cell-specific choices before deployment.

Channel editing and arbitrary data RLC bearers

Read docs\CHANNELS.txt. RRCConnectionSetup establishes SRBs; it is not the
procedure for adding an arbitrary application data bearer. The product includes
add-srb and data-bearer commands and separate RadioBearerSetup examples.

Set the subscriber IMSI

    .\ccch_wrapper.exe examples\fdd\normal\RRCConnectionSetup.asn1 --imsi 001010123456789 --out-dir output-ccch-imsi
    .\generator.exe encode examples\fdd\normal\RRCConnectionSetup.asn1 --imsi 001010123456789 --out-dir output-setup-imsi

--imsi takes 6..15 ASCII decimal digits, including leading zeros. It sets the
selected InitialUE-Identity to imsi and leaves the source file intact. It also
works with encode on an ASN.1 DL-CCCH-Message and with add-srb. Raw/hex payload
inputs to the CCCH wrapper are supported. New bit lengths are recalculated.
Messages that use U-RNTI instead of InitialUE-Identity reject this override.
Match the initial identity used by the UE in its RRCConnectionRequest. See
README.md and docs\DOWNLINK.txt for details and metadata fields.

Set SRNC, RNTIs and transaction ID

    .\ccch_wrapper.exe examples\fdd\normal\RRCConnectionSetup.asn1 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --out-dir output-ccch-ids

Use the C-RNTI actually allocated to the UE. SRNC=1/S-RNTI=1 gives U-RNTI
0x00100001. The normal template already has those SRNC/S-RNTI values, but uses
C-RNTI 1 and transaction ID 0. All identity flags can be combined with
--imsi and used with encode/add-srb. See docs\RNTI.txt and README.md for full
ranges, combined --u-rnti, separate --address-u-rnti, and rejection diagnostics.

RRC setup release selection

For a Release 11 UE, use --rrc-release r11 and the setup and bearer inputs
under hspa-examples\r11. That directory's README.md includes the commands.

    .\ccch_wrapper.exe examples\fdd\normal\RRCConnectionSetup.asn1 --rrc-release r3 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --dpch-offset-chips 0 --out-dir output-r3

The default R3 profile checks each setup against the original R99 schema.
Use --rrc-release r14 with the inputs in hspa-examples\r14\README.md for
Release 14 HSPA. That guide also covers the shared connection setup and SIB5.
Use --rrc-release r19 for the Release 19 FDD HSPA configuration. See
hspa-examples\README.md for all three messages and commands. For R3, see docs\R3-SETUP.txt,
docs\R3-AUDIT.json and docs\R3-FIELDS.csv for the full audit. Basic R3 DRX
is retained; the R7 getter log messages alone do not show R7 fields on the wire.

Rebuilding

The source archive and its scripts/build_generator.ps1 recreate the executable/catalog.
64-bit Python 3.13, Visual Studio 2022 C++, LLVM clang-cl, Ninja and CMake are
build requirements. The installed executable has none of those requirements.
Schema/compiler hashes are in catalog.json. See docs\VALIDATION.json for the
executed release checks, source.zip for code, and licenses for dependency terms.
After extracting source.zip, a self-contained source rebuild can use:
    .\scripts\build_generator.ps1
The vendored input bundle is verified before use. The source build uses Python's
-S mode for packaging so unrelated system site packages do not affect PyInstaller.
