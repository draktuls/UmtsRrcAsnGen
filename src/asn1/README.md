# R19 codec inputs

`rrcR19.asn1` contains the RRC schema from 3GPP TS 25.331 V19.0.1. `rrcR19.codec.tar.gz` contains C sources and headers generated for that schema with asn1c 0.9.29, its runtime, and a manifest recording the generation flags and hashes. Both inputs were copied from the `src/asn1/` directory of OpenBTS-UMTS-Reloaded at revision `f76cc5e0e8333370b4b80fd3ce905ff57538eb05`.

Keep the two files together when updating R19. Review the new archive and update its SHA-256 in `scripts/prepare.py`. The schema digest in the archive is over UTF-8 text with LF line endings. The [asn1c license](../../generator/licenses/asn1c.txt) accompanies the generated C runtime.
