# UMTS RRC Codec

Encode and decode UMTS RRC messages between ASN.1 value notation and UPER.

## Run on Linux

The project includes the R19 ASN.1 schema and matching C codec sources. From the project root, build both encoders and run the sample.

```sh
bash scripts/build_linux.sh
python3 src/generator.py encode docs/examples/transport-blocks.asn1 --engine compare --format hex
```

Both encoders should produce `fdc0`. See the [Linux build guide](docs/build.md#build-and-test-on-linux) for prerequisites and tests.

## Install on Windows x64

From the folder containing `umts-rrc-codec-windows-x64.zip`, run in PowerShell. See the [build guide](docs/build.md#build-and-verify-the-portable-release) to create the ZIP.

```powershell
Expand-Archive .\umts-rrc-codec-windows-x64.zip .\umts-rrc-codec
Set-Location .\umts-rrc-codec\generator
.\generator.exe --help
```

[Usage](docs/usage.md) · [Build and testing](docs/build.md) · [Python API](docs/api.md)

For Release 11 FDD, [choose a downlink signalling-bearer configuration](generator/hspa-examples/r11/downlink/README.md) and encode it with the CCCH wrapper.
