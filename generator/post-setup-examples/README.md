# Connection setup and connected-mode examples

Each folder contains the editable inner message, the complete channel PDU, and the raw UPER encoding of each. Choose a **wrapped PDU** to feed a channel decoder. The [machine-readable index](index.json) gives each file path, message choice, meaningful bit count and hex encoding.

These are independent codec examples. Success and failure responses illustrate alternative outcomes. The three direct transfers carry NAS messages inside their RRC payloads. The Attach Complete example assumes a separate NAS Attach Accept. The release acknowledgement is supplied on its own.

| Editable payload | Wrapped PDU | Example values |
| --- | --- | --- |
| [RRCConnectionSetup](RRCConnectionSetup/RRCConnectionSetup.asn1) | [DL-CCCH](RRCConnectionSetup/DL-CCCH-Message.uper) | FDD setup, transaction 0 |
| [RRCConnectionSetupComplete](RRCConnectionSetupComplete/RRCConnectionSetupComplete.asn1) | [UL-DCCH](RRCConnectionSetupComplete/UL-DCCH-Message.uper) | Acknowledges transaction 0 |
| [InitialDirectTransfer](InitialDirectTransfer/InitialDirectTransfer.asn1) | [UL-DCCH](InitialDirectTransfer/UL-DCCH-Message.uper) | GMM Attach Request using the setup fixture’s test IMSI |
| [DownlinkDirectTransfer](DownlinkDirectTransfer/DownlinkDirectTransfer.asn1) | [DL-DCCH](DownlinkDirectTransfer/DL-DCCH-Message.uper) | GMM Information with a UTC time-zone offset of zero |
| [UplinkDirectTransfer](UplinkDirectTransfer/UplinkDirectTransfer.asn1) | [UL-DCCH](UplinkDirectTransfer/UL-DCCH-Message.uper) | GMM Attach Complete |
| [SecurityModeCommand](SecurityModeCommand/SecurityModeCommand.asn1) | [DL-DCCH](SecurityModeCommand/DL-DCCH-Message.uper) | Starts UIA1 integrity protection, transaction 1 |
| [SecurityModeComplete](SecurityModeComplete/SecurityModeComplete.asn1) | [UL-DCCH](SecurityModeComplete/UL-DCCH-Message.uper) | Success response for transaction 1 |
| [SecurityModeFailure](SecurityModeFailure/SecurityModeFailure.asn1) | [UL-DCCH](SecurityModeFailure/UL-DCCH-Message.uper) | Alternative response, unsupported configuration |
| [UECapabilityEnquiry](UECapabilityEnquiry/UECapabilityEnquiry.asn1) | [DL-DCCH](UECapabilityEnquiry/DL-DCCH-Message.uper) | Requests an FDD capability update, transaction 2 |
| [UECapabilityInformation](UECapabilityInformation/UECapabilityInformation.asn1) | [UL-DCCH](UECapabilityInformation/UL-DCCH-Message.uper) | Reports FDD capabilities for transaction 2 |
| [RadioBearerSetup](RadioBearerSetup/RadioBearerSetup.asn1) | [DL-DCCH](RadioBearerSetup/DL-DCCH-Message.uper) | Configures RB5, transaction 0 |
| [RadioBearerSetupComplete](RadioBearerSetupComplete/RadioBearerSetupComplete.asn1) | [UL-DCCH](RadioBearerSetupComplete/UL-DCCH-Message.uper) | Success response for transaction 0 |
| [RadioBearerSetupFailure](RadioBearerSetupFailure/RadioBearerSetupFailure.asn1) | [UL-DCCH](RadioBearerSetupFailure/UL-DCCH-Message.uper) | Alternative response, unsupported configuration |
| [MeasurementControl](MeasurementControl/MeasurementControl.asn1) | [DL-DCCH](MeasurementControl/DL-DCCH-Message.uper) | Requests a periodic CPICH RSCP report for measurement identity 1 |
| [MeasurementReport](MeasurementReport/MeasurementReport.asn1) | [UL-DCCH](MeasurementReport/UL-DCCH-Message.uper) | Measurement identity 1, primary scrambling code 100, encoded RSCP value 70 |
| [RRCConnectionReleaseComplete](RRCConnectionReleaseComplete/RRCConnectionReleaseComplete.asn1) | [UL-DCCH](RRCConnectionReleaseComplete/UL-DCCH-Message.uper) | Standalone UE acknowledgement of a separate release procedure |

## Decode, wrap and extract

From the directory containing `generator.exe`, inspect the shipped UE setup completion, wrap its ASN.1 payload again, then extract the inner payload. The supplied completion has 49 meaningful bits. Its UL-DCCH PDU has 55 meaningful bits in seven storage bytes.

```powershell
$sample = '.\post-setup-examples\RRCConnectionSetupComplete'
.\generator.exe decode "$sample\UL-DCCH-Message.uper" --type UL-DCCH-Message
.\ul_dcch_wrapper.exe "$sample\RRCConnectionSetupComplete.asn1" --out-dir .\output\setup-complete --format hex
.\generator.exe unwrap .\output\setup-complete\UL-DCCH-Message.bin --channel ul-dcch -o .\output\recovered.uper --format raw
```

Use `ccch_wrapper.exe` for DL-CCCH, `dcch_wrapper.exe` for DL-DCCH and `ul_dcch_wrapper.exe` for UL-DCCH. The corresponding `generator.exe` subcommands are `ccch`, `dcch` and `ul-dcch`. For raw payload input, pass the inner ASN.1 type with `--type`. For a complete PDU, pass its outer container type to `decode`, or its channel to `unwrap`.

The Security Mode Command and Complete PDUs include fixed example integrity fields. Their MACs are `11223344` and `55667788` respectively, both with sequence number zero. To reproduce either PDU, pass its `--integrity-mac` and `--integrity-sequence 0` to the wrapper. A live connection needs a MAC calculated from its security context. The remaining examples omit the optional outer integrity field.

The release build compares PyCrate and asn1c on the payloads and PDUs, recovers the original payload bytes and bit counts, and checks each PDU with the native decoder and the Release-1999 reference schema.
