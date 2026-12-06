# Release 14 FDD HSPA

Use `--rrc-release r14` to validate the selected ASN.1 fields, alternatives and enumerated values against 3GPP TS 25.331 V14.5.0. The codec independently encodes the value with the historical schema and compares both the UPER bytes and the meaningful bit count. In the default compare mode, the native asn1c encoder must also agree. An incompatible input fails before the CLI writes the output. [Release 14 specification](https://www.etsi.org/deliver/etsi_ts/125300_125399/125331/14.05.00_60/ts_125331v140500p.pdf)

| Input | Release 14 encoding |
| --- | --- |
| [Connection setup](../RRCConnectionSetup.asn1) | The explicit setup body is `r12` in both schemas. With the example identifiers, the shared DL-CCCH vector is 1,369 bits. |
| [Packet-switched bearer setup](RadioBearerSetup.asn1) | The `r13` body adds RB5 and RB6 for UM and AM on E-DCH and HS-DSCH. The DL-DCCH PDU is 389 bits. |
| [Circuit-switched bearer setup](cs-tm/RadioBearerSetup.asn1) | The `r13` body adds RB7 in TM on DCH. The DL-DCCH PDU is 401 bits. |
| [Common HS-DSCH SIB5](../common-hsdsch/SysInfoType5.asn1) and [MIB](../common-hsdsch/MasterInformationBlock.asn1) | Both profiles encode SIB5 in 513 bits and the MIB in 254 bits. Use the shared schedule for this example cell. |

From the portable `generator` directory, run these commands in PowerShell or a Linux shell. Match the initial UE identity to the connection request and the identifiers and channel assignments to the cell.

```text
./ccch_wrapper ./hspa-examples/RRCConnectionSetup.asn1 --rrc-release r14 --imsi 001010123456789 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --dpch-offset-chips 0 --out-dir ./output/r14-setup
./dcch_wrapper ./hspa-examples/r14/RadioBearerSetup.asn1 --rrc-release r14 --out-dir ./output/r14-ps
./dcch_wrapper ./hspa-examples/r14/cs-tm/RadioBearerSetup.asn1 --rrc-release r14 --out-dir ./output/r14-cs

./generator bcch "./hspa-examples/common-hsdsch/SysInfoType5.asn1" --rrc-release r14 --schedule "./hspa-examples/common-hsdsch/schedule.json" --out-dir ./output/r14-sib5
./generator bcch "./hspa-examples/common-hsdsch/MasterInformationBlock.asn1" --rrc-release r14 --schedule "./hspa-examples/common-hsdsch/schedule.json" --out-dir ./output/r14-mib
```

To check an edited message or inspect an existing PDU, run

```text
./generator validate ./hspa-examples/r14/RadioBearerSetup.asn1 --rrc-release r14
./generator decode ./output/r14-setup/DL-CCCH-Message.bin --type DL-CCCH-Message --rrc-release r14
```

The release selector checks compatibility and preserves the supplied value. Use the two bearer inputs linked above when selecting R14. The `r15` alternatives in the parent directory fail the R14 check. For BCCH, use the complete SIB as the wrapper input so the check covers its contents and the segment envelopes. Opaque RRC extension bits cannot establish Release 14 compatibility. NAS payloads have their own protocol definitions. UE acceptance also depends on its advertised capabilities and the cell configuration.
