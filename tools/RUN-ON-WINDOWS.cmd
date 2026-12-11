@echo off
rem ============================================================
rem  Hammurabi - one-click Windows build
rem
rem  Double-click this file. Nothing to type.
rem  It installs Python (per-user, no admin), unpacks the source,
rem  installs PyInstaller offline, builds hamc.exe, and runs the
rem  Windows-only checks.
rem
rem  When it finishes, take BUILD-LOG.txt and SUMMARY.txt back.
rem
rem  Keep this file next to:  win-kit\  and  Hammurabi-*.zip
rem  (the zip name is not hardcoded - any Hammurabi-*.zip is accepted;
rem   release.sh ships one as Hammurabi-Repo.zip)
rem ============================================================
setlocal
cd /d "%~dp0"

if not exist "%~dp0win-kit\python-3.12.10-amd64.exe" goto :nokit
if not exist "%~dp0Hammurabi-*.zip" goto :nozip

echo.
echo   Hammurabi - Windows build
echo   This window stays open when it finishes.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-on-windows.ps1"
set RC=%ERRORLEVEL%

echo.
echo   Finished with exit code %RC%
echo   Bring BUILD-LOG.txt and SUMMARY.txt back to the Mac.
echo.
pause
exit /b %RC%

:nokit
echo.
echo   ERROR: win-kit\ not found next to this file.
echo   Keep RUN-ON-WINDOWS.cmd, run-on-windows.ps1, win-kit\ and
echo   a Hammurabi-*.zip in the SAME folder (the SSD root).
echo.
pause
exit /b 2

:nozip
echo.
echo   ERROR: no Hammurabi-*.zip found next to this file.
echo   Get it from a release (Hammurabi-Repo.zip) or `git archive`.
echo.
pause
exit /b 2
