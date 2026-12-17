@echo off
rem One-click setup for vv2.
where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.10+ from https://python.org first.
    pause
    exit /b 1
)
python "%~dp0installer.py"
if errorlevel 1 pause
