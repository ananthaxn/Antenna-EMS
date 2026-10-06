@echo off
rem Antenna Studio web launcher: build the client once if needed, serve on 127.0.0.1:8738.
setlocal
set HERE=%~dp0
if not exist "%HERE%.venv\Scripts\python.exe" (
    echo .venv missing - run: make install
    exit /b 1
)
"%HERE%.venv\Scripts\python.exe" "%HERE%tools\webdev.py" %*
exit /b %ERRORLEVEL%
