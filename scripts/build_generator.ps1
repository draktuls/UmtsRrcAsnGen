param(
    [string]$Python = 'python',
    [string]$Source,
    [switch]$CodecsOnly
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (!$Source) {
    $Source = Join-Path $root 'vendor\OpenBTS-UMTS-Reloaded'
    if (!(Test-Path -LiteralPath $Source)) {
        $Source = Join-Path $root '..\OpenBTS-UMTS-Reloaded'
    }
}
$Source = (Resolve-Path -LiteralPath $Source).Path
$interpreter = & $Python -c 'import sys; print(sys.executable)'
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath "$interpreter" -PathType Leaf)) {
    throw 'Pass -Python with the path to a working 64-bit Python interpreter.'
}
$Python = $interpreter
$oldPythonPath = $env:PYTHONPATH
Push-Location -LiteralPath $root
try {
    $env:PYTHONPATH = "$root\src;$root\scripts"
    if (!(Test-Path -LiteralPath '.deps\pycrate-0.8.1.dist-info')) {
        & $Python -m pip install --target .deps -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw 'PyCrate installation failed.' }
    }
    & $Python scripts/prepare.py --source $Source
    if ($LASTEXITCODE -ne 0) { throw 'Schema preparation failed.' }
    & .\scripts\build.cmd $Python
    if ($LASTEXITCODE -ne 0) { throw 'Native codec build failed.' }
    if ($CodecsOnly) { return }
    if (!(Test-Path -LiteralPath '.build-deps\pyinstaller-6.22.3.dist-info')) {
        & $Python -m pip install --target .build-deps -r requirements-build.txt
        if ($LASTEXITCODE -ne 0) { throw 'Build dependency installation failed.' }
    }
    & $Python -u scripts/build_generator_examples.py
    if ($LASTEXITCODE -ne 0) { throw 'Example generation failed.' }
    & $Python -u scripts/build_bcch_examples.py
    if ($LASTEXITCODE -ne 0) { throw 'BCCH example generation failed.' }
    & $Python -u scripts/build_downlink_examples.py
    if ($LASTEXITCODE -ne 0) { throw 'Downlink example generation failed.' }
    & $Python -u scripts/build_post_setup_examples.py
    if ($LASTEXITCODE -ne 0) { throw 'Connected-mode example generation failed.' }
    & $Python -u debug/scripts/build_r3_audit.py
    if ($LASTEXITCODE -ne 0) { throw 'Release-3 audit failed.' }
    & $Python -u debug/scripts/build_transport_audit.py
    if ($LASTEXITCODE -ne 0) { throw 'Transport mapping audit failed.' }
    & $Python -m unittest discover -v -s debug/tests
    if ($LASTEXITCODE -ne 0) { throw 'Generator tests failed.' }
    & $Python -S scripts/package_generator.py
    if ($LASTEXITCODE -ne 0) { throw 'Executable packaging failed.' }
    & $Python debug/scripts/verify_generator_release.py
    if ($LASTEXITCODE -ne 0) { throw 'Standalone validation failed.' }
    & $Python scripts/package_generator.py --finalize
    if ($LASTEXITCODE -ne 0) { throw 'Archive generation failed.' }
} finally {
    $env:PYTHONPATH = $oldPythonPath
    Pop-Location
}
