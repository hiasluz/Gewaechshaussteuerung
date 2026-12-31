"""Motorfahrt der Tore ohne Blockieren.

`tick()` wird laufend aufgerufen und schaltet die Relais nach Zeit. Die Position
ist 0-100 % oder None (unbekannt, z. B. nach Stromausfall während der Fahrt).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .config import MOTORS, Settings
from .hardware import CLOSE, OPEN, RelayBoard

DEAD_TIME = 0.5   # s Pause nach jedem Abschalten, bevor ein Motor wieder anläuft
TOLERANCE = 1.0   # % Abweichung, für die sich keine Fahrt lohnt


@dataclass
class _Move:
    direction: str
    start_time: float
    start_pos: float | None
    travel_time: float   # s für 100 % Weg
    duration: float      # s bis zum Abschalten
    end_stop: bool       # fährt bis in den Endschalter und kalibriert damit

    def position(self, now: float) -> float | None:
        if self.start_pos is None:
            return None
        delta = (now - self.start_time) / self.travel_time * 100
        pos = self.start_pos + (delta if self.direction == OPEN else -delta)
        return min(100.0, max(0.0, pos))


class _Gate:
    def __init__(self, position: float | None) -> None:
        self.position = position
        self.target: float | None = None
        self.full_run = False
        self.move: _Move | None = None
        self.not_before = 0.0


class GateController:
    def __init__(
        self,
        board: RelayBoard,
        settings: Settings,
        clock: Callable[[], float],
        positions: dict[str, float | None] | None = None,
        on_change: Callable[[], None] = lambda: None,
    ) -> None:
        self._board = board
        self._settings = settings
        self._clock = clock
        self._on_change = on_change  # speichert; läuft VOR dem Einschalten
        positions = positions or {}
        self._gates = {name: _Gate(positions.get(name)) for name in MOTORS}

    # --- Abfragen ---

    def position(self, name: str) -> float | None:
        gate = self._gates[name]
        return gate.move.position(self._clock()) if gate.move else gate.position

    def positions(self) -> dict[str, float | None]:
        return {name: self.position(name) for name in self._gates}

    def destination(self, name: str) -> float | None:
        """Ziel der laufenden Fahrt, sonst die aktuelle Position."""
        gate = self._gates[name]
        return gate.target if gate.target is not None else gate.position

    def moving(self, name: str) -> str | None:
        move = self._gates[name].move
        return move.direction if move else None

    def busy(self, name: str | None = None) -> bool:
        gates = [self._gates[name]] if name else self._gates.values()
        return any(g.move or g.target is not None for g in gates)

    # --- Befehle ---

    def move_to(self, name: str, target: float, full_run: bool = False) -> None:
        """Fährt zur Zielposition. `full_run` fährt volle Laufzeit in den Endschalter."""
        if not 0 <= target <= 100:
            raise ValueError(f"Ungültige Zielposition: {target}")
        if full_run and target not in (0, 100):
            raise ValueError("Volle Fahrt geht nur nach 0 % oder 100 %")
        gate = self._gates[name]
        if gate.move:
            self._halt(gate, name)
        gate.target = float(target)
        gate.full_run = full_run
        self._start_if_ready(name, gate)

    def stop(self, name: str | None = None) -> None:
        changed = False
        for gate_name in [name] if name else list(self._gates):
            gate = self._gates[gate_name]
            changed = changed or gate.move is not None or gate.target is not None
            gate.target = None
            gate.full_run = False
            if gate.move:
                self._halt(gate, gate_name)
            else:
                self._board.motor(gate_name, None)
        if changed:
            self._on_change()

    def tick(self) -> None:
        now = self._clock()
        for name, gate in self._gates.items():
            if gate.move and now - gate.move.start_time >= gate.move.duration:
                self._finish(name, gate)
            if gate.move is None and gate.target is not None:
                self._start_if_ready(name, gate)

    # --- intern ---

    def _halt(self, gate: _Gate, name: str) -> None:
        self._board.motor(name, None)
        now = self._clock()
        gate.position = gate.move.position(now)
        gate.move = None
        gate.not_before = now + DEAD_TIME

    def _finish(self, name: str, gate: _Gate) -> None:
        end_stop, direction = gate.move.end_stop, gate.move.direction
        self._halt(gate, name)
        if end_stop:
            gate.position = 100.0 if direction == OPEN else 0.0
        # Nach einer Referenzfahrt bleibt das eigentliche Zwischenziel bestehen.
        if not end_stop or gate.target == gate.position:
            gate.target = None
            gate.full_run = False
        self._on_change()

    def _start_if_ready(self, name: str, gate: _Gate) -> None:
        now = self._clock()
        if now < gate.not_before:
            return
        move = self._plan(gate, now)
        if move is None:
            gate.target = None
            gate.full_run = False
            return
        gate.move = move
        self._on_change()
        gate.move.start_time = self._clock()  # Speichern zählt nicht zur Laufzeit
        self._board.motor(name, move.direction)

    def _plan(self, gate: _Gate, now: float) -> _Move | None:
        s = self._settings
        pos, target = gate.position, gate.target
        if pos is None and target not in (0, 100):
            target = 0.0 if target < 50 else 100.0  # erst Referenzfahrt
        elif pos is not None and not gate.full_run:
            at_end = target in (0, 100)
            if pos == target or (not at_end and abs(target - pos) < TOLERANCE):
                return None

        if target in (0, 100):
            direction = OPEN if target == 100 else CLOSE
        else:
            direction = OPEN if target > pos else CLOSE
        travel_time = s.runtime_open if direction == OPEN else s.runtime_close
        full = pos is None or gate.full_run
        duration = travel_time * (1.0 if full else abs(target - pos) / 100)
        end_stop = target in (0, 100)
        if end_stop:
            duration += s.overrun
        return _Move(direction, now, pos, travel_time, duration, end_stop)
