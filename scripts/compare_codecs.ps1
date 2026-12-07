param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$root\scripts\build_generator.ps1" -Python $Python -CodecsOnly
$interpreter = & $Python -c 'import sys; print(sys.executable)'

$oldPythonPath = $env:PYTHONPATH
Push-Location -LiteralPath $root
try {
    $env:PYTHONPATH = "$root\src;$root\scripts"
    & $interpreter -u scripts/compare_codecs.py
    if ($LASTEXITCODE -ne 0) { throw 'Comparison failed. See build/comparison and error output.' }
    & $interpreter -m unittest discover -s tests -p test_asn1_value.py -v
    if ($LASTEXITCODE -ne 0) { throw 'ASN.1 value converter tests failed.' }
} finally {
    $env:PYTHONPATH = $oldPythonPath
    Pop-Location
}
