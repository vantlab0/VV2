@echo off
setlocal
cd /d "%~dp0"

if not exist "dist\vv2\vv2.exe" (
    echo Build the app first with build_exe.bat
    pause
    exit /b 1
)

if /I "%~1"=="models" (
    python packaging\prepare_models.py --skip-reference-asr || goto :error
)

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Inno Setup 6 was not found. Install it from https://jrsoftware.org/isinfo.php
    pause
    exit /b 1
)

"%ISCC%" packaging\installer.iss || goto :error

if defined VV2_PFX_PATH (
    powershell -ExecutionPolicy Bypass -File packaging\sign.ps1 -Path "dist\vv2-Setup.exe" || goto :error
)

echo.
echo Built: dist\vv2-Setup.exe
pause
exit /b 0

:error
echo.
echo Installer build failed.
pause
exit /b 1
