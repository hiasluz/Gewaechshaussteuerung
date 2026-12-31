"""Relais-Zugriff. Nur hier werden GPIO-Pins geschaltet."""

from __future__ import annotations

from .config import MOTORS, SWITCHES

OPEN = "OPEN"
CLOSE = "CLOSE"


class RelayBoard:
    """Gemeinsame Logik; Unterklassen schalten einen einzelnen Pin."""

    def _write(self, pin: int, on: bool) -> None:
        raise NotImplementedError

    def motor(self, name: str, direction: str | None) -> None:
        """Schaltet AUF, ZU oder (None) aus. Die Gegenrichtung geht immer zuerst aus."""
        pin_open, pin_close = MOTORS[name]
        if direction != OPEN:
            self._write(pin_open, False)
        if direction != CLOSE:
            self._write(pin_close, False)
        if direction == OPEN:
            self._write(pin_open, True)
        elif direction == CLOSE:
            self._write(pin_close, True)

    def switch(self, name: str, on: bool) -> None:
        self._write(SWITCHES[name], on)

    def motors_off(self) -> None:
        for name in MOTORS:
            self.motor(name, None)

    def all_off(self) -> None:
        self.motors_off()
        for name in SWITCHES:
            self.switch(name, False)


class GpioBoard(RelayBoard):
    def __init__(self) -> None:
        import RPi.GPIO as GPIO

        self._gpio = GPIO
        GPIO.setwarnings(False)
        GPIO.setmode(GPIO.BCM)
        pins = [p for pair in MOTORS.values() for p in pair] + list(SWITCHES.values())
        for pin in pins:
            GPIO.setup(pin, GPIO.OUT, initial=GPIO.HIGH)  # HIGH = Relais aus

    def _write(self, pin: int, on: bool) -> None:
        self._gpio.output(pin, self._gpio.LOW if on else self._gpio.HIGH)


class FakeBoard(RelayBoard):
    """Simulierte Relais für Tests und für den Betrieb ohne Raspberry Pi."""

    def __init__(self, verbose: bool = False) -> None:
        self.on: set[int] = set()
        self.verbose = verbose

    def _write(self, pin: int, on: bool) -> None:
        if self.verbose and on != (pin in self.on):
            print(f"[SIM] Pin {pin} {'EIN' if on else 'aus'}", flush=True)
        (self.on.add if on else self.on.discard)(pin)
        for name, (pin_open, pin_close) in MOTORS.items():
            assert not {pin_open, pin_close} <= self.on, f"{name}: AUF und ZU gleichzeitig!"

    def direction(self, name: str) -> str | None:
        pin_open, pin_close = MOTORS[name]
        return OPEN if pin_open in self.on else CLOSE if pin_close in self.on else None
