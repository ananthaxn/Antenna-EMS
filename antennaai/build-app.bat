@echo off
rem Build the packaged desktop exe with PyInstaller.
setlocal
set HERE=%~dp0
if not exist "%HERE%.venv\Scripts\python.exe" (
    echo .venv missing - run: make install
    exit /b 1
)
"%HERE%.venv\Scripts\python.exe" "%HERE%tools\build_app.py" %*
exit /b %ERRORLEVEL%
