$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    python -m uvicorn services.studio:app --host 127.0.0.1 --port 8765
} finally {
    Pop-Location
}
