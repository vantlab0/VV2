@echo off
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -m omnivoice_live
) else (
    echo The app is not installed yet. Run install.bat first.
    pause
)
