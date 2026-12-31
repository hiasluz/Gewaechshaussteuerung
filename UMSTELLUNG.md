# Umstellung auf die neue Version

Reihenfolge einhalten: erst Server, dann Pi. Die alte Pi-Software läuft mit dem neuen Server weiter. Am besten an einem milden Tag, an dem jemand vor Ort ist.

## 1. Sichern

- Datenbank exportieren (phpMyAdmin → Exportieren).
- Auf dem Webserver die Ordner `api/` und `web/` kopieren, **samt `config.php`**.
- Auf dem Pi:

```bash
cp -a /home/luz/greenhouse /home/luz/greenhouse_alt
```

```bash
systemctl list-units --all | grep -i greenhouse
```

Der zweite Befehl zeigt den Namen des Dienstes. Hier wird `greenhouse-client` angenommen. Heißt er bei euch anders (z. B. `greenhouse-api`), muss der **alte Dienst in Schritt 3 gestoppt und deaktiviert** werden. Zwei Programme dürfen nie gleichzeitig die Relais schalten.

## 2. Server

1. `api/migrations/001_redesign.sql` **einmal** in die Datenbank importieren.
2. Hochladen: `api/index.php`, `api/lib.php`, `api/commands.php`, `api/sync.php`, `api/.htaccess` und den Inhalt von `web/`. Die vorhandene `config.php` bleibt.
3. Anmelden und prüfen: Temperaturen erscheinen, unten steht „Letzter Kontakt zum Pi: vor wenigen Sekunden“.

Bis der Pi umgestellt ist, meldet der STOPP-Knopf „Unknown command“. Die alte Pi-Software kennt ihn nicht.

## 3. Pi: erst ohne Motorspannung

1. Alten Dienst anhalten:

```bash
sudo systemctl stop greenhouse-client
```

2. **Spannung der Tormotoren abschalten** (Sicherung). Die Relais bleiben versorgt.
3. `greenhouse/`, `greenhouse_api_client.py`, `requirements.txt` und `setup/` nach `/home/luz/greenhouse/` kopieren. Die alte `greenhouse_web.py` dort löschen, sie liegt in der Sicherung.
4. Pakete installieren. Startet der bisherige Dienst Python aus einer virtuellen Umgebung (`systemctl cat greenhouse-client`), dann deren `pip` nehmen und in der neuen Dienstdatei beide Python-Pfade anpassen.

```bash
pip install -r /home/luz/greenhouse/requirements.txt
```

5. IDs der Fühler anzeigen:

```bash
grep . /sys/bus/w1/devices/28-*/w1_slave
```

Einen Fühler in der Hand wärmen und noch einmal ausführen: So seht ihr, welcher welcher ist. Dann in `/home/luz/greenhouse/.env` eintragen:

```env
SENSOR_ID_INDOOR=28-...
SENSOR_ID_OUTDOOR=28-...
```

**Ohne diese Einträge bewegt die Automatik nichts.**

6. Dienst einrichten:

```bash
sudo cp /home/luz/greenhouse/setup/greenhouse-client.service /etc/systemd/system/
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now greenhouse-client
```

```bash
journalctl -u greenhouse-client -f
```

7. In der Weboberfläche jedes Tor öffnen, STOPP drücken, schließen. Es muss jeweils das richtige Relais klicken.

## 4. Mit Motorspannung

1. Dienst neu starten und **vor dem Einschalten der Spannung** prüfen, dass kein Relais angezogen ist.
2. Ein Tor beobachten: ganz öffnen, STOPP während der Fahrt, ganz schließen. Der Motor muss am Endschalter von selbst abschalten, bevor die Software nach 10 s Nachlauf das Relais ausschaltet.
3. Dasselbe mit den übrigen Toren. Danach sind alle Positionen kalibriert.
4. **Automatik im Web einschalten.** Nach der Umstellung steht der Pi auf MANUELL, und MANUELL heißt jetzt wirklich: keine Automatik. Die Tor-Auto-Schalter prüfen.
5. Einige Tage beobachten. Regelt es zu träge oder zu stark, „Regelschritt alle (Sekunden)“ anpassen; die Schrittweiten stehen in `greenhouse/climate.py`.

## 5. Danach

- In `config.php` ergänzen, damit der Schlüssel nicht mehr in Server-Logs landet:

```php
define('ALLOW_API_KEY_IN_URL', false);
```

Meldet der Pi danach HTTP 401, entfernt der Webserver den Header. Dann hier `true` setzen und in der `.env` des Pi `API_KEY_IN_URL=1`.

- Der Schlüssel stand bisher in jeder URL. Am besten einen neuen vergeben, in `config.php` und `.env` gleichzeitig.
- `WEB_PASSWORD_HASH` erneuern, der Befehl steht in `config.sample.php`.
- Relais schon beim Booten ausgeschaltet halten, in `/boot/firmware/config.txt` (ältere Systeme: `/boot/config.txt`):

```ini
gpio=9,10,11,12,13,16,17,18,19,20,21,22,23,25,26,27=op,dh
```

## Zurück zur alten Version

Dienst stoppen, `/home/luz/greenhouse_alt` zurückkopieren, alte Dienstdatei wiederherstellen, Dienst starten. Server und Datenbank können bleiben: Die alten Schnittstellen sind noch da. Vor dem Neustart alle Tore über die Weboberfläche ganz schließen, damit die alte Positionsrechnung stimmt.
