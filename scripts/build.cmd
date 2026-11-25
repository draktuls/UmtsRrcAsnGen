@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
call "%~dp0vs-env.cmd"
if errorlevel 1 exit /b 1
set "pythonOption="
if not "%~1"=="" set pythonOption="-DPython3_EXECUTABLE:FILEPATH=%~1"
cmake %pythonOption% -S . -B build\ninja -G Ninja -DCMAKE_C_COMPILER=clang-cl -DCMAKE_BUILD_TYPE=Release -DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded
if errorlevel 1 exit /b 1
cmake --build build\ninja --parallel 8
exit /b %errorlevel%
