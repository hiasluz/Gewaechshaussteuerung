# Umstellung auf die neue Version

Reihenfolge einhalten: **Schritt 1 zu Hause, danach raus zum Pi.** Pinbelegung, Zugangsdaten und Fühler-Zuordnung werden vom Pi übernommen, ihr müsst nichts neu eingeben.

## 1. Zu Hause: Server und Laptop vorbereiten

**Server** (die alte Pi-Software läuft mit ihm weiter):

1. Datenbank exportieren (phpMyAdmin → Exportieren) und die Ordner `api/` und `web/` auf dem Webserver kopieren, samt `config.php`.
2. `api/migrations/001_redesign.sql` **einmal** in die Datenbank importieren.
3. Hochladen: `api/index.php`, `api/lib.php`, `api/commands.php`, `api/sync.php`, `api/.htaccess` und den Inhalt von `web/`. Die vorhandene `config.php` bleibt.
4. Anmelden und prüfen: Temperaturen erscheinen, unten steht „Letzter Kontakt zum Pi: vor wenigen Sekunden“.

Bis der Pi umgestellt ist, wirkt der STOPP-Knopf nicht. Die alte Pi-Software kennt ihn nicht.

**Laptop:** Im Projektordner die neue Version holen:

```powershell
git fetch origin
```

```powershell
git checkout claude/lucid-lamport-h2ihda
```

```powershell
git pull
```

## 2. Am Pi: ein Befehl

Laptop und Pi hängen im selben Netz (Pi per LAN-Kabel am Router). Der Pi braucht dabei Internet. Im Projektordner in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\umstellen.ps1
```

Wird `luzPi.local` nicht gefunden, die Adresse mitgeben:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\umstellen.ps1 -Pi luz@192.168.1.50
```

Mac oder Linux: `./setup/umstellen.sh`

Der Befehl fragt zweimal nach dem Passwort des Pi, eventuell ein drittes Mal für `sudo`. Er macht nacheinander:

1. Sicherung vom Pi auf den Laptop holen, in den Ordner `sicherungen/`. Sie enthält Zugangsdaten und landet nicht auf GitHub.
2. Anhalten und euch bitten, **die Spannung der Tormotoren abzuschalten**. Danach Enter.
3. Prüfen, ob alles passt: Python, Server, Pins, Fühler. Fehlt etwas, bricht er ab, bevor das Programm ausgetauscht wird.
4. Zweite Sicherung auf dem Pi ablegen, umstellen, neu starten.
5. Läuft die neue Version nicht stabil oder bekommt sie keinen Kontakt zum Server, stellt er **die alte von selbst wieder her**.

Am Ende zeigt er die übernommenen Pins und die Temperaturen. **Prüfen, ob innen und außen stimmen.** Falls vertauscht: in `/home/luz/greenhouse/.env` die beiden `SENSOR_ID`-Zeilen tauschen und den Dienst neu starten.

Nur sichern, ohne etwas zu ändern: denselben Befehl mit `-NurSichern` am Ende.

## 3. Tore testen, noch ohne Motorspannung

In der Weboberfläche jedes Tor öffnen, STOPP drücken, schließen. Es muss jeweils das richtige Relais klicken.

## 4. Mit Motorspannung

1. Alle Tore mit STOPP anhalten und **vor dem Einschalten der Spannung** prüfen, dass kein Tor-Relais angezogen ist.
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
- Relais schon beim Booten ausgeschaltet halten (Pins mit `hardware.json` abgleichen), in `/boot/firmware/config.txt` (ältere Systeme: `/boot/config.txt`):

```ini
gpio=9,10,11,12,13,16,17,18,19,20,21,22,23,25,26,27=op,dh
```

## Zurück zur alten Version

Vorher alle Tore über die Weboberfläche ganz schließen, damit die alte Positionsrechnung stimmt. Dann auf dem Pi den Befehl ausführen, den die Umstellung am Ende angezeigt hat. Er hat diese Form:

```bash
sudo python3 /home/luz/greenhouse_sicherung_DATUM/pi_install.py rollback /home/luz/greenhouse_sicherung_DATUM
```

Server und Datenbank können bleiben, die alten Schnittstellen sind noch da.
