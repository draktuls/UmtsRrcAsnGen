@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
call "%~dp0..\..\scripts\vs-env.cmd"
if errorlevel 1 exit /b 1
clang-cl /nologo /TC /MT /Fedebug\format-check\check.exe /Fodebug\format-check\check.obj debug\format-check\check.c
if errorlevel 1 exit /b 1
debug\format-check\check.exe
exit /b %errorlevel%
