# Integrating UMTS RRC Codec

## AFL++ RRCConnectionSetup mutator

The `rrc_setup_mutator` CMake target builds a C custom-mutator shared library
for a queue entry containing one complete R19 `RRCConnectionSetup` UPER value.
Build it in a prepared Linux checkout with AFL++ available:

```sh
cmake -S . -B build/afl-linux -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/afl-linux --target rrc_setup_mutator
export AFL_CUSTOM_MUTATOR_LIBRARY="$PWD/build/afl-linux/librrc_setup_mutator.so"
export AFL_CUSTOM_MUTATOR_ONLY=1
export AFL_DISABLE_TRIM=1
```

Each callback selects 1 to 4 edits. Each edit independently selects a category
using the configured weights: 30% primitive, 20% list, 15% optional/default,
15% CHOICE, 10% subtree crossover and 10% raw bytes. The traversal follows
present SEQUENCE members, the active CHOICE arm and every current list element.
Subtree crossover uses AFL++'s paired queue input when it contains a compatible
UPER subtree.

INTEGER operators select a constraint endpoint, adjacent endpoint, adjacent
current value or a random in-range value. ENUMERATED selects a different
generated alternative. BOOLEAN inverts. BIT STRING edits flip bits or change
length. OCTET STRING edits bytes, resizes, or copies a slice within itself.
Lists insert, remove, duplicate, or reorder elements. CHOICE changes to another
alternative and initializes required members recursively. OPTIONAL fields are
inserted or removed. DEFAULT members are set to the ASN.1 default or a different
legal primitive value. Initializers skip unsupported open-type members and
enforce generated ASN.1 constraints before encoding.

The raw category also trims or extends the UPER buffer and flips bytes or bits.
It can introduce malformed encodings after structured edits. Lengths outside a
non-extensible constraint cannot be represented by the ASN.1 encoder, so the
raw category supplies malformed cases. A DEFAULT equal to its declared value
has the same UPER representation as omission.

UPER does not carry its message type, so use only `RRCConnectionSetup` seeds
with this target. The mutator commits output only after the complete structure
encodes within AFL++'s `max_size`. Run from separate queue directories for
FDD/TDD or different protocol releases because those semantics come from the
chosen input fixture and generated schema.

## Python API

For a Release 11 UE, pass `rrc_release='r11'` to `encode_value`, `decode_value`, `wrap_payload`, `wrap_file`, or `wrap_block`. Use the [R11 inputs](../generator/hspa-examples/r11/README.md) for connection and bearer setup.

Pass `rrc_release='r14'` to `encode_value`, `decode_value`, `wrap_payload`, `wrap_file` or `wrap_block` for Release 14 compatibility. The encoder checks the final value after overrides and records the historical schema and meaningful bit length in `rrc_release_audit`. Broadcast wrapping verifies the complete source block before segmentation. [Release 14 examples](../generator/hspa-examples/r14/README.md)

For the [Release 19 HSPA setup](../generator/hspa-examples/README.md), pass `rrc_release='r19'` to `encode_value` and `wrap_payload` for the connection setup. This selects the schema for the supplied critical extension. Both companion `RadioBearerSetup` messages use the regular R19 message encoder.

After the [Linux source build](build.md#build-and-test-on-linux), start Python from the source root with `PYTHONPATH=src python3`. To run the round-trip example directly, use `PYTHONPATH=src python3 docs/examples/sib5_roundtrip.py`.

On Windows, use 64-bit CPython after the [codecs-only build](build.md#build-the-codecs-for-python-or-native-use). From the source root, make the modules importable in the current PowerShell session.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
python
```

For PyCrate-only use, the extracted `source.zip` already includes the generated schema modules and the PyCrate runtime. You can use the same import setup immediately and call `encode_value(value)` or `decode_value(...)`. The example below uses both encoders and requires the native build.

At the Python prompt or in a script using that environment:

```python
from asn1_value import decode_value, encode_value
from generator_pkg.formats import render

value = "blocks NumberOfTransportBlocks ::= large : 512"
payload, meta = encode_value(value, engine="compare")
assert payload == bytes.fromhex("fdc0")
assert (meta["bits"], meta["padding_bits"], meta["match"]) == (11, 5, True)

assignment = decode_value(payload, meta["type"], module=meta["module"])
assert encode_value(assignment, engine="compare")[0] == payload
print(render(payload, meta["bits"], name="blocks")["c"])
```

| Function | Inputs and result |
| --- | --- |
| `encode_value(text, type_name=None, module=None, engine="pycrate", ...)` | Pass one ASN.1 assignment as a string, or a bare value with `type_name`. Returns `(bytes, dict)`. Supply `module` to resolve ambiguous type names. |
| `decode_value(data, type_name, module=None)` | Pass raw UPER `bytes` and the exact ASN.1 type. Returns a module-qualified ASN.1 assignment string with a final newline. Checks trailing data and canonical re-encoding, including padding. |
| `render(data, bits, name="message")` | Pass encoded bytes, their meaningful bit count and a C/Python identifier. Returns a dictionary of strings keyed by `hex`, `c`, `char`, `python-list` and `python-bytes`. |

The encoder metadata always includes `module`, `type`, `encoding`, `engine`, `bits`, `bytes`, `padding_bits` and `hex`. With `engine="compare"`, success adds `match=True`. `pycrate` supports concrete types from the compiled R19 schema. `asn1c` selects native encoding for types in the C bridge catalog. `compare` requires both outputs to agree. All modes use PyCrate for ASN.1 text parsing.

For applicable values, `encode_value` also accepts `imsi` as a digit string and keyword arguments `srnc_identity`, `s_rnti`, `u_rnti`, `c_rnti`, `address_u_rnti`, `transaction_id`, `rrc_release`, `dpch_offset_chips` and `cell_identity`. The [command guide](../generator/README.md) describes which fields each message and release permits.

Invalid types, engine names, mismatched declarations or encoder disagreements can raise `ValueError`. Malformed ASN.1, constraint failures and malformed UPER can also raise exceptions from the PyCrate runtime. In a service, serialize in-process codec calls or run them in separate worker processes. Type resolution resets and reuses mutable schema objects.

## Process API

Applications can also invoke the portable executable directly. This Python example runs from the installed `generator` directory and uses only the standard library on the caller side. It lets the CLI encode and validate the value, checks its exit status and reads the metadata and binary from files.

```python
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

exe = Path("generator.exe").resolve()
with TemporaryDirectory() as temp:
    folder = Path(temp)
    source = folder / "blocks.asn1"
    source.write_text("blocks NumberOfTransportBlocks ::= large : 512", encoding="utf-8")
    subprocess.run(
        [str(exe), "encode", str(source), "--out-dir", str(folder), "--format", "raw"],
        check=True, capture_output=True,
    )
    payload = (folder / "blocks.bin").read_bytes()
    meta = json.loads((folder / "blocks.json").read_text(encoding="utf-8"))
    assert payload.hex() == meta["hex"] == "fdc0"
```

On failure, `subprocess.run(..., check=True)` raises `CalledProcessError`. Inspect its captured `stderr` and exit code. For catalog queries, `list --json` prints a JSON array. A successful `validate <file>` prints a JSON object. For encoded bytes on stdout, use `encode <file> --format raw` without `-o` or `--out-dir` and capture stdout in binary mode.

## SIB5 round trip

The [Python SIB5 round-trip example](examples/sib5_roundtrip.py) reads the [editable SIB5 message](examples/sib5.asn1), prints the encoded hex and decoded ASN.1, then re-encodes the value to check the bytes and meaningful bit count. Run it from the root of the extracted `source.zip` or a prepared source checkout with 64-bit Python 3.13. It uses the PyCrate engine.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
python .\docs\examples\sib5_roundtrip.py
```

The supplied fixture encodes to **398 meaningful bits in 50 bytes**. The last line should read `Round trip verified.`
