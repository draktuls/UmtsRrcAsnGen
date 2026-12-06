# UMTS RRC Codec

Encode and decode UMTS RRC messages between ASN.1 value notation and UPER.

## Run on Windows or Linux

Extract the portable ZIP for your platform and open a shell in its `generator/` directory. The executables bundle both encoders and their runtime. You can run them without installing Python.

```text
./generator --help
./generator --version
```

The same commands work in PowerShell and a Linux shell. Windows executable files have an `.exe` suffix.

[Install and use the CLI](docs/usage.md) · [Build a portable release](docs/build.md) · [Python API](docs/api.md) · [Changelog](CHANGELOG.md)

For Release 11 FDD, [choose a downlink signalling-bearer configuration](generator/hspa-examples/r11/downlink/README.md) and encode it with the CCCH wrapper.
