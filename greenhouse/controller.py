"""Zentrale Entscheidungslogik.

Vorrang: STOPP > Handbefehl > Lüftung > Automatik. Der Controller läuft nur im
Hauptthread; der Sync-Thread tauscht Daten ausschließlich über `inbox` und
`snapshot` mit ihm aus.
"""

from __future__ import annotations

import queue
import re
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import climate, ventilation
from .config import AUX_SWITCH, GATE_LABELS, MOTORS, SWITCHES, WATER_SWITCHES, Settings
from .gates import GateController
from .hardware import RelayBoard
from .store import Store

AUTO = "AUTO"
MANUAL = "MANUAL"
DONE_IDS_KEPT = 200
FAST_SYNC_SECONDS = 60
MAX_CLOCK_DIFFERENCE = 120  # s

_SINGLE = re.compile(r"(OPEN|CLOSE)_(GH\d_[A-Z]+)")
_PARTIAL_ALL = re.compile(r"PARTIAL_(\d{1,3})")
_PARTIAL_SINGLE = re.compile(r"PARTIAL_(GH\d_[A-Z]+)_(\d{1,3})")


def log(level: str, message: str) -> None:
    print(f"[{level}] {message}", flush=True)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Controller:
    def __init__(
        self,
        board: RelayBoard,
        store: Store,
        clock: Callable[[], float],
        temperatures: Callable[[], tuple[float | None, float | None]],
        utc_now: Callable[[], datetime] = _utc_now,
        time_ok: Callable[[], bool] = lambda: True,
        on_aux_switch: Callable[[bool], None] = lambda on: None,
    ) -> None:
        self._board = board
        self._store = store
        self._clock = clock
        self._temperatures = temperatures
        self._utc_now = utc_now
        self._ntp_ok = time_ok
        self._server_confirmed_time = False
        self._on_aux_switch = on_aux_switch

        state = store.load()
        self.mode = AUTO if state.get("mode") == AUTO else MANUAL
        self.last_action = str(state.get("last_action") or "Keine")
        self.config: dict = state.get("config") or {}
        self.settings = Settings()
        self.settings.update(self.config.get("settings") or {})
        self._done_ids: list[int] = list(state.get("done_ids") or [])
        self._acks: dict[int, dict] = {a["id"]: a for a in state.get("acks") or []}

        # Laufende Lüftung: gemerkte Torpositionen vor dem Öffnen
        self._vent_saved: dict[str, float | None] | None = state.get("vent_saved")
        # Rückfahrt nach der Lüftung, solange sie noch nicht abgeschlossen ist
        self._vent_return: dict[str, float] = state.get("vent_return") or {}
        self._vent_resume = True  # nach einem Neustart unterbrochene Fahrten nachholen
        cancelled = state.get("vent_cancelled_until")
        self._vent_cancelled_until = datetime.fromisoformat(cancelled) if cancelled else None

        self.gates = GateController(
            board, self.settings, clock, self._restore_positions(state), self._save
        )
        self._next_control = clock()
        self._next_vent_check = clock()
        self._last_command = clock()  # nach dem Start zuerst schnell abfragen
        self._last_contact = clock()
        self._had_contact = False
        self._water_cut: set[str] = set()
        self._errors: dict[str, str] = {}
        self.inbox: queue.Queue = queue.Queue()
        self.snapshot: dict = {}
        self._update_snapshot()

    @staticmethod
    def _restore_positions(state: dict) -> dict[str, float | None]:
        """War ein Tor beim Abbruch in Fahrt, ist seine Position unbekannt."""
        moving = state.get("moving") or []
        positions = state.get("positions") or {}
        restored = {}
        for name in MOTORS:
            pos = positions.get(name)
            valid = isinstance(pos, (int, float)) and 0 <= pos <= 100
            restored[name] = float(pos) if valid and name not in moving else None
        return restored

    # --- Hauptschleife ---

    def tick(self) -> None:
        self.gates.tick()
        self._process_inbox()
        self._guarded("Lüftung", self._run_ventilation)
        self._guarded("Automatik", self._run_climate)
        self._run_switches()
        self._update_snapshot()

    def shutdown(self) -> None:
        self.gates.stop()
        self._board.all_off()
        self._save()

    def _guarded(self, name: str, func: Callable[[], None]) -> None:
        """Ein Fehler in einer Regel darf STOPP und Motorabschaltung nicht verhindern."""
        try:
            func()
            self._errors.pop(name, None)
        except Exception as error:  # noqa: BLE001
            if self._errors.get(name) != str(error):
                log("ERROR", f"{name}: {error!r}")
            self._errors[name] = str(error)

    # --- Daten vom Server ---

    def _process_inbox(self) -> None:
        while True:
            try:
                response = self.inbox.get_nowait()
            except queue.Empty:
                return
            self._last_contact = self._clock()
            self._had_contact = True
            self._guarded("Serverantwort", lambda: self._apply_response(response))

    def _apply_response(self, response: dict) -> None:
        for command_id in response.get("acked") or []:
            self._acks.pop(int(command_id), None)
        self._water_cut -= set(response.get("switches_off_ack") or [])

        if "server_time" in response:
            difference = abs(self._utc_now().timestamp() - float(response["server_time"]))
            self._server_confirmed_time = difference <= MAX_CLOCK_DIFFERENCE

        config = response.get("config")
        if isinstance(config, dict) and config != self.config:
            self.config = config
            rejected = self.settings.update(config.get("settings") or {})
            if rejected:
                log("WARNING", f"Ungültige Einstellungen ignoriert: {', '.join(rejected)}")
            log("INFO", "Einstellungen vom Server übernommen")
            self._save()
        for name in MOTORS:
            if not self._enabled(name) and self.gates.busy(name):
                self.gates.stop(name)

        commands = [c for c in response.get("commands") or [] if int(c["id"]) not in self._done_ids]
        stop_at = max((i for i, c in enumerate(commands) if c["command"] == "STOP"), default=0)
        for index, command in enumerate(commands):
            self._handle(command, superseded=index < stop_at)

    def _handle(self, command: dict, superseded: bool) -> None:
        command_id, text = int(command["id"]), str(command["command"])
        # Vor dem Ausführen merken: nach einem Absturz nie doppelt fahren.
        self._done_ids = (self._done_ids + [command_id])[-DONE_IDS_KEPT:]
        self._last_command = self._clock()
        ack = {"id": command_id, "status": "completed", "error": None}
        try:
            if superseded:
                raise ValueError("Durch STOPP ersetzt")
            self.execute(text, command.get("parameters") or {})
            log("INFO", f"Befehl {command_id}: {text}")
        except Exception as error:  # noqa: BLE001
            ack.update(status="failed", error=str(error)[:200])
            log("ERROR", f"Befehl {command_id} ({text}) abgelehnt: {error}")
        self._acks[command_id] = ack
        self._save()

    # --- Befehle ---

    def execute(self, command: str, parameters: dict | None = None) -> None:
        if command == "STOP":
            self.gates.stop()
            self._take_over_all()
            self._note("STOPP")
        elif command == "SET_MODE":
            mode = (parameters or {}).get("mode")
            if mode not in (AUTO, MANUAL):
                raise ValueError(f"Unbekannter Modus: {mode}")
            if mode == MANUAL and self.mode == AUTO and not self._ventilating:
                for name in filter(self._auto, MOTORS):
                    self.gates.stop(name)  # laufende Automatik-Fahrt sofort beenden
            self.mode = mode
            self._next_control = self._clock()
            self._note(f"Modus {mode}")
        elif command == "RESTART":
            pass  # Einstellungen kommen ohnehin mit jeder Serverantwort
        elif command in ("OPEN_ALL", "CLOSE_ALL"):
            self._move_all(100 if command == "OPEN_ALL" else 0, full_run=True)
        elif match := _PARTIAL_ALL.fullmatch(command):
            self._move_all(int(match[1]))
        elif match := _SINGLE.fullmatch(command):
            self._move_single(match[2], 100 if match[1] == "OPEN" else 0, full_run=True)
        elif match := _PARTIAL_SINGLE.fullmatch(command):
            self._move_single(match[1], int(match[2]))
        else:
            raise ValueError(f"Unbekannter Befehl: {command}")

    def _move_all(self, target: int, full_run: bool = False) -> None:
        _check_target(target)
        names = [name for name in MOTORS if self._enabled(name)]
        if not names:
            raise ValueError("Keine aktiven Tore")
        self._take_over_all()
        for name in names:
            self.gates.move_to(name, target, full_run)
        self._note(f"Alle Tore auf {target}%")

    def _move_single(self, name: str, target: int, full_run: bool = False) -> None:
        if name not in MOTORS:
            raise ValueError(f"Unbekanntes Tor: {name}")
        _check_target(target)
        if not self._enabled(name):
            raise ValueError(f"{GATE_LABELS[name]} ist deaktiviert (Wintermodus)")
        # Der Server schaltet Tor-Auto ebenfalls aus; hier gilt es sofort.
        self.config.setdefault("gates", {}).setdefault(name, {})["auto"] = False
        if self._vent_saved is not None:
            self._vent_saved.pop(name, None)
        self._vent_return.pop(name, None)
        self.gates.move_to(name, target, full_run)
        self._note(f"{GATE_LABELS[name]} auf {target}%")

    def _take_over_all(self) -> None:
        """Handbetrieb für alle Tore: Automatik aus, laufende Lüftungsphase entfällt."""
        self.mode = MANUAL
        self._vent_saved = None
        self._vent_return = {}
        phase = self._current_phase()
        if phase:
            self._vent_cancelled_until = phase.end

    def _enabled(self, name: str) -> bool:
        return bool(self._gate_config(name).get("enabled", True))

    def _auto(self, name: str) -> bool:
        return bool(self._gate_config(name).get("auto", True))

    def _gate_config(self, name: str) -> dict:
        return (self.config.get("gates") or {}).get(name) or {}

    def _time_ok(self) -> bool:
        """Zeit gilt als sicher nach NTP-Abgleich oder wenn sie zum Server passt."""
        return self._server_confirmed_time or self._ntp_ok()

    # --- Lüftung ---

    def _current_phase(self) -> ventilation.Phase | None:
        config = self.config.get("ventilation")
        if not config or not self._time_ok():
            return None
        return ventilation.active_phase(
            config, self._utc_now(), self.settings.latitude, self.settings.longitude
        )

    def _run_ventilation(self) -> None:
        now = self._clock()
        if now < self._next_vent_check:
            return
        self._next_vent_check = now + 1
        phase = self._current_phase()
        if phase and self._vent_cancelled_until and self._utc_now() < self._vent_cancelled_until:
            phase = None

        resume, self._vent_resume = self._vent_resume, False
        if resume:
            unfinished = dict.fromkeys(self._vent_saved or {}, 100) if phase else self._vent_return
            for name, target in unfinished.items():
                if self._enabled(name):
                    self.gates.move_to(name, target)
        elif self._vent_return and not any(map(self.gates.busy, self._vent_return)):
            self._vent_return = {}
            self._save()

        if phase and self._vent_saved is None:
            names = [name for name in MOTORS if self._enabled(name)]
            if not names:
                return
            self._vent_saved = {name: self.gates.destination(name) for name in names}
            self._vent_return = {}
            for name in names:
                self.gates.move_to(name, 100)
            self._note(f"Lüftung {phase.name}: Tore öffnen")
        elif not phase and self._vent_saved is not None:
            saved, self._vent_saved = self._vent_saved, None
            # Unbekannte Ausgangslage: schließen ist die sichere Seite.
            self._vent_return = {
                name: 0 if position is None else position
                for name, position in saved.items()
                if self._enabled(name)
            }
            for name, position in self._vent_return.items():
                self.gates.move_to(name, position)
            self._next_control = self._clock() + self.settings.control_interval
            self._note("Lüftung beendet: Tore zurück auf vorherige Position")

    @property
    def _ventilating(self) -> bool:
        return self._vent_saved is not None or bool(self._vent_return)

    # --- Automatik ---

    def _run_climate(self) -> None:
        now = self._clock()
        if self.mode != AUTO or self._ventilating or now < self._next_control:
            return
        names = [name for name in MOTORS if self._enabled(name) and self._auto(name)]
        if not names or any(self.gates.busy(name) for name in names):
            return
        temp_in, temp_out = self._temperatures()
        if temp_in is None:
            return
        self._next_control = now + self.settings.control_interval
        positions = {name: self.gates.position(name) for name in names}
        targets = climate.decide(temp_in, temp_out, positions, self.settings)
        for name, target in targets.items():
            self.gates.move_to(name, target)
        if targets:
            verb = "öffnen" if temp_in > self.settings.target_temp else "schließen"
            self._note(f"AUTO bei {temp_in}°C: {len(targets)} Tore {verb}")

    # --- Bewässerung und Zusatz ---

    def _run_switches(self) -> None:
        if not self._had_contact:
            return  # nach dem Start nie nach altem Stand Wasser einschalten
        limit = self.settings.water_offline_minutes * 60
        offline = limit > 0 and self._clock() - self._last_contact > limit
        for item in self.config.get("switches") or []:
            name, on = item.get("name"), bool(item.get("on"))
            if name not in SWITCHES:
                continue
            if name in WATER_SWITCHES:
                if offline and on and name not in self._water_cut:
                    self._water_cut.add(name)
                    log("WARNING", f"{name}: kein Serverkontakt, Wasser wird abgeschaltet")
                    self._note(f"{name} abgeschaltet (kein Serverkontakt)")
                on = on and name not in self._water_cut
            self._board.switch(name, on)
            if name == AUX_SWITCH:
                self._on_aux_switch(on)

    # --- Status ---

    def _note(self, text: str) -> None:
        self.last_action = f"{text} um {self._utc_now().astimezone(ventilation.LOCAL):%H:%M}"
        log("INFO", text)
        self._save()

    def _alerts(self) -> list[str]:
        temp_in, _ = self._temperatures()
        alerts = [f"{name}: {error}" for name, error in self._errors.items()]
        if temp_in is None:
            alerts.append("Innenfühler liefert keine Werte, Automatik steht")
        if not self._time_ok():
            alerts.append("Uhrzeit unsicher, zeitgesteuerte Lüftung pausiert")
        return alerts

    def _update_snapshot(self) -> None:
        temp_in, temp_out = self._temperatures()
        busy = self.gates.busy()
        self.snapshot = {
            "mode": self.mode,
            "last_action": self.last_action,
            "temp_indoor": temp_in,
            "temp_outdoor": temp_out,
            "is_busy": busy,
            "ventilating": self._vent_saved is not None,
            "alerts": self._alerts(),
            "gates": {
                name: {
                    "position": None if pos is None else round(pos),
                    "moving": self.gates.moving(name),
                }
                for name, pos in self.gates.positions().items()
            },
            "acks": list(self._acks.values()),
            "switches_off": sorted(self._water_cut),
        }

    @property
    def sync_interval(self) -> float:
        recent = self._clock() - self._last_command < FAST_SYNC_SECONDS
        active = recent or self.gates.busy() or self._acks
        return self.settings.interval_fast if active else self.settings.interval_normal

    def _save(self) -> None:
        cancelled = self._vent_cancelled_until
        try:
            self._store.save({
                "mode": self.mode,
                "last_action": self.last_action,
                "positions": self.gates.positions(),
                "moving": [name for name in MOTORS if self.gates.moving(name)],
                "vent_saved": self._vent_saved,
                "vent_return": self._vent_return,
                "vent_cancelled_until": cancelled.isoformat() if cancelled else None,
                "done_ids": self._done_ids,
                "acks": list(self._acks.values()),
                "config": self.config,
            })
            self._errors.pop("Speichern", None)
        except OSError as error:
            # Eine volle SD-Karte darf STOPP und Motorabschaltung nicht verhindern.
            self._errors["Speichern"] = str(error)
            log("ERROR", f"Zustand nicht gespeichert: {error}")


def _check_target(target: int) -> None:
    if not 0 <= target <= 100:
        raise ValueError(f"Ungültige Zielposition: {target}%")
