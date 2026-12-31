#!/bin/bash
# Wie umstellen.ps1, für Mac und Linux:  ./setup/umstellen.sh [luz@luzPi.local]
set -euo pipefail
cd "$(dirname "$0")/.."
pi="${1:-luz@luzPi.local}"
zeit="$(date +%Y-%m-%d_%H%M%S)"
ziel="gh_umstellung_$zeit"
sicherung="sicherungen/pi_$zeit.tar.gz"
mkdir -p sicherungen

echo "=== 1. Sicherung vom Pi holen ($pi) ==="
if ! tar -cf - --exclude=__pycache__ greenhouse setup greenhouse_api_client.py requirements.txt |
    ssh -o ConnectTimeout=10 "$pi" "mkdir $ziel && tar -xf - -C $ziel && python3 $ziel/setup/pi_install.py backup" > "$sicherung" ||
    ! tar -tzf "$sicherung" | grep "programm/greenhouse_api_client.py" > /dev/null; then
    echo "ABBRUCH: Sicherung fehlgeschlagen, am Pi wurde nichts verändert." >&2
    exit 1
fi
chmod 600 "$sicherung"
echo "Gesichert: $PWD/$sicherung (enthält Zugangsdaten, nicht weitergeben)"

read -rp "Jetzt die Spannung der TORMOTOREN abschalten, danach Enter (Abbruch: Strg+C) "

echo "=== 2. Umstellen ==="
ssh -t "$pi" "sudo python3 $ziel/setup/pi_install.py install; r=\$?; rm -r $ziel; exit \$r"
