import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from greenhouse.config import MOTORS  # noqa: E402
from greenhouse.controller import Controller  # noqa: E402
from greenhouse.hardware import FakeBoard  # noqa: E402
from greenhouse.store import Store  # noqa: E402

NIGHT = datetime(2026, 1, 15, 1, 0, tzinfo=timezone.utc)


class Pi:
    """Simulierter Pi: eigene Uhr, eigene Relais und die *reale* Torstellung."""

    def __init__(self, path, now=NIGHT):
        self.path = path
        self.mono = 1000.0
        self.now = now
        self.temps = (None, None)
        self.time_ok = True
        self.real = {name: 0.0 for name in MOTORS}
        self.next_id = 0
        self.config = {
            "settings": {"MOTOR_RUNTIME_OPEN": 135, "MOTOR_RUNTIME_CLOSE": 128},
            "gates": {name: {"auto": True, "enabled": True} for name in MOTORS},
            "ventilation": {},
            "switches": [],
        }
        self.boot()

    def boot(self):
        self.board = FakeBoard()
        self.c = Controller(
            self.board, Store(self.path), clock=lambda: self.mono,
            temperatures=lambda: self.temps, utc_now=lambda: self.now,
            time_ok=lambda: self.time_ok,
        )

    def crash(self):
        """Stromausfall: kein Aufräumen, Relais fallen ab."""
        self.boot()

    def run(self, seconds, dt=0.1):
        for _ in range(round(seconds / dt)):
            self.c.tick()
            for name in MOTORS:
                direction = self.board.direction(name)
                if direction:
                    delta = dt / 135 * 100 if direction == "OPEN" else -dt / 128 * 100
                    self.real[name] = min(100.0, max(0.0, self.real[name] + delta))
            self.mono += dt
            self.now += timedelta(seconds=dt)

    def server(self, *commands, **extra):
        items = []
        for command in commands:
            self.next_id += 1
            name, params = command if isinstance(command, tuple) else (command, None)
            items.append({"id": self.next_id, "command": name, "parameters": params})
        self.c.inbox.put({"commands": items, "config": copy.deepcopy(self.config), **extra})
        return items

    def calibrate(self, position=0):
        """Alle Tore bekannt auf 0 oder 100 fahren und auf MANUELL stehen lassen."""
        self.server("CLOSE_ALL" if position == 0 else "OPEN_ALL")
        self.run(150)
        assert set(self.c.gates.positions().values()) == {float(position)}

    def positions(self):
        return self.c.gates.positions()


@pytest.fixture
def pi(tmp_path):
    return Pi(tmp_path / "state.json")
