@echo off
if /i "%VSCMD_ARG_TGT_ARCH%"=="x64" exit /b 0
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" goto :missing
for /f "usebackq delims=" %%I in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do (
    call "%%I\Common7\Tools\VsDevCmd.bat" -arch=x64 -host_arch=x64 -no_logo
    exit /b
)
:missing
echo Install Visual Studio C++ build tools or run from an x64 developer prompt. 1>&2
exit /b 1
