"""Umschaltung zwischen Haus-WLAN und Hotspot über den Schalter "Zusatz"."""

from __future__ import annotations

import os
import subprocess
import threading
import time

from .controller import log

RETRY_AFTER = 300


class WlanSwitch:
    """`request()` kehrt sofort zurück; nmcli läuft in einem eigenen Thread."""

    def __init__(self, hotspot_when_on: bool) -> None:
        self._hotspot_when_on = hotspot_when_on
        self._wanted: bool | None = None  # True = Hotspot
        self._event = threading.Event()
        threading.Thread(target=self._run, name="wlan", daemon=True).start()

    def request(self, switch_on: bool) -> None:
        hotspot = switch_on == self._hotspot_when_on
        if hotspot != self._wanted:
            self._wanted = hotspot
            self._event.set()

    def _run(self) -> None:
        applied = None
        while True:
            self._event.wait(timeout=RETRY_AFTER)
            self._event.clear()
            wanted = self._wanted
            if wanted is None or wanted == applied:
                continue
            try:
                if self._apply(wanted):
                    applied = wanted
            except Exception as error:  # noqa: BLE001
                log("ERROR", f"WLAN-Umschaltung: {error!r}")

    @staticmethod
    def _apply(hotspot: bool) -> bool:
        if hotspot:
            target = os.getenv("WIFI_SSID_HOTSPOT")
            args = ["up", target]
        else:
            target = os.getenv("WIFI_UUID")
            args = ["up", "uuid", target]
        if not target:
            log("WARNING", "WLAN-Umschaltung: Ziel fehlt in .env")
            return True  # ohne Konfiguration hilft kein neuer Versuch
        home = os.getenv("WIFI_SSID_HOME")
        if hotspot and home:
            _nmcli("down", home)
            time.sleep(1)
        ok = _nmcli(*args)
        log("INFO" if ok else "ERROR", f"{'Hotspot' if hotspot else 'Haus-WLAN'}: {'aktiv' if ok else 'Fehler'}")
        return ok


def _nmcli(*args: str) -> bool:
    command = ["sudo", "-n", "nmcli", "connection", *args]
    return subprocess.run(command, capture_output=True, timeout=120).returncode == 0
