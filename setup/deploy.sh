#!/bin/bash
# Lädt eine neue Version hoch. Für die erste Umstellung bitte UMSTELLUNG.md folgen.
#
#   ./setup/deploy.sh server   API und Weboberfläche
#   ./setup/deploy.sh pi       Programm auf dem Raspberry Pi
#
# Anpassen per Umgebungsvariable, z. B.: SERVER_USER=xyz00 API_PATH=... ./setup/deploy.sh server
set -euo pipefail
cd "$(dirname "$0")/.."

SERVER="${SERVER:-gewaechshaus.luzernenhof.de}"
PI="${PI:-luz@luzPi.local}"
PI_PATH="${PI_PATH:-/home/luz/greenhouse}"

case "${1:-}" in
server)
    : "${SERVER_USER:?SERVER_USER fehlt}" "${API_PATH:?API_PATH fehlt}" "${WEB_PATH:?WEB_PATH fehlt}"
    # config.php bleibt unberührt: sie enthält die Zugangsdaten des Servers.
    scp api/index.php api/lib.php api/commands.php api/sync.php api/.htaccess "$SERVER_USER@$SERVER:$API_PATH/"
    scp web/index.html web/favicon.ico "$SERVER_USER@$SERVER:$WEB_PATH/"
    scp web/assets/* "$SERVER_USER@$SERVER:$WEB_PATH/assets/"
    ;;
pi)
    ssh "$PI" "mkdir -p '$PI_PATH/greenhouse'"
    scp greenhouse/*.py "$PI:$PI_PATH/greenhouse/"
    scp greenhouse_api_client.py requirements.txt "$PI:$PI_PATH/"
    ssh "$PI" "sudo systemctl restart greenhouse-client && sleep 3 && systemctl status greenhouse-client --no-pager"
    ;;
*)
    sed -n '2,8p' "$0"
    exit 1
    ;;
esac
