# 📗 System-Dokumentation: Greenhouse Control

Dieses Dokument beschreibt die technische Architektur, die Hardware-Belegung und die Konfiguration des Gewächshaus-Steuerungssystems.

## 🏗 Architektur

**Grundsatz: Der Pi entscheidet selbst. Der Server liefert Wünsche und zeigt den Zustand an.**

| Datei in `greenhouse/` | Aufgabe |
|---|---|
| `main.py` | Startpunkt und Hauptschleife |
| `controller.py` | Befehle, Vorrang, Lüftung, Automatik, Bewässerung |
| `gates.py` | Motorfahrt und Position |
| `climate.py` | Temperaturregelung (nur Rechnung) |
| `ventilation.py` | Lüftungszeiten (nur Rechnung) |
| `hardware.py` | Relais, echt oder simuliert |
| `sensors.py` | Temperaturfühler (eigener Thread) |
| `sync.py` | Austausch mit dem Server (eigener Thread) |
| `network.py` | Umschaltung Haus-WLAN / Hotspot |
| `store.py` | Zustand auf der SD-Karte, übersteht Stromausfall |
| `relays_off.py` | schaltet nach jedem Dienstende alle Relais aus |

Der Pi ruft alle 2 bis 10 Sekunden `POST /api/sync` auf: Er schickt Status und Quittungen und bekommt Befehle und alle Einstellungen. Ein Befehl bleibt offen, bis der Pi ihn quittiert, und verfällt nach 5 Minuten. Der Server (`api/`) speichert in MySQL, die Oberfläche (`web/`) spricht nur mit ihm.

---

## 🔌 Hardware-Belegung (GPIO)

Verbindlich ist `hardware.json` auf dem Pi, die die Umstellung aus dem alten Programm anlegt. Fehlt sie, gelten die Vorgaben aus `greenhouse/config.py`, die hier stehen. Das System nutzt die BCM-Nummerierung der Pins. Alle Schaltungen für Tore und Relais sind **Active Low** (Relais schalten bei `GPIO.LOW` bzw. `0`).

### Motoren (Tore)
Jeder Motor hat zwei Pins: einen für AUF und einen für ZU.

| Motor | Pin AUF (BCM) | Pin ZU (BCM) |
|-------|---------------|--------------|
| GH1_VORNE | 17 | 27 |
| GH1_HINTEN | 22 | 10 |
| GH2_VORNE | 9 | 11 |
| GH2_HINTEN | 18 | 23 |
| GH3_VORNE | 13 | 19 |
| GH3_HINTEN | 26 | 21 |

### Zusatz-Schalter (Relais)
| Gerät | Pin (BCM) |
|-------|-----------|
| Bewässerung 1 | 20 |
| Bewässerung 2 | 16 |
| Bewässerung 3 | 12 |
| Zusatz (Aktiv = Haus-WLAN, Inaktiv = Hotspot) | 25 |

### Sensoren (1-Wire)
*   Temperatursensoren (DS18B20) sind am Standard 1-Wire Pin (GPIO 4) angeschlossen.
*   Die Zuordnung innen/außen steht als feste ID in der `.env`. Sie wird nie geraten.

---

## ⚙️ Verhalten

**Vorrang:** STOPP > Handbefehl > Lüftung > Automatik. Deaktivierte Tore (Wintermodus) fahren nie.

### Modus
*   **MANUELL**: Die Temperaturregelung bewegt kein Tor. Zeitgesteuerte Lüftung läuft weiter.
*   **AUTOMATIK**: Geregelt werden die Tore, deren Schalter „Auto“ an ist.
*   Befehle für alle Tore und STOPP schalten auf MANUELL. Ein Befehl für ein Tor schaltet nur dessen „Auto“ aus.
*   Der Modus übersteht Neustart und Stromausfall.

### Automatik
*   Alle 3 Minuten ein Schritt (einstellbar), sobald die Innentemperatur außerhalb von Ziel ± Hysterese liegt.
*   Abweichung darüber hinaus bis 2 °C: 10 %, bis 5 °C: 20 %, sonst 30 %. Ist es draußen mindestens 15 °C kälter, wird nur halb so weit geöffnet.
*   Ohne gültigen Innenwert (5 Minuten) bleiben die Tore stehen, die Oberfläche warnt.

### Lüftung
*   Öffnet alle aktiven Tore auf 100 % und fährt sie danach auf die vorherige Position zurück.
*   **Kein Kälteschutz: Sie öffnet auch bei Frost.** Im Winter bei Bedarf ausschalten.
*   Ein Befehl für alle Tore oder STOPP beendet die laufende Phase.
*   Nach einem Stromausfall ohne Internet kennt der Pi die Uhrzeit nicht. Die Lüftung pausiert dann, offene Lüftungen werden geschlossen.

### Position
*   Wird aus der Laufzeit berechnet. Bei 0 % und 100 % fährt das Tor 10 s länger in den Endschalter und ist damit kalibriert.
*   Nach einem Abbruch während der Fahrt ist die Position **unbekannt**. Die nächste Fahrt geht zuerst in einen Endschalter.

### Bewässerung
*   Nach 30 Minuten ohne Serverkontakt schaltet der Pi das Wasser ab (einstellbar, 0 = nie). Es bleibt aus, bis es jemand wieder einschaltet.

### Einstellungen
Über „Erweiterte Einstellungen“ im Web. Der Pi übernimmt sie beim nächsten Kontakt, ohne Neustart. Zugangsdaten und Fühler-IDs stehen in der `.env` des Pi, siehe README.

### Einrichtung & Hilfsskripte (`setup/`)
*   `setup_ppp.py`: Richtet die LTE-Verbindung ein (SIM7600).
*   `unlock_sim.py`: Entsperrt die SIM-Karte mit dem PIN.
*   `enable_sensors.sh`: Aktiviert das 1-Wire Interface auf dem Pi.

---

## 🛠 Fehlerbehebung

### Dienste neu starten
Das System läuft auf dem Pi als einziger Hintergrunddienst:
```bash
sudo systemctl restart greenhouse-client.service
```

### Logs einsehen
```bash
# Aktuelle Befehle und Status-Updates fortlaufend anzeigen
journalctl -u greenhouse-client.service -f

# Nur Motor-Bewegungen sehen
journalctl -u greenhouse-client.service -f | grep "Tor"
```

### Position stimmt nicht
Tor im Web einmal ganz **Öffnen** oder **Schließen**. Das fährt immer die volle Laufzeit in den Endschalter, auch wenn die Anzeige schon 0 % oder 100 % zeigt.
