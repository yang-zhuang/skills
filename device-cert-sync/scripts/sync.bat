@echo off
rem Device cert sync launcher. Double-click to run.
rem First: copy settings.example.yaml to settings.yaml, fill 4 required keys.
rem Keep this file ASCII-only: cmd.exe parses .bat in the OEM codepage,
rem so UTF-8 Chinese comments here would be executed as commands.
chcp 65001 >nul
rem This file lives in the scripts folder; always work from its own directory.
cd /d "%~dp0"

rem Pick a python that can actually print something, so the Microsoft Store
rem stub (a python.exe that exits silently) never wins. First match wins:
rem   python  -> the one "pip install" most likely installed into
rem   py -3   -> the official launcher, when python is missing or is the stub
set "RUNNER="
python -c "print('PYOK')" 2>nul | findstr /c:"PYOK" >nul
if not errorlevel 1 set "RUNNER=python"

if not defined RUNNER (
    py -3 -c "print('PYOK')" 2>nul | findstr /c:"PYOK" >nul
    if not errorlevel 1 set "RUNNER=py -3"
)

if not defined RUNNER (
    echo [ERROR] No usable Python 3.10+ found.
    echo Install Python, check "Add python.exe to PATH", then reopen this window.
    pause
    exit /b 1
)

%RUNNER% sync_all.py %*
pause
