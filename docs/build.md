# Build, test and package UMTS RRC Codec on Windows x64

Use the source build when you need Python imports, native development or a new portable release. To run the shipped CLI, use the [portable installation](usage.md#install-on-windows-x64).

## Get the source and tools

The portable release contains `generator/source.zip`. From the directory containing `generator.exe`, extract the source into a fresh sibling directory.

```powershell
Expand-Archive -LiteralPath .\source.zip -DestinationPath ..\umts-rrc-codec-source
Set-Location ..\umts-rrc-codec-source
```

If you already have a checkout, start in its root, beside `CMakeLists.txt`. Use PowerShell 7, 64-bit CPython 3.13 with pip, Visual Studio 2022 C++ build tools with a Windows SDK, LLVM with `clang-cl`, CMake 3.20+ and Ninja. Check the commands in PowerShell.

```powershell
python -c "import sys, struct; print(sys.executable, sys.version, struct.calcsize('P') * 8)"
cmake --version
ninja --version
clang-cl --version
```

The scripts accept `-Python 'C:\path to\python.exe'` when the interpreter is outside PATH. They use an active x64 Visual Studio developer environment or locate the C++ tools with `vswhere.exe`. Dependencies are installed with pip into local `.deps` and `.build-deps` directories from the pinned requirements. Pip needs access to the distributions on first installation.

## Build the codecs for Python or native use

```powershell
.\scripts\build_generator.ps1 -CodecsOnly
python .\src\generator.py --version
python .\src\generator.py encode .\docs\examples\transport-blocks.asn1 --engine compare --format hex
```

Expected hex is `fdc0`. The script reads the R19 inputs from `vendor/OpenBTS-UMTS-Reloaded` in the extracted source archive, or a sibling `../OpenBTS-UMTS-Reloaded` checkout. Supply `-Source` to select another copy. It must contain the matching `src/asn1/rrcR19.asn1`, `src/asn1/rrcR19.codec.tar.gz`, `tools/asn1/{codec,portability}.py` and `third_party/asn1c/asn1c-0.9.29.tar.gz`. The preparer checks the codec bundle, compiles the pinned R3, R11 and R14 reference schemas and writes the generated Python modules under `build/`. CMake builds the native bridge and frontends under `build/ninja/`.

## Build and verify the portable release

```powershell
.\scripts\build_generator.ps1
```

The full build also creates the catalog, schedules and channel examples, runs the regression suite, freezes the five executable entry points, checks them in isolation and writes `umts-rrc-codec-windows-x64.zip`. This regenerates release files in `generator/`. Keep personal edited messages outside its catalog directories. The portable ZIP has a `generator/` top-level folder. Its `MANIFEST.json` records SHA-256 hashes for the files, including the nested `source.zip`.

## Run tests individually

Run these from the source root after the codecs and example catalog have been built. The source ZIP includes the scripts and comparison fixtures. Run the full build once to generate its product catalog before running the entire suite separately.

```powershell
$env:PYTHONPATH = "$(Resolve-Path .\src);$(Resolve-Path .\scripts)"
python -m unittest discover -s debug/tests -v
python -m unittest discover -s debug/tests -p test_asn1_value.py -v
.\generator\generator.exe validate --all
```

For the original differential comparison, run `.\debug\scripts\run.ps1`. It accepts the same `-Source` and `-Python` overrides and writes results under `debug/results/`. See the [comparison guide](../debug/comparison.txt) and [recorded findings](../debug/results/REPORT.txt).

## Build errors

| Symptom | Resolution |
| --- | --- |
| The upstream input path cannot be resolved | Extract the complete source ZIP or pass `-Source` pointing to its vendored input directory. |
| Python cannot import `asn1_value` | Add the absolute `src` directory to this session's `PYTHONPATH`, as in the [API guide](api.md). |
| Python cannot import `rrc_r19`, or compare cannot load `codec_bridge.dll` | Run the codecs-only build in this source tree and use a 64-bit interpreter. |
| CMake reports a cache created in a different source directory | Use a fresh source extraction and rebuild there. |
| CMake cannot find the compiler, SDK or Ninja | Check the C++ workload and Windows SDK installation, and run the version checks above in an x64 developer shell. |

## Project layout

| Path | Contents |
| --- | --- |
| [generator/](../generator/) | Portable runtime, command guide, editable catalog, schedules and dependency licenses |
| [src/](../src/) | Python CLI and codec API, native C code and ASN.1 reference schemas for R3, R11 and R14 |
| [scripts/](../scripts/) | Codec preparation, build, catalog generation and packaging |
| [docs/](./) | Build and API guides, plus runnable source examples |
| [debug/](../debug/) | Regression tests, comparison and release checks, recorded results and native patch files |

The build uses local working directories under `build/`, `.deps/` and `.build-deps/`. Historical logs and scratch files are under `debug/artifacts/`.

## Codec validation

The public `decode` command uses PyCrate. For native integrations, the original asn1c decoder has a known failure on long TFCS lists, and its Windows DER export can mishandle large unsigned integers. The source build provides a separate corrected bridge for cross-decoding. The comparison suite checks encoding agreement and the corrected decoder. See the [reproduction results](../debug/results/REPORT.txt) and [affected catalog entries](../generator/docs/ASN1C-DER-FINDINGS.json).
