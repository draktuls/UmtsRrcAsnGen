# UMTS RRC Codec 1.7.0

Version 1.7 fixes **both RRCConnectionSetup and SIB5 LC/TFS configurations** and adds procedure-level validation. Setup RB mappings now use `rlc-SizeList configured`; DCH TFSs retain `logicalChannelList allSizes`. SIB5/6 RACH TFSs use `configured`, while FACH/PCH TFSs retain `allSizes`. See [the mapping guide](docs/TRANSPORT.txt) and [validation evidence](docs/TRANSPORT-AUDIT.json). The normal FDD SIB5 and parent MIB value tags advance to `2`; use the matching regenerated broadcast bundle.

Encode UMTS R19 ASN.1 message values into UPER bytes, compare PyCrate with asn1c, and build BCCH, downlink CCCH and downlink DCCH containers.

## Start here

[Release 11 FDD downlink setup profiles](hspa-examples/r11/downlink/README.md) cover FACH, DCH and HS-DSCH with per-SRB mappings and an encoding example.

Extract the Windows or Linux portable ZIP and open a shell in the included `generator/` directory. If you built from source, use the checkout's `generator/` directory. Both releases include their runtime and can run without a Python installation or PATH changes. Keep the examples and catalog beside the executables.

Every command in this guide runs from that directory in PowerShell or a Linux shell. Windows filenames have an `.exe` suffix, which PowerShell resolves when you run `./generator` or `./ccch_wrapper`. Use quotation marks around paths containing spaces.

```text
./generator --help
./generator --version
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 --out-dir ./output/sib5 --name sib5
```

Open `output/sib5`. It contains the same encoded buffer in every requested representation. The command compares both UPER encoders by default; its metadata contains `"match": true` on success. An error returns a nonzero exit code.

## Programs and files

| Program | Purpose |
| --- | --- |
| `generator` | Encode, decode, validate, list examples, edit channel recipes, wrap and unwrap messages |
| `bcch_wrapper` | One information block into one or more BCCH/BCH messages; same as `generator bcch` |
| `ccch_wrapper` | Inner downlink CCCH message into DL-CCCH-Message; same as `generator ccch` |
| `dcch_wrapper` | Inner downlink DCCH message into DL-DCCH-Message; same as `generator dcch` |
| `ul_dcch_wrapper` | Inner uplink DCCH message into UL-DCCH-Message, equivalent to `generator ul-dcch` |

| Directory or file | Contents |
| --- | --- |
| `examples/` | Editable ASN.1 message values and matching raw `.uper` reference bytes |
| `catalog.json` | Example paths, types, profiles, bit lengths, expected hex and provenance |
| `schedules/fdd`, `schedules/tdd` | MIB, scheduling blocks and `schedule.csv`/`schedule.json` acquisition plans |
| `bcch-examples/` | 80 scheduled information blocks encoded as 91 ready-made BCCH buffers |
| [Downlink bundle index](downlink-examples/index.json) | 21 ready-made CCCH/DCCH bundles for Releases 3 and 19 |
| `docs\` | Detailed guides and validation results |
| `source.zip` | Source code, build scripts, PyCrate and vendored R19 schema/codec inputs |
| [post-setup-examples/](post-setup-examples/README.md) | 16 RRC messages with editable payloads, wrapped PDUs and meaningful bit counts |
| `licenses\`, `MANIFEST.json` | Dependency licenses and release file hashes |

## Encode ASN.1 values and choose a buffer format

The input is a **message value**, not a schema definition. For example, save this as `input.asn1`:

```asn1
blocks NumberOfTransportBlocks ::= large : 512
```

```text
./generator encode ./input.asn1 --out-dir ./output/transport --name transport_blocks
```

For this value both encoders produce hex `fdc0`, with 11 meaningful bits and five final-octet padding bits. A full SIB value follows the same pattern; start by copying an included `.asn1` file and editing its fields.

A value assignment declares its type. A bare value such as `large : 512` needs `--type NumberOfTransportBlocks`. `--module` selects the ASN.1 module if a type name is ambiguous.

```text
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 --format hex
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 --format c --name sib5
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 --format char
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 --format python-list
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 --format python-bytes
./generator encode ./examples/fdd/normal/SysInfoType5.asn1 -o ./sib5.uper --format hex
```

`--format all` is the default and prints every text format. `--out-dir` creates its directory and writes all seven files using the input filename stem:

| Suffix | Representation |
| --- | --- |
| `.bin` | Raw UPER bytes |
| `.hex` | Contiguous hexadecimal buffer |
| `.uint8.h` | C `uint8_t` array, byte length and meaningful bit count |
| `.uchar.h` | C `unsigned char` array, byte length and meaningful bit count |
| `.list.py` | Python list of byte-valued integers |
| `.bytes.py` | Python `b"\x00..."` byte string |
| `.json` | Type, hex, bit/byte lengths, padding and encoder-comparison result |

The C arrays contain no extra NUL terminator. `--name sib5` names the array `sib5` and the metadata constants `sib5_len` and `sib5_bits`; the default name is `message`.

For binary files, use `-o` or `--out-dir`. `--format raw` emits bytes on stdout when neither is set; a shell's text redirection may change those bytes.

`--engine compare` requires identical output from both projects. `--engine pycrate` and `--engine asn1c` select one UPER encoder. All three modes use PyCrate to parse ASN.1 text; asn1c independently serializes the parsed value. The C codec supports the shipped examples and all active downlink payload types. Other concrete R19 types can use `--engine pycrate`.

### Use an exported buffer

After the quick-start command, include the generated C header:

```c
#include "output/sib5/SysInfoType5.uint8.h"
/* sib5[] contains the bytes; sib5_len and sib5_bits describe their length. */
```

For Python, read the binary or load the exported Python byte string:

```python
from pathlib import Path
import runpy

data = Path("output/sib5/SysInfoType5.bin").read_bytes()
exported = runpy.run_path("output/sib5/SysInfoType5.bytes.py")
assert exported["sib5"] == data
meaningful_bits = exported["sib5_bits"]
```

Preserve meaningful bit counts when passing buffers to another protocol layer. Storage bytes include zero padding in their final octet.

## Decode and validate

Raw UPER does not identify its ASN.1 type. Supply the type of the actual bytes, including the outer container if present:

```text
./generator decode ./output/sib5/SysInfoType5.bin --type SysInfoType5 -o ./output/sib5/decoded.asn1
./generator validate ./examples/fdd/normal/SysInfoType5.asn1
./generator validate --all
```

`validate --all` compares the 475 shipped catalog examples with both encoders and checks their expected bit lengths and bytes. Decoding also rejects trailing data and noncanonical final padding.

## Select FDD, TDD or mixed examples

```text
./generator list --duplex fdd --profile normal
./generator list --duplex tdd --profile minimal
./generator list --duplex mixed --profile extreme --json
```

Paths follow `examples/{fdd,tdd,mixed}/{minimal,normal,extreme}`. Each set covers all 41 SIB payload types, MIB, the three scheduling-block types, RRCConnectionSetup and its CCCH container.

- **Minimal:** mandatory fields with small values and list lengths; RRC setup retains an explicit channel configuration.
- **Normal:** readable representative values and authored channel recipes. The normal MIB/SB examples use the included all-block acquisition plans.
- **Extreme:** SIBs populate applicable optionals in selected CHOICE/extension paths, vary scalar values from low to high, and keep variable lists at up to eight entries. Setup uses a conservative R3 plan with four SRBs/DCHs; it does not enable every optional feature. Fixed/minimum-size vectors retain the required length. RRC setup has at most four SRBs/DCHs; its TFCS can require 16 combinations.

FDD and TDD are exclusive in some CHOICEs, so `mixed` contains a shared value where possible and paired `*-fdd`/`*-tdd` values otherwise. SIB8/9/10 are legacy payload types with obsolete broadcast tags. TDD-only payloads retained in the FDD catalog are marked not applicable. These are ASN.1 codec examples, not a complete interoperable cell configuration.

## SIBs, MIB and scheduling blocks into BCCH

Use a block payload as input, and a matching schedule when available:

```text
./bcch_wrapper ./examples/fdd/normal/SysInfoType5.asn1 --schedule ./schedules/fdd/schedule.json --out-dir ./output/bcch
./bcch_wrapper ./schedules/fdd/MasterInformationBlock.asn1 --schedule ./schedules/fdd/schedule.json --out-dir ./output/mib-bcch
```

The normal FDD SIB5 has 398 meaningful bits and becomes two BCCH messages. Every BCH message has **246 meaningful bits in 31 storage bytes**, with two final storage-padding bits. Each segment has its own binary, hex, C/Python, metadata and ASN.1 files. `messages.*` contains combined buffers; `messages.json` records segment order and SFNs. `source.uper` preserves the original block bytes.

Inspect a message and reassemble the original block:

```text
./generator decode ./output/bcch/bcch_000.bin --type BCCH-BCH-Message
./generator bcch-reassemble ./output/bcch/messages.json -o ./output/recovered-sib5.uper
```

For TDD, use the matching `examples/tdd` and `schedules/tdd` inputs and pass `--duplex tdd`. BCH2 uses the type `BCCH-BCH2-Message` when decoding. The wrapper selects BCH2 for SB3 or from the supplied schedule.

Raw UPER or hex can also be wrapped. Supply a type if no sibling generator metadata file supplies it:

```text
./bcch_wrapper ./examples/fdd/normal/SysInfoType5.uper --type SysInfoType5 --start-sfn 100 --out-dir ./output/bcch-raw
```

Without a schedule, `--start-sfn` creates a demonstration timeline. The schedule describes the normal examples; changes that alter segment counts require a schedule update. Some extreme examples exceed the 16-segment limit and are rejected. See [BCCH.txt](docs/BCCH.txt) for bit capacities, explicit SFNs and reassembly rules.

The `schedules` directories contain MIB/SB values and CSV/JSON tables of repetition periods, segment SFNs and receive times. One radio frame is 10 ms. See [SCHEDULING.txt](docs/SCHEDULING.txt) for interpreting those times and references.

## Downlink CCCH and DCCH

Wrap the **inner** message. The program selects the correct ASN.1 message CHOICE and removes the inner encoding's final padding before inserting it.

```text
./ccch_wrapper ./examples/fdd/normal/RRCConnectionSetup.asn1 --out-dir ./output/ccch
./dcch_wrapper ./examples/tutorial/RadioBearerSetup-RB5-fdd.asn1 --out-dir ./output/dcch
```

Outputs are named `DL-CCCH-Message.*` and `DL-DCCH-Message.*`. They include every buffer representation and the wrapped `.asn1` value. The wrappers support five active CCCH choices and 31 active DCCH choices. Wrong-channel inputs, reserved choices and already wrapped inputs are rejected.

Recover the inner message in all formats:

```text
./generator downlink-unwrap ./output/ccch/DL-CCCH-Message.bin --channel ccch --out-dir ./output/recovered-setup
./generator downlink-unwrap ./output/dcch/DL-DCCH-Message.bin --channel dcch --out-dir ./output/recovered-bearer
```

To wrap raw payload bytes, use `--type RRCConnectionSetup` or `--type RadioBearerSetup`. `.hex` input is recognized automatically; `--input-format hex` selects it explicitly. An optional `--bits` must match the decoded value.

These are variable-length RRC logical-channel PDUs. RLC segmentation, MAC headers, PHY processing and ciphering belong to the transmitting stack. `integrityCheckInfo` is absent by default. Optional integrity CLI fields serialize a caller-supplied MAC; they do not calculate or verify authentication. See [DOWNLINK.txt](docs/DOWNLINK.txt) for those fields and ready-made bundles.

### Set the UE IMSI

Pass `--imsi` to personalize the initial UE identity without editing a template:

```text
./ccch_wrapper ./examples/fdd/normal/RRCConnectionSetup.asn1 --imsi 001010123456789 --out-dir ./output/ccch-imsi
./generator encode ./examples/fdd/normal/RRCConnectionSetup.asn1 --imsi 001010123456789 --out-dir ./output/setup-imsi
./generator encode ./examples/fdd/normal/DL-CCCH-Message.asn1 --imsi 001010123456789 --out-dir ./output/existing-ccch-imsi
```

The first command produces the complete CCCH PDU; the second produces a raw RRCConnectionSetup payload. The third edits the identity inside an existing ASN.1 CCCH container. Use your subscriber's digits in place of the example value. Leading zeros are preserved; pass plain decimal digits, without a `0x` prefix, spaces or separators.

The argument accepts **6..15 ASCII decimal digits**: six is the supplied R19 ASN.1 minimum, and fifteen is the IMSI maximum in [TS 23.003, section 2](https://www.etsi.org/deliver/etsi_ts/123000_123099/123003/14.07.00_60/ts_123003v140700p.pdf). The wider ASN.1 size range remains available through hand-authored codec stress values; this CLI option validates IMSI lengths.

`--imsi` selects `initialUE-Identity imsi`, replacing a prior IMSI or another selected initial-identity alternative, such as TMSI. It applies to RRCConnectionSetup and RRCConnectionReject. For the HSPA connection setup, also select `--rrc-release r19`. JSON output records the requested `imsi` and affected `imsi_fields` paths.

The CCCH wrapper accepts the override with ASN.1, binary or hex payload input:

```text
./ccch_wrapper ./examples/fdd/normal/RRCConnectionSetup.uper --type RRCConnectionSetup --imsi 001010123456789 --out-dir ./output/ccch-raw-imsi
```

For raw inputs, `--bits` describes the original payload. Lengths are recalculated after the identity change, and both encoders compare the updated bytes. Extracting the result recovers the personalized payload. Wrapper metadata retains the original payload hex/bit count as `source_payload_hex`/`source_payload_bits` and describes the personalized payload in `payload_hex`/`payload_bits`.

Use the same initial identity that the UE used in RRCConnectionRequest. If that request used a temporary identity, keep its original identity choice when replying. Cell/URA update and CCCH release messages use U-RNTI rather than InitialUE-Identity; supplying `--imsi` for these messages is rejected. BCCH/DCCH wrappers have no `--imsi` option.

### Set SRNC, RNTIs and transaction ID

For SRNC `1`, S-RNTI `1`, transaction ID `0` and an allocated C-RNTI of `1`:

```text
./ccch_wrapper ./examples/fdd/normal/RRCConnectionSetup.asn1 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --out-dir ./output/ccch-ids
./generator encode ./examples/fdd/normal/RRCConnectionSetup.asn1 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --out-dir ./output/setup-ids
```

Combine these with `--imsi` when personalizing the initial identity too. The same flags work with `add-srb` and, where the fields exist, the DCCH wrapper. They accept decimal or `0x` hexadecimal values and reject values outside their bit widths.

| Argument | Field | Range |
| --- | --- | --- |
| `--srnc-identity` / `--srnc-id` | SRNC part of `new-U-RNTI` | 0..4095 (12 bits) |
| `--s-rnti` | S-RNTI part of `new-U-RNTI` | 0..1048575 (20 bits) |
| `--u-rnti` | Complete `new-U-RNTI`, alternative to the two components | 0..4294967295 (32 bits) |
| `--c-rnti` | `new-c-RNTI` / `new-C-RNTI`; adds an absent optional leaf IE | 0..65535 (16 bits) |
| `--address-u-rnti` | Current addressing `u-RNTI`, independently of any new allocation | 0..4294967295 (32 bits) |
| `--transaction-id` / `--rrc-transaction-id` | `rrc-TransactionIdentifier` | 0..3 |

`U-RNTI = (SRNC << 20) | S-RNTI`, so SRNC `1` and S-RNTI `1` mean U-RNTI **`0x00100001`**, not integer `1`. Use either `--u-rnti` or its components; combining them is rejected. A component used alone preserves the other existing component. Creating an absent optional `new-U-RNTI` requires both components or a complete value.

The normal setup template already contains SRNC `1` and S-RNTI `1`; its C-RNTI is now `1` and its transaction ID is `0`. OpenBTS normally allocates the same UE number for S-RNTI and C-RNTI, so check the allocated C-RNTI in the live UE context. Setting bytes does not allocate that context or transaction in the network. An unspecified UE rejection does not establish which field caused it.

JSON metadata reports `rnti_values`, `rnti_fields` and `transaction_id`. All source files remain intact. See [RNTI.txt](docs/RNTI.txt) for current/new identity distinctions, raw inputs, OpenBTS configuration checks and rejection troubleshooting.

### Setup release selection

Use `--rrc-release r11` with the [R11 FDD HSPA examples](hspa-examples/r11/README.md) for a UE capped at Release 11. The guide covers encoding, validation, decoding, and the scheduled SIB5 and MIB.

For Release 14, pass `--rrc-release r14` to `encode`, `validate`, `decode`, or a channel wrapper. The [R14 guide](hspa-examples/r14/README.md) includes connection setup, radio bearer setup and SIB5 commands. The codec checks each selected ASN.1 value and its UPER against the pinned Release 14 schema.

The default setup profile validates the original R3 structure against TS 25.331 V3.21.0. Its `rrc_release_audit` records the historical wire match. Select `--rrc-release r19` when encoding or wrapping the [FDD HSPA configuration](hspa-examples/README.md). That profile carries the authored critical extension in the V19.0.1 schema.

```text
./ccch_wrapper ./examples/fdd/normal/RRCConnectionSetup.asn1 --rrc-release r3 --imsi 001010123456789 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --dpch-offset-chips 0 --out-dir ./output/r3
```

Use your actual IMSI and allocated identities. All authored setups now default to SRNC/S-RNTI/C-RNTI `1` and transaction `0`. FDD timing is explicit. The extreme setup adds four SRBs/DCHs but omits later extensions and feature groups requiring an unprovided capability or procedure context. Its old DL rate-matching restriction was ASN.1-encodable but prohibited by the R99 UE action; it is now removed and rejected.

The basic `utran-DRX-CycleLengthCoeff` is mandatory R3 data and remains present. The logged R7 DTX/DRX getter messages alone do not show that R7 fields were received; the latest excerpt reports DPCH/RL success. A base R3 setup has no per-RL cell-id, so `--cell-identity` is rejected; check the broadcast SIB3/camped-cell context instead of inserting an R4 extension.

Read [R3-SETUP.txt](docs/R3-SETUP.txt), [the complete audit](docs/R3-AUDIT.json), and [the per-field CSV](docs/R3-FIELDS.csv) for presence rules, exact wire checks and limitations. Local checks do not establish live UE/RF interoperability.

## Add an RLC bearer or signalling channel

Add SRB4 to an existing r3 setup, then wrap it in CCCH:

```text
./generator add-srb ./examples/fdd/normal/RRCConnectionSetup.asn1 --id 4 --transport 1 --mode am -o ./setup-four-srbs.asn1
./ccch_wrapper ./setup-four-srbs.asn1 --out-dir ./output/setup-four-srbs
```

Add `--imsi 001010123456789` to `add-srb` to also set the identity in its output ASN.1 setup recipe.

For application data after connection establishment, generate RadioBearerSetup and wrap it in DCCH:

```text
./generator data-bearer --id 5 --logical-id 5 --transport 1 --mode am -o ./rb5.asn1
./dcch_wrapper ./rb5.asn1 --out-dir ./output/rb5
```

Choose `--mode um` or `--mode tm` for other data RLC modes; use `--duplex tdd` for TDD recipes. Helpers reuse an existing DCH. Bearer IDs, logical-channel IDs and transport IDs are separate namespaces. A new physical/transport allocation needs additional configuration. See [CHANNELS.txt](docs/CHANNELS.txt) for the complete RLC/MAC/transport/PHY editing tutorial.

## Help and common errors

```text
./generator encode --help
./bcch_wrapper --help
./ccch_wrapper --help
./dcch_wrapper --help
./generator downlink-unwrap --help
```

| Symptom | What to check |
| --- | --- |
| Executable is not recognized | Open a shell in the extracted `generator/` directory and run `./generator`. |
| Bare value needs a type | Add `--type`, or include a typed ASN.1 value assignment. |
| Unknown or unsupported C codec type | Check the ASN.1 type name. For another concrete R19 type, choose `--engine pycrate`. |
| Wrong-channel payload | Use BCCH for information blocks, CCCH for RRCConnectionSetup, and DCCH for RadioBearerSetup. |
| Raw input will not decode | Check type, container, exact byte length and padding; supply raw UPER rather than a C array or hex text unless hex input is selected. |
| Schedule segment count changed | Recalculate the MIB/SB scheduling information for the edited payload. |
| More than 16 BCCH segments required | Reduce the information-block contents; some extreme vectors are intentionally too large for broadcast. |
| Catalog validation says an example changed | Keep editable copies outside `examples` so shipped reference files remain available. Validate the edited copy directly. |

## Source rebuild and validation records

Extract `source.zip` into a separate build directory and consult `docs/build.md` for platform prerequisites. From the extracted source root, run `python scripts/build_generator.py` on Windows or `python3 scripts/build_generator.py` on Linux.

The shared build compiles the codecs, regenerates examples, runs tests and checks the standalone executables without Python on PATH. For the Python API or native codecs, add `--codecs-only`. The extracted source includes `docs/api.md` with Python and subprocess examples.

See [VALIDATION.json](docs/VALIDATION.json), [BCCH-VALIDATION.json](docs/BCCH-VALIDATION.json) and [DOWNLINK-VALIDATION.json](docs/DOWNLINK-VALIDATION.json) for recorded checks. The last includes all 36 active downlink choices. Matching encoders and ASN.1 constraints do not establish all state-dependent presence rules or UE/PHY interoperability.
