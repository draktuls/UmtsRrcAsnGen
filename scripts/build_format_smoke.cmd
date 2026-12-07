@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
call "%~dp0vs-env.cmd"
if errorlevel 1 exit /b 1
clang-cl /nologo /TC /MT /Febuild\format-check\check.exe /Fobuild\format-check\check.obj build\format-check\check.c
if errorlevel 1 exit /b 1
build\format-check\check.exe
exit /b %errorlevel%
