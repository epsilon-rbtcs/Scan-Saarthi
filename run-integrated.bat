@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Could not open the ScanSaarthi project directory.
    pause
    exit /b 1
)

PowerShell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-integrated.ps1"
set "EXIT_CODE=%ERRORLEVEL%"
popd

if not "%EXIT_CODE%"=="0" (
    echo.
    echo ScanSaarthi failed to start. Review the error above.
    pause
    exit /b %EXIT_CODE%
)

exit /b 0
