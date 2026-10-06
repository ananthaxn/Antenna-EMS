@echo off
rem Antenna Studio desktop launcher: packaged exe when present, venv otherwise.
setlocal
set HERE=%~dp0
if exist "%HERE%dist\antenna-studio\antenna-studio.exe" (
    start "" "%HERE%dist\antenna-studio\antenna-studio.exe"
    exit /b 0
)
if not exist "%HERE%.venv\Scripts\pythonw.exe" (
    echo .venv missing - run: make install
    exit /b 1
)
start "" "%HERE%.venv\Scripts\pythonw.exe" -m antennaai.cli app
exit /b 0
