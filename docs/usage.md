# Using UMTS RRC Codec

UMTS RRC Codec encodes and decodes Radio Resource Control (RRC) messages for UMTS networks. It converts between ASN.1 value notation and binary Unaligned Packed Encoding Rules (UPER). The Windows x64 release includes two encoders, a decoder, channel wrappers and 475 editable examples. By default, `generator.exe encode` checks that PyCrate and asn1c produce identical bytes **and** meaningful bit counts before exporting a value.

## Run on Linux

Follow the [Linux source build](build.md#build-and-test-on-linux). From the project root run `python3 src/generator.py --help`. For the PowerShell examples below, start in `generator/`, use `python3 ../src/generator.py` in place of `.\generator.exe`, and write paths with forward slashes. Each channel wrapper also has a Python entry point, for example `python3 ../src/ccch_wrapper.py --help`.

## Install on Windows x64

1. Get `umts-rrc-codec-windows-x64.zip` from a [portable release build](build.md#build-and-verify-the-portable-release). The archive includes its runtime. PowerShell and a writable directory are all you need to run it.
2. Open PowerShell in the directory containing the ZIP. Extract it into a new folder and enter the included `generator` directory.

   ```powershell
   Expand-Archive -LiteralPath .\umts-rrc-codec-windows-x64.zip -DestinationPath .\umts-rrc-codec-1.7.0
   Set-Location .\umts-rrc-codec-1.7.0\generator
   .\generator.exe --version
   ```

   Expected output is `UMTS RRC Codec 1.7.0 / UMTS R19 / PyCrate 0.8.1`.

If you already have this project with its built executables, run `Set-Location .\generator` from the project root and start below. Keep the catalog, examples and schedules beside the executables. For a source-only checkout or the included `source.zip`, follow the [source build guide](build.md).

## Encode and decode your first value

Run the following commands **from the directory containing `generator.exe`**. The input declares one ASN.1 value and its type.

```powershell
'blocks NumberOfTransportBlocks ::= large : 512' | Set-Content -Encoding ascii .\blocks.asn1
.\generator.exe encode .\blocks.asn1 --out-dir .\output\blocks --format hex
Get-Content .\output\blocks\blocks.json
.\generator.exe decode .\output\blocks\blocks.bin --type NumberOfTransportBlocks
```

The encoder prints **`fdc0`**. The JSON records `"bits": 11`, `"bytes": 2`, `"padding_bits": 5` and `"match": true`. The decoder prints an ASN.1 assignment containing `large : 512`. Raw UPER carries no type name, so pass the type of the encoded value to `decode`.

| To get | Encode option |
| --- | --- |
| A binary file for another program | `-o .\blocks.uper --format raw` |
| Hex or source code on stdout | `--format hex`, `c`, `char`, `python-list` or `python-bytes` |
| All seven output files | `--out-dir .\output\blocks` writes binary, hex, two C headers, two Python forms and JSON |
| A specific C or Python variable name | `--name blocks` sets the symbol. Filenames use the input stem. |

Use `-o` for binary data in PowerShell. Include the meaningful bit count when passing a non-byte-aligned buffer to another protocol layer.

## Work with a message from the catalog

```powershell
.\generator.exe list --duplex fdd --profile normal
Copy-Item .\examples\fdd\normal\SysInfoType5.asn1 .\my-sib5.asn1
.\generator.exe validate .\my-sib5.asn1
.\generator.exe encode .\my-sib5.asn1 --name sib5 --format hex --out-dir .\output\sib5
.\generator.exe decode .\output\sib5\my-sib5.bin --type SysInfoType5 -o .\output\sib5\decoded.asn1
```

Edit your copy and repeat validation and encoding. A bare value needs `--type`. A qualified assignment such as `value InformationElements.SysInfoType5 ::= { ... }` supplies both type and module. The catalog includes FDD, TDD and mixed sets with minimal, normal and extreme profiles. Use `list --json` for machine-readable paths, or `validate --all` to compare the complete shipped catalog against its reference vectors.

## Wrap or recover a payload

These examples use the shipped normal FDD schedule and payloads.

```powershell
.\generator.exe bcch .\examples\fdd\normal\SysInfoType5.asn1 --schedule .\schedules\fdd\schedule.json --out-dir .\output\bcch
.\generator.exe bcch-reassemble .\output\bcch\messages.json -o .\output\recovered-sib5.uper

.\generator.exe ccch .\examples\fdd\normal\RRCConnectionSetup.asn1 --out-dir .\output\ccch
.\generator.exe downlink-unwrap .\output\ccch\DL-CCCH-Message.bin --channel ccch --out-dir .\output\setup

.\generator.exe dcch .\examples\tutorial\RadioBearerSetup-RB5-fdd.asn1 --out-dir .\output\dcch
.\generator.exe downlink-unwrap .\output\dcch\DL-DCCH-Message.bin --channel dcch --out-dir .\output\bearer
```

The normal SIB5 produces two BCCH messages of 246 meaningful bits each. Keep the per-message files with `messages.json` for reassembly. CCCH and DCCH produce variable-length RRC PDUs.

### High-speed channels by UE release

For a UE capped at Release 11, use the [R11 setup, traffic bearers and broadcast commands](../generator/hspa-examples/r11/README.md). The initial setup has its own R11 input file.

For a Release 14 UE, use the [Release 14 HSPA commands and bearer messages](../generator/hspa-examples/r14/README.md). Select `--rrc-release r14` to check against TS 25.331 V14.5.0.

For enhanced downlink access on CCCH, the [common HS-DSCH broadcast example](../generator/hspa-examples/README.md#broadcast-sib5-with-common-hs-dsch) includes SIB5, its matching MIB and the encoded BCCH segments.

The [FDD HSPA configuration](../generator/hspa-examples/README.md) includes an initial connection setup with uplink E-DCH and downlink HS-DSCH, a packet-switched bearer setup for UM and AM traffic, and a circuit-switched bearer setup for TM traffic. To encode the three channel PDUs from the portable directory, run

```powershell
.\generator.exe ccch .\hspa-examples\RRCConnectionSetup.asn1 --rrc-release r19 --out-dir .\output\hspa-setup
.\generator.exe dcch .\hspa-examples\RadioBearerSetup.asn1 --out-dir .\output\hspa-bearers
.\generator.exe dcch .\hspa-examples\cs-tm\RadioBearerSetup.asn1 --out-dir .\output\tm-bearer
```

### Messages after connection setup

Use `ccch` for the network's `RRCConnectionSetup`, `dcch` for subsequent network commands, and `ul-dcch` for dedicated messages from the UE. The [connected-mode examples](../generator/post-setup-examples/README.md) include editable ASN.1 and raw UPER for 16 payloads and their channel PDUs. To wrap and extract the UE's setup completion from the portable directory, run

```powershell
$example = '.\post-setup-examples\RRCConnectionSetupComplete'
.\ul_dcch_wrapper.exe "$example\RRCConnectionSetupComplete.asn1" --out-dir .\output\uplink --format hex
.\generator.exe unwrap .\output\uplink\UL-DCCH-Message.bin --channel ul-dcch -o .\output\recovered-complete.uper --format raw
```

Use `add-srb` to edit signalling bearers in a setup recipe and `data-bearer` to create a RadioBearerSetup value. Run `.\generator.exe <command> --help` for options. The [full command guide](../generator/README.md) includes worked bearer examples, identity and transaction overrides, raw and hex input, output formats and error diagnosis.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| PowerShell cannot find the executable | Run `Get-ChildItem .\generator.exe` to check your directory. Use `.\generator.exe` or invoke a quoted absolute path with `&`. |
| `list` cannot open `catalog.json` | Extract the entire release into a fresh folder and launch the executable there. |
| A bare value needs a type, or a name is ambiguous | Supply `--type` and, if needed, `--module`. The input file should contain one message value. |
| A type is absent from the C catalog | Use `--engine pycrate` for a concrete R19 type outside the native bridge. |
| Decode reports trailing data or padding | Supply the exact binary file and its outermost type. Unwrap or reassemble first if you want the inner payload. |
| An edited block no longer fits its schedule | Check its segment count against the matching schedule. See the [BCCH guide](../generator/docs/BCCH.txt). |

The [portable user guide](../generator/README.md) covers day-to-day operation. For protocol-specific details, see [scheduling](../generator/docs/SCHEDULING.txt), [downlink](../generator/docs/DOWNLINK.txt), [Release 3 setup](../generator/docs/R3-SETUP.txt) and [transport mapping](../generator/docs/TRANSPORT.txt).
