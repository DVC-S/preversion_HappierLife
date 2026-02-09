Param(
    [string]$AdminPassword = "Essay42!",
    [string]$FlaskSecret  = "set-a-strong-secret",
    [int]   $Port         = 5000,
    [switch]$NoInstall,
    [switch]$OnlyInstall
)

$ErrorActionPreference = "Stop"

# Wechsle in das Verzeichnis der Skriptdatei (Projektwurzel: enthält tcm_app/ und data/)
Set-Location -Path $PSScriptRoot

Write-Host "=== TCM Explorer: Setup & Start (PowerShell) ===" -ForegroundColor Cyan

function Get-PythonCmd {
    if (Get-Command py -ErrorAction SilentlyContinue) { return "py -3" }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { return "python" }
    else { throw "Python nicht gefunden. Bitte Python 3 installieren und erneut versuchen." }
}

$python = Get-PythonCmd

# 1) Virtuelle Umgebung erstellen (falls nicht vorhanden)
if (-not (Test-Path ".venv/")) {
    Write-Host "[1/4] Erzeuge virtuelle Umgebung (.venv)…" -ForegroundColor Yellow
    & $python -m venv .venv
}

# 2) Aktivieren
$activate = Join-Path ".venv" "Scripts/Activate.ps1"
if (-not (Test-Path $activate)) { throw "Aktivierungsskript nicht gefunden: $activate" }
Write-Host "[2/4] Aktiviere virtuelle Umgebung…" -ForegroundColor Yellow
. $activate

# 3) Abhängigkeiten installieren (sofern nicht unterdrückt)
if (-not $NoInstall) {
    Write-Host "[3/4] Installiere/aktualisiere Abhängigkeiten…" -ForegroundColor Yellow
    python -m pip install --upgrade pip
    if (Test-Path "tcm_app/requirements.txt") {
        pip install -r "tcm_app/requirements.txt"
    } elseif (Test-Path "requirements.txt") {
        pip install -r "requirements.txt"
    } else {
        Write-Warning "requirements.txt nicht gefunden – überspringe Installation."
    }
}

if ($OnlyInstall) {
    Write-Host "Nur-Installationsmodus aktiv. Beende Skript." -ForegroundColor Green
    exit 0
}

# 4) Umgebungsvariablen setzen
$env:FLASK_SECRET_KEY = $FlaskSecret
$env:ADMIN_PASSWORD   = $AdminPassword
$env:TOKEN_TTL_DAYS   = "7"
$env:PORT             = "$Port"

Write-Host "[4/4] Starte App auf Port $Port …" -ForegroundColor Yellow
Write-Host "     Admin-Login:  http://localhost:$Port/access  (Passwort: $AdminPassword)" -ForegroundColor DarkGray

# 5) Start
python "tcm_app/app.py"
