# Launch the vv2 setup UI (creates .venv and installs everything).
Set-Location (Split-Path -Parent $PSScriptRoot)
python installer.py
