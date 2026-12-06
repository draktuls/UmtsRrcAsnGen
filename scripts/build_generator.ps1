param(
    [string]$Python = 'python',
    [switch]$CodecsOnly
)
$ErrorActionPreference = 'Stop'
$buildArgs = @("$PSScriptRoot/build_generator.py")
if ($CodecsOnly) { $buildArgs += '--codecs-only' }
& $Python @buildArgs
if ($LASTEXITCODE -ne 0) { throw 'Generator build failed. See the command output above.' }
