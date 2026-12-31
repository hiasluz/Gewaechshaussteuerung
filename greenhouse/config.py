"""Feste Hardware-Belegung und die über das Web einstellbaren Werte."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, fields
from pathlib import Path

# Pinbelegung dieses Pi. Die Umstellung legt die Datei aus dem alten Programm an.
HARDWARE_FILE = Path(__file__).resolve().parent.parent / "hardware.json"

# Relais-Pins (BCM) je Tor: (AUF, ZU). Alle Relais sind Active Low.
# Vorgabe, falls es keine hardware.json gibt.
MOTORS = {
    "GH1_VORNE": (17, 27),
    "GH1_HINTEN": (22, 10),
    "GH2_VORNE": (9, 11),
    "GH2_HINTEN": (18, 23),
    "GH3_VORNE": (13, 19),
    "GH3_HINTEN": (26, 21),
}

# Anzeigenamen wie in der Weboberfläche
GATE_LABELS = {
    "GH1_VORNE": "GH-Süd Tor-Süden",
    "GH1_HINTEN": "GH-Süd Tor-Norden",
    "GH2_VORNE": "GH-Mitte Tor-Süden",
    "GH2_HINTEN": "GH-Mitte Tor-Norden",
    "GH3_VORNE": "GH-Norden Tor-Süden",
    "GH3_HINTEN": "GH-Norden Tor-Norden",
}

SWITCHES = {
    "Bewässerung 1": 20,
    "Bewässerung 2": 16,
    "Bewässerung 3": 12,
    "Zusatz": 25,
}
AUX_SWITCH = "Zusatz"  # schaltet zusätzlich zwischen Haus-WLAN und Hotspot um


def load_hardware(path: Path) -> tuple[dict, dict]:
    """Liest hardware.json. Fehler darin verhindern den Start, statt falsche Pins zu schalten."""
    if not path.exists():
        return MOTORS, SWITCHES
    data = json.loads(path.read_text(encoding="utf-8"))
    motors = {name: tuple(pins) for name, pins in data["motors"].items()}
    switches = dict(data["switches"])
    pins = [pin for pair in motors.values() for pin in pair] + list(switches.values())
    if (
        set(motors) != set(MOTORS)
        or any(len(pair) != 2 for pair in motors.values())
        or any(type(pin) is not int or not 0 <= pin <= 27 for pin in pins)
        or len(set(pins)) != len(pins)
    ):
        raise ValueError(f"Ungültige Pinbelegung in {path}")
    return motors, switches


MOTORS, SWITCHES = load_hardware(HARDWARE_FILE)
WATER_SWITCHES = {name: pin for name, pin in SWITCHES.items() if name != AUX_SWITCH}

TIMEZONE = "Europe/Berlin"
SENSOR_MAX_AGE = 300  # s; ältere Messwerte gelten als Ausfall


@dataclass
class Settings:
    """Werte aus `system_settings`. Ungültige Werte werden ignoriert."""

    target_temp: float = 24.0
    hysteresis: float = 2.0
    runtime_open: float = 135.0
    runtime_close: float = 128.0
    overrun: float = 10.0           # Nachlauf in den Endschalter
    control_interval: float = 180.0  # Abstand zwischen zwei Regelschritten
    interval_fast: float = 2.0
    interval_normal: float = 10.0
    water_offline_minutes: float = 30.0  # 0 = Notabschaltung aus
    latitude: float = 47.86559995
    longitude: float = 7.61452259

    def update(self, values: dict) -> list[str]:
        """Übernimmt Serverwerte und liefert die Namen abgelehnter Werte."""
        rejected = []
        for key, (attr, low, high) in _SERVER_KEYS.items():
            if key not in values:
                continue
            try:
                value = float(values[key])
            except (TypeError, ValueError):
                value = math.nan
            if low <= value <= high:
                setattr(self, attr, value)
            else:
                rejected.append(key)
        return rejected


# Schlüssel in der Datenbank -> (Attribut, Minimum, Maximum)
_SERVER_KEYS = {
    "DEFAULT_TARGET_TEMP": ("target_temp", 5, 45),
    "TEMP_HYSTERESIS": ("hysteresis", 0.5, 10),
    "MOTOR_RUNTIME_OPEN": ("runtime_open", 60, 300),
    "MOTOR_RUNTIME_CLOSE": ("runtime_close", 60, 300),
    "MOTOR_OVERRUN": ("overrun", 0, 30),
    "CONTROL_INTERVAL": ("control_interval", 30, 3600),
    "INTERVAL_FAST": ("interval_fast", 1, 30),
    "INTERVAL_NORMAL": ("interval_normal", 5, 120),
    "WATER_OFFLINE_MINUTES": ("water_offline_minutes", 0, 1440),
    "LOCATION_LAT": ("latitude", -90, 90),
    "LOCATION_LON": ("longitude", -180, 180),
}
assert {a for a, _, _ in _SERVER_KEYS.values()} == {f.name for f in fields(Settings)}
