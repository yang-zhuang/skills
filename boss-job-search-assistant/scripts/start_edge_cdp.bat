@echo off
REM Dedicated Edge window for BOSS job collection.
REM This profile is SEPARATE from your daily Edge. You log in manually.
REM Self-contained: profile path derived from this file's own location;
REM Edge binary auto-detected from standard install locations.
setlocal
set "PROFILE=%~dp0..\data\edge-profile"
set "BOSS_URL=https://www.zhipin.com/"

set "EDGE="
if exist "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if exist "C:\Program Files\Microsoft\Edge\Application\msedge.exe" set "EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"

if "%EDGE%"=="" goto :noedge
if not exist "%PROFILE%" mkdir "%PROFILE%"

start "" "%EDGE%" --user-data-dir="%PROFILE%" --remote-debugging-port=9222 --remote-allow-origins=* --no-first-run --no-default-browser-check "%BOSS_URL%"

echo [OK] Dedicated Edge started.
echo [OK] Profile: %PROFILE%
echo [OK] CDP: http://127.0.0.1:9222
echo [NEXT] Log in to BOSS manually in this window, then run cdp_collect.py
goto :end

:noedge
echo [ERROR] Edge not found in standard locations.
echo [FIX] Edit the EDGE line in this file with your msedge.exe path.
exit /b 1

:end
endlocal
