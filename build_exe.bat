@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo The environment is missing. Run install.bat first.
    pause
    exit /b 1
)

call ".venv\Scripts\activate.bat"

python packaging\write_build_info.py || goto :error
python -m pip install -e ".[build]" || goto :error
python packaging\make_icon.py || goto :error
python -m PyInstaller --noconfirm --clean packaging\vv2.spec || goto :error

if defined VV2_PFX_PATH (
    powershell -ExecutionPolicy Bypass -File packaging\sign.ps1 -Path "dist\vv2\vv2.exe" || goto :error
)

echo.
echo Built: dist\vv2\vv2.exe
echo Next: run build_setup.bat to create the installer.
pause
exit /b 0

:error
echo.
echo Build failed.
pause
exit /b 1
