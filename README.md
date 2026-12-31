# Greenhouse Control System

Steuerungssystem für Gewächshaustore und Bewässerung, basierend auf Raspberry Pi und einer Cloud-API. Das System besteht aus einer zentralen Web-Oberfläche, einer REST-API und einem Polling-Client auf dem Raspberry Pi.

## Architektur

Das System ist in drei Hauptkomponenten unterteilt:
1. **Frontend (`web/`)**: Die Weboberfläche (HTML, JS, CSS) für den Browser (z.B. auf `gewaechshaus.luzernenhof.de`). Spricht ausschließlich mit der PHP-API.
2. **Backend / API (`api/`)**: Zentrale PHP REST-API mit MySQL-Datenbank (`complete_schema.sql`). Speichert alle Befehle, Zustände und Einstellungen.
3. **Raspberry Pi (`greenhouse/`)**: Entscheidet selbst und läuft auch ohne Internet weiter. Der Dienst heißt `greenhouse-client`.

Details zu Aufbau und Verhalten stehen in `SYSTEM_DOKUMENTATION.md`. **Wer von der alten Version kommt, folgt `UMSTELLUNG.md`.**

## Funktionen

*   **STOPP**: hält alle Tore an, auch während der Fahrt.
*   **Automatik**: regelt die Tore nach Innentemperatur, in Schritten mit Wartezeit.
*   **Lüftungszeiten**: morgens, mittags, abends und individuell. Danach fahren die Tore auf ihre vorherige Position zurück.
*   **Ausfallsicher**: Lüftung und Automatik laufen ohne Server, alte Befehle verfallen nach 5 Minuten, die Bewässerung schaltet bei Verbindungsverlust ab.
*   **Warnungen**: Die Oberfläche zeigt, wenn der Pi nicht erreichbar ist oder ein Fühler ausfällt.

## Installation & Setup

### 1. Webserver (API & Frontend)

*   Lade den Inhalt des `api/` Ordners auf deinen Webserver unter dem Pfad `/api/`.
*   Lade den Inhalt des `web/` Ordners in das öffentliche Hauptverzeichnis (Root) deines Webservers.
*   Kopiere `api/config.sample.php` nach `api/config.php` und trage die Datenbank-Zugangsdaten sowie einen sicheren `API_KEY` ein.
*   Importiere zuerst `api/complete_schema.sql`, dann `api/insert_initial_settings.sql` in deine MySQL-Datenbank.

### 2. Raspberry Pi (Client)

Das System benötigt Python 3 und die passenden Hardware-Bibliotheken (z.B. RPi.GPIO).

```bash
pip install -r requirements.txt
```

**Konfiguration (`.env`):**
Erstelle eine `.env` Datei im Hauptverzeichnis des Pi (siehe `.env` Vorlage):
```env
API_URL=https://deine-domain.de/api
API_KEY=dein_geheimer_key
SENSOR_ID_INDOOR=28-...
SENSOR_ID_OUTDOOR=28-...

# Optional
# STATE_FILE=/home/luz/greenhouse/state/state.json
# API_KEY_IN_URL=1          # nur falls der Webserver den Header X-API-Key entfernt
# ZUSATZ_AN_IST_HOTSPOT=1   # Schalter "Zusatz" umdrehen: Aktiv = Hotspot
# WIFI_SSID_HOME=...        # Umschaltung Haus-WLAN / Hotspot
# WIFI_SSID_HOTSPOT=...
# WIFI_UUID=...
```

Der Standort für die Sonnenzeiten kommt aus den Einstellungen in der Datenbank.

**Dienst einrichten** (Pfade und Benutzer in der Datei prüfen):
```bash
sudo cp setup/greenhouse-client.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now greenhouse-client
```

## Entwicklung & Wartung

### Dienst-Management (Pi)

```bash
# Status des API-Clients prüfen
sudo systemctl status greenhouse-client.service

# Live-Logs ansehen
journalctl -u greenhouse-client.service -f

# Dienst neu starten (z.B. nach Code-Update oder Pi-Neustart)
sudo systemctl restart greenhouse-client.service
```

### Tests

```bash
pip install pytest -r requirements.txt
python3 -m pytest
```

Die Tests simulieren Uhr, Relais und Torstellung und brauchen keinen Pi. `tests/test_api.py` prüft die PHP-API und läuft nur mit einer Testdatenbank: `php -S 127.0.0.1:8099 -t web tests/router.php` starten, dann `TEST_API_URL=http://127.0.0.1:8099/api` und `TEST_DB_COMMAND="mariadb testdatenbank"` setzen. Schlüssel `testkey`, Passwort `test`. **Nie gegen die echte Datenbank**, die Tests löschen Befehle.

Programm ohne Hardware ausprobieren: `GREENHOUSE_SIMULATE=1 python3 greenhouse_api_client.py`

### Deployment

```bash
./setup/deploy.sh
```

zeigt die Aufrufe für Server und Pi.

## Sicherheit

*   **Credentials**: Sensible Daten werden niemals im Code gespeichert, sondern über `.env` (Pi) oder `config.php` (Server) verwaltet.
*   **Git**: Konfigurationsdateien sind in `.gitignore` eingetragen.
*   **API-Absicherung**: Die Kommunikation zwischen Pi und Server ist durch den `X-API-Key` Header gesichert. Das Web-Frontend nutzt eine Session-basierte Anmeldung (`/api/login`), nach 10 Fehlversuchen ist sie 15 Minuten gesperrt.

---
*Ein Projekt des Luzernenhof (die beste Solawi der Welt).*
