# Release 11 FDD HSPA

[Choose a downlink setup by SRB, transport channel, and MAC header](downlink/README.md). The profiles include DCH, HS-DSCH, simultaneous DCH plus HS-DSCH, and CELL_FACH.

Use these inputs for a UE whose highest supported release is 11. Both the initial connection setup and the two traffic bearer setups use explicit `r11` critical extensions. The codec checks the complete selected ASN.1 value and its UPER bytes and meaningful bit count against the pinned historical schema. Later branches and fields fail validation before the CLI writes output. [3GPP TS 25.331 V11.18.0](https://www.etsi.org/deliver/etsi_ts/125300_125399/125331/11.18.00_60/ts_125331v111800p.pdf)

| Editable message | Allocation | Channel PDU |
| --- | --- | --- |
| [RRCConnectionSetup](RRCConnectionSetup.asn1) | Four SRBs with uplink E-DCH, downlink HS-DSCH and dedicated DCH mappings | [DL-CCCH, 1,365 bits](DL-CCCH-Message.uper) |
| [Packet-switched RadioBearerSetup](RadioBearerSetup.asn1) | RB5 in UM and RB6 in AM, using E-DCH and HS-DSCH | [DL-DCCH, 379 bits](DL-DCCH-Message.uper) |
| [Circuit-switched RadioBearerSetup](cs-tm/RadioBearerSetup.asn1) | RB7 in TM on bidirectional DCH 2 | [DL-DCCH, 388 bits](cs-tm/DL-DCCH-Message.uper) |

From the portable `generator` directory, run these commands in PowerShell or a Linux shell. Set the initial identity to the one in the UE's connection request and use the identifiers and resources allocated by the cell.

```text
./ccch_wrapper "./hspa-examples/r11/RRCConnectionSetup.asn1" --rrc-release r11 --imsi 001010123456789 --srnc-identity 1 --s-rnti 1 --c-rnti 1 --transaction-id 0 --dpch-offset-chips 0 --out-dir ./output/r11-setup
./dcch_wrapper "./hspa-examples/r11/RadioBearerSetup.asn1" --rrc-release r11 --out-dir ./output/r11-ps
./dcch_wrapper "./hspa-examples/r11/cs-tm/RadioBearerSetup.asn1" --rrc-release r11 --out-dir ./output/r11-cs
./generator decode ./output/r11-setup/DL-CCCH-Message.bin --type DL-CCCH-Message --rrc-release r11
```

The [common HS-DSCH SIB5](../common-hsdsch/SysInfoType5.asn1) and [companion MIB](../common-hsdsch/MasterInformationBlock.asn1) encode identically under Release 11. For cells using this common-channel configuration, generate the scheduled BCCH segments with

```text
./generator bcch "./hspa-examples/common-hsdsch/SysInfoType5.asn1" --rrc-release r11 --schedule "./hspa-examples/common-hsdsch/schedule.json" --out-dir ./output/r11-sib5
./generator bcch "./hspa-examples/common-hsdsch/MasterInformationBlock.asn1" --rrc-release r11 --schedule "./hspa-examples/common-hsdsch/schedule.json" --out-dir ./output/r11-mib
```

Use `validate <input> --rrc-release r11` after editing a message. The selector checks the authored branch, so point it at the setup in this directory. The packaged examples cover codec compatibility. UE acceptance depends on the supported radio features and matching cell configuration.
