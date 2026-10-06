@echo off
rem AntennaAI Studio launcher (pcbai-style). Uses the project venv only.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [antennaai] .venv missing. Run:  py -3.11 -m venv .venv  then  make install
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m antennaai.cli gui
endlocal
