$ErrorActionPreference='Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
 & ./.venv/Scripts/python.exe scripts/bootstrap.py stop
 if($LASTEXITCODE){throw 'lab DB stop failed'}
} finally {Pop-Location}
