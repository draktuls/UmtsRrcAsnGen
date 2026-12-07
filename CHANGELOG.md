# Changelog

## Unreleased

- Added a standalone Linux x64 ZIP with the generator, both UPER encoders and all four channel wrappers. The Linux and Windows executables bundle their Python runtime.
- Unified the Windows and Linux source build, regression tests and standalone release checks. Use `scripts/build_generator.py` to build a release or pass `--codecs-only` for the Python API and native libraries.
- Updated the usage and API guides with commands for both platforms. Removed the four redundant Python wrapper entry points.
- Removed `debug/` from Git. Release checks and regression fixtures moved to `scripts/` and `tests/`. Generated diagnostics are written under `build/`.
