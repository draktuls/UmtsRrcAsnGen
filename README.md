# UMTS RRC Codec

Encode and decode UMTS RRC messages between ASN.1 value notation and UPER.

## Install on Windows x64

From the folder containing `umts-rrc-codec-windows-x64.zip`, run in PowerShell. See the [build guide](docs/build.md#build-and-verify-the-portable-release) to create the ZIP.

```powershell
Expand-Archive .\umts-rrc-codec-windows-x64.zip .\umts-rrc-codec
Set-Location .\umts-rrc-codec\generator
.\generator.exe --help
```

[Usage](docs/usage.md) · [Build and testing](docs/build.md) · [Python API](docs/api.md)

For Release 11 FDD, [choose a downlink signalling-bearer configuration](generator/hspa-examples/r11/downlink/README.md) and encode it with the CCCH wrapper.
