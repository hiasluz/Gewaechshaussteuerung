# Stellt den Raspberry Pi auf die neue Version um. Aufruf im Projektordner:
#
#   powershell -ExecutionPolicy Bypass -File .\setup\umstellen.ps1
#
# Andere Adresse:  ... -File .\setup\umstellen.ps1 -Pi luz@192.168.1.50
# Nur sichern:     ... -File .\setup\umstellen.ps1 -NurSichern
param(
    [string]$Pi = "luz@luzPi.local",
    [switch]$NurSichern,
    [switch]$OhneRueckfrage
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Stop-Mit([string]$Text) {
    Write-Host "`nABBRUCH: $Text" -ForegroundColor Red
    exit 1
}

# PowerShell 5 beschaedigt Binaerdaten in Pipes, deshalb leitet cmd die Dateien um.
function Invoke-Umgeleitet([string]$Befehl) {
    if ($env:OS -eq "Windows_NT") { cmd.exe /d /c $Befehl } else { sh -c $Befehl }
}

foreach ($Programm in "ssh", "tar") {
    if (-not (Get-Command $Programm -ErrorAction SilentlyContinue)) { Stop-Mit "$Programm fehlt auf diesem Rechner." }
}
if ($Pi -notmatch '^[A-Za-z0-9._-]+@[A-Za-z0-9.:_-]+$') { Stop-Mit "Ungueltige Adresse: $Pi" }

$Zeit = Get-Date -Format "yyyy-MM-dd_HHmmss"
New-Item -ItemType Directory -Force "sicherungen" | Out-Null
$Paket = Join-Path "sicherungen" "paket.tar"
$Sicherung = Join-Path "sicherungen" "pi_$Zeit.tar.gz"
$Ziel = "gh_umstellung_$Zeit"

tar -cf $Paket --exclude=__pycache__ greenhouse setup greenhouse_api_client.py requirements.txt
if ($LASTEXITCODE -ne 0) { Stop-Mit "Paket konnte nicht gepackt werden." }

Write-Host "`n=== 1. Sicherung vom Pi holen ($Pi) ===" -ForegroundColor Cyan
$Auf = "mkdir $Ziel && tar -xf - -C $Ziel && python3 $Ziel/setup/pi_install.py backup"
Invoke-Umgeleitet "ssh -o ConnectTimeout=10 $Pi `"$Auf`" < $Paket > $Sicherung"
$Ergebnis = $LASTEXITCODE
Remove-Item $Paket
if ($Ergebnis -ne 0) { Remove-Item $Sicherung; Stop-Mit "Sicherung fehlgeschlagen, am Pi wurde nichts veraendert." }

$Inhalt = tar -tzf $Sicherung
if ($LASTEXITCODE -ne 0 -or -not ($Inhalt -match "programm/greenhouse_api_client.py")) {
    Stop-Mit "Die Sicherung ist unvollstaendig, am Pi wurde nichts veraendert."
}
Write-Host "Gesichert: $((Get-Item $Sicherung).FullName) ($(@($Inhalt).Count) Dateien)"
Write-Host "Die Datei enthaelt Zugangsdaten. Nicht weitergeben."

if ($NurSichern) {
    ssh $Pi "rm -r $Ziel"
    exit 0
}

if (-not $OhneRueckfrage) {
    Write-Host "`nJetzt die Spannung der TORMOTOREN abschalten (Sicherung)." -ForegroundColor Yellow
    Read-Host "Danach Enter druecken, Abbruch mit Strg+C"
}

Write-Host "`n=== 2. Umstellen ===" -ForegroundColor Cyan
ssh -t $Pi "sudo python3 $Ziel/setup/pi_install.py install; r=`$?; rm -r $Ziel; exit `$r"
if ($LASTEXITCODE -ne 0) {
    Stop-Mit "Siehe Meldung oben. Riss nur die Verbindung ab, steht das Ergebnis am Pi in /var/log/greenhouse_umstellung.log"
}
