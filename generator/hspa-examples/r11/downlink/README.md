# Release 11 FDD downlink setup profiles

Choose the downlink route for **DCCH after connection establishment**. The setup message itself travels on DL-CCCH/SRB0. Each file is a complete, editable `RRCConnectionSetup` input. SRB1 uses UM and SRB2–4 use AM in both directions. The dedicated profiles include a RACH/FACH mapping option for each bearer. The UE selects the applicable option for its RRC state.

## Choose a profile

Each row applies its downlink mapping to all four SRBs, so both UM and AM are available on every listed downlink. The uplink column determines where the UE sends responses, including Setup Complete on SRB2.

| Downlink in CELL_DCH | L1 downlink | Uplink DCH | Uplink E-DCH |
|---|---|---|---|
| DCH 1 | DPCH | [DCH/DCH](dch-ul-dch.asn1) | [DCH/E-DCH](dch-ul-e-dch.asn1) |
| HS-DSCH, MAC-hs | HS-PDSCH with DPCH | [DCH uplink](mac-hs-ul-dch.asn1) | [E-DCH uplink](mac-hs-ul-e-dch.asn1) |
| HS-DSCH, MAC-ehs | HS-PDSCH with DPCH | [DCH uplink](mac-ehs-ul-dch.asn1) | [E-DCH uplink](mac-ehs-ul-e-dch.asn1) |
| DCH 1 plus HS-DSCH, MAC-hs | DPCH and HS-PDSCH | [DCH uplink](dch-and-mac-hs-ul-dch.asn1) | [E-DCH uplink](dch-and-mac-hs-ul-e-dch.asn1) |
| DCH 1 plus HS-DSCH, MAC-ehs | DPCH and HS-PDSCH | [DCH uplink](dch-and-mac-ehs-ul-dch.asn1) | [E-DCH uplink](dch-and-mac-ehs-ul-e-dch.asn1) |
| HS-DSCH, MAC-hs | HS-PDSCH with F-DPCH | [DCH uplink](mac-hs-fdpch-ul-dch.asn1) | [E-DCH uplink](mac-hs-fdpch-ul-e-dch.asn1) |
| HS-DSCH, MAC-ehs | HS-PDSCH with F-DPCH | [DCH uplink](mac-ehs-fdpch-ul-dch.asn1) | [E-DCH uplink](mac-ehs-fdpch-ul-e-dch.asn1) |

**To choose either downlink transport for the same bearer**, use a “DCH 1 plus HS-DSCH” row. The ASN.1 uses the single `dch-and-hsdsch` choice. The network scheduler selects the transport for a transmission. F-DPCH carries power-control commands while HS-PDSCH carries the DCCH data.

| Downlink in CELL_FACH | Uplink | Required cell configuration |
|---|---|---|
| [Legacy FACH](fach.asn1) | RACH | S-CCPCH/FACH and PRACH. Use when legacy FACH reception applies. The [normal FDD SIB5](../../../examples/fdd/normal/SysInfoType5.asn1) supplies the example transport formats. |
| [Common HS-DSCH, MAC-ehs](common-hs-rach.asn1) | RACH | UE support for HS reception in CELL_FACH and a cell broadcasting HS-DSCH common system information. The [matching SIB5](../../common-hsdsch/SysInfoType5.asn1) uses PRACH uplink. |
| [Common HS-DSCH, MAC-ehs with common E-DCH](common-hs-edch.asn1) | Common E-DCH, with a RACH mapping for fallback | Requires a cell broadcasting both HS-DSCH common system information and common E-DCH resources, including MAC-d flow 0 for DCCH. This profile retains the primary E-RNTI. The supplied common-HS SIB5 covers the RACH row. |

### Mixed bearers

| Profile | SRB1 UM | SRB2 AM | SRB3 AM | SRB4 AM |
|---|---|---|---|---|
| [Mixed MAC-hs](mixed-mac-hs.asn1) or [mixed MAC-ehs](mixed-mac-ehs.asn1) | DCH | DCH + HS-DSCH | HS-DSCH | DCH |
| [Mixed MAC-ehs with two DL logical channels per AM bearer](mixed-mac-ehs-two-lch.asn1) | DCH | DCH + HS-DSCH | HS-DSCH | DCH |

In the mixed profiles, SRB1 and SRB4 use DCH 1 uplink while SRB2 and SRB3 use E-DCH. The first downlink logical channel has the SRB number as its identity. The two-channel profile also gives SRB2, SRB3 and SRB4 identities 6, 7 and 8 respectively. Both logical channels of a given AM bearer use the same transport mapping. A single logical channel suffices for both data and control with AM.

## Encode and inspect

From the portable `generator` directory, choose a file and run the following commands. Substitute the initial identity from the UE's request. The example uses an IMSI. Match all identifiers, frequencies, codes and timing to the cell's allocations before relying on the setup.

```powershell
$setup = '.\hspa-examples\r11\downlink\mixed-mac-ehs.asn1'
.\ccch_wrapper.exe $setup --rrc-release r11 --imsi 001010123456789 --out-dir .\output\selected-setup
.\generator.exe decode .\output\selected-setup\DL-CCCH-Message.bin --type DL-CCCH-Message --rrc-release r11
```

In the decoded value, follow `specificationMode.complete.srb-InformationSetupList` to the bearer, then read `rb-MappingInfo` and `dl-LogicalChannelMappingList`. For HS-DSCH, check the matching entry in `dl-AddReconfTransChInfoList`. MAC-hs maps to MAC-d flow 0 served by queue 0. Its size index 0 represents a 192-bit RLC PDU plus the 4-bit C/T header. MAC-ehs maps directly to reordering queue 0. E-DCH uses uplink flow 0 and distinct DDIs. Where a DPCH is retained with no user of its DCH in one direction, that direction's DCH has only the zero-block transport format.

## Choose your own SRB combination

From the **source checkout** or the extracted **source.zip** root, run the included Python authoring script. The source bundle includes the compiled Python schemas and PyCrate. The portable executable accepts the resulting ASN.1 in the same way as a preset.

```powershell
python scripts/r11_downlink_setup.py --header mac-ehs --downlink hs both dch hs --uplink dch e-dch dch e-dch --two-dl-lch 2 --output chosen.asn1
```

- Routes are in SRB1, SRB2, SRB3, SRB4 order. One route applies to all bearers. Use `--srbs 3` to omit SRB4.
- In `cell-DCH`, each downlink independently accepts `dch`, `hs`, or `both`. Each uplink independently accepts `dch` or `e-dch`. Choose one HS header for the UE, `mac-hs` or `mac-ehs`. Use `--fdpch` when all downlinks are `hs`.
- In `--state cell-FACH`, choose `--downlink fach --uplink rach`, `--downlink hs --uplink rach`, or `--downlink hs --uplink e-dch`. These choices apply to all SRBs and depend on the broadcast configuration above.
- `--two-dl-lch` and `--two-ul-lch` independently accept the numbers of configured AM bearers. Each selected bearer gets a second logical channel in that direction. SRB1 keeps its single UM channel.

These profiles cover **single-serving-cell FDD signalling-bearer routing**. The filenames identify the transport and MAC choices. L1 frequencies, code assignments, grants and power values are example allocations. Capability-dependent MIMO, additional carriers and continuous packet connectivity have separate physical IEs. The DSCH/USCH alternatives are TDD-specific. Broadcast, paging and traffic logical channels have separate procedures. For transparent-mode traffic, use the [R11 CS radio bearer setup](../cs-tm/RadioBearerSetup.asn1) after the connection is established. See TS 25.331 §§8.1.3, 8.5.21, 8.5.36, 8.6.4.8 and 10.2.40. [Release 11 specification](https://www.3gpp.org/ftp/Specs/archive/25_series/25.331/25331-bi0.zip)
