"""Liest die DS18B20-Fühler direkt aus dem Kernel, in einem eigenen Thread.

Die Zuordnung innen/außen kommt nur aus den festen IDs in der `.env`. Sie wird
nie geraten, sonst könnte der Außenfühler die Regelung übernehmen.
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from .config import SENSOR_MAX_AGE

W1_PATH = Path("/sys/bus/w1/devices")
READ_INTERVAL = 30
POWER_ON_VALUE = 85.0  # meldet der DS18B20 nach einem Spannungseinbruch


def parse(raw: str) -> float | None:
    """Wertet `w1_slave` aus; None bei Prüfsummenfehler oder unsinnigem Wert."""
    match = re.search(r"t=(-?\d+)", raw)
    if "YES" not in raw or not match:
        return None
    value = int(match[1]) / 1000
    if value == POWER_ON_VALUE or not -40 <= value <= 80:
        return None
    return round(value, 1)


class Sensors:
    def __init__(self, indoor_id: str, outdoor_id: str, base: Path = W1_PATH, clock=time.monotonic) -> None:
        self._ids = [self._normalize(indoor_id), self._normalize(outdoor_id)]
        self._base = base
        self._clock = clock
        self._values: list[tuple[float, float] | None] = [None, None]  # (Wert, Zeit)

    @staticmethod
    def _normalize(sensor_id: str) -> str:
        sensor_id = (sensor_id or "").strip().lower()
        return sensor_id if not sensor_id or sensor_id.startswith("28-") else f"28-{sensor_id}"

    def available(self) -> list[str]:
        return sorted(path.name for path in self._base.glob("28-*"))

    def read_once(self) -> None:
        for index, sensor_id in enumerate(self._ids):
            if not sensor_id:
                continue
            try:
                value = parse((self._base / sensor_id / "w1_slave").read_text())
            except OSError:
                value = None
            if value is not None:
                self._values[index] = (value, self._clock())

    def temperatures(self) -> tuple[float | None, float | None]:
        now = self._clock()
        indoor, outdoor = (
            entry[0] if entry and now - entry[1] <= SENSOR_MAX_AGE else None
            for entry in self._values
        )
        return indoor, outdoor

    def start(self) -> None:
        if not all(self._ids):
            print(
                "[WARNING] SENSOR_ID_INDOOR/SENSOR_ID_OUTDOOR fehlen in .env. "
                f"Gefundene Fühler: {', '.join(self.available()) or 'keine'}",
                flush=True,
            )
        threading.Thread(target=self._run, name="sensors", daemon=True).start()

    def _run(self) -> None:
        while True:
            try:
                self.read_once()
            except Exception as error:  # noqa: BLE001
                print(f"[ERROR] Fühler: {error!r}", flush=True)
            time.sleep(READ_INTERVAL)
