# Build and test UMTS RRC Codec

The same build entry point prepares the schemas, compiles the C codec and packages the generator on Windows and Linux. If you have a portable ZIP, you can run its CLI after extraction. [Portable installation](usage.md#install-the-portable-release)

## Prerequisites

- **Windows x64.** Use 64-bit CPython 3.13 with pip, Visual Studio 2022 C++ build tools and a Windows SDK, LLVM with `clang-cl`, CMake 3.20+ and Ninja. Run the build in PowerShell. The build uses an active x64 Visual Studio developer environment or locates the C++ tools with `vswhere.exe`.
- **Linux x64.** Use Python 3.11 or newer with pip and a shared libpython, a C11 compiler, CMake 3.20+, Ninja and binutils. On Debian 12 the corresponding packages include `python3`, `python3-pip`, `libpython3.11`, `build-essential`, `cmake`, `ninja-build` and `binutils`. Build on a glibc-based distribution at least as old as the oldest Linux distribution you plan to run the ZIP on.

Start in the checkout root beside `CMakeLists.txt`, or extract the release's `generator/source.zip` into a fresh directory. The build uses the selected Python interpreter and installs the pinned build dependencies in local directories. Pip needs access to the distributions on the first install.

Both platforms use the inputs under `src/asn1/`. PyCrate prepares the R19, R3, R11 and R14 Python schema modules. CMake compiles the matching R19 asn1c-generated C sources from `rrcR19.codec.tar.gz`. Preparation checks the archive's SHA-256 and confirms that its recorded schema hash matches the local schema.

## Build and verify the portable release

Run the command for your interpreter from the source root.

| Windows PowerShell | Linux shell |
| --- | --- |
| `python scripts/build_generator.py` | `python3 scripts/build_generator.py` |

The build regenerates the catalog, schedules and channel examples, runs the regression suite, and packages the generator and all four channel wrappers with PyInstaller. It checks the resulting executables with Python removed from PATH and verifies bytes against the reference vectors. The build writes the executables in `generator/` and creates `umts-rrc-codec-windows-x64.zip` or `umts-rrc-codec-linux-x64.zip` in the source root. The ZIP contains a `generator/` directory with `MANIFEST.json` recording the files' SHA-256 hashes, including the nested `source.zip`.

The full build regenerates reference data in `generator/`. Keep personal edits outside the catalog directories. Set `CMAKE_BUILD_PARALLEL_LEVEL` to change the number of compilation jobs. To choose another Python installation, invoke the build with that interpreter. `scripts/build_generator.ps1` and `scripts/build_linux.sh` also forward to the shared build.

After building, run these commands from the source root in either shell.

```text
cd generator
./generator encode ../docs/examples/transport-blocks.asn1 --format hex -o blocks.uper
./generator decode blocks.uper --type NumberOfTransportBlocks
./generator validate --all
```

Expect `fdc0` and a decoded assignment containing `large : 512`.

## Build the codecs for Python or native use

Pass `--codecs-only` to the same build command.

| Windows PowerShell | Linux shell |
| --- | --- |
| `python scripts/build_generator.py --codecs-only` | `python3 scripts/build_generator.py --codecs-only` |

CMake writes the native frontends and shared codec libraries to `build/ninja/` on Windows and `build/ninja-linux/` on Linux. For in-process encoding and decoding, see the [Python API](api.md).

## Run tests individually

Run these from the source root after building the codecs and generating the example catalog. A full build also populates the catalog when starting from `source.zip`.

```powershell
$env:PYTHONPATH = "src;scripts"
python -m unittest discover -s debug/tests -v
```

```sh
PYTHONPATH=src:scripts python3 -m unittest discover -s debug/tests -v
```

For the original differential comparison, Windows users can run `./debug/scripts/run.ps1`. On Linux, run `PYTHONPATH=src:scripts python3 debug/scripts/compare.py` after building the codecs. The comparison writes its results under `debug/results/`. [Comparison guide](../debug/comparison.txt)

## Build errors

| Symptom | Resolution |
| --- | --- |
| The R19 archive or schema fails its hash check | Restore the matching pair of files under `src/asn1/` from the same revision. |
| Python cannot import `asn1_value` | Add the source directory to this session's `PYTHONPATH` as shown in the [API guide](api.md). |
| Python cannot import `rrc_r19`, or compare cannot load the codec bridge | Run the codecs-only build in this source tree and use a Python interpreter for the same architecture. |
| CMake reports a cache created in a different source directory | Use a fresh source extraction and rebuild there. |
| CMake cannot find the compiler, SDK or Ninja | Check the build prerequisites for your platform. On Windows, check that the C++ workload and SDK are available in an x64 developer shell. |

## Project layout

| Path | Contents |
| --- | --- |
| [generator/](../generator/) | Portable runtime, command guide, editable catalog, schedules and dependency licenses |
| [src/](../src/) | Python CLI and codec API, native C code and ASN.1 reference schemas |
| [scripts/](../scripts/) | Codec preparation, build, catalog generation and packaging |
| [docs/](./) | Usage, build and API guides |
| [debug/](../debug/) | Regression tests, comparison and release checks, recorded results and native patch files |

The build uses local working directories under `build/`, `.deps/` and `.build-deps/`. Historical logs and scratch files are under `debug/artifacts/`.

## Codec validation

The public `decode` command uses PyCrate. For native integrations, the original asn1c decoder has a known failure on long TFCS lists, and its Windows DER export can mishandle large unsigned integers. The source build provides a separate corrected bridge for cross-decoding. The comparison suite checks encoding agreement and the corrected decoder. [Reproduction results](../debug/results/REPORT.txt) · [Affected catalog entries](../generator/docs/ASN1C-DER-FINDINGS.json)
