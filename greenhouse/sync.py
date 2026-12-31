"""Datenaustausch mit dem Server in einem eigenen Thread.

Darf beliebig lange hängen: Regelung, Lüftung und Motorabschaltung laufen im
Hauptthread weiter.
"""

from __future__ import annotations

import threading
import time

import requests

from .controller import Controller, log

TIMEOUT = (5, 10)  # s für Verbindungsaufbau und Antwort
MAX_BACKOFF = 30


class Sync:
    def __init__(self, controller: Controller, url: str, api_key: str, key_in_url: bool = False) -> None:
        self._controller = controller
        self._url = f"{url.rstrip('/')}/sync"
        self._session = requests.Session()
        self._session.headers["X-API-Key"] = api_key
        self._params = {"api_key": api_key} if key_in_url else None
        self._failures = 0
        self.last_success: float | None = None

    def once(self) -> float | None:
        """Ein Austausch; liefert nach einem Fehler die Wartezeit, sonst None."""
        try:
            response = self._session.post(
                self._url, json=self._controller.snapshot, params=self._params, timeout=TIMEOUT
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or "config" not in data:
                raise ValueError("unerwartete Antwort")
        except (requests.RequestException, ValueError) as error:
            self._failures += 1
            if self._failures == 1:
                # Nur die Fehlerart: der Text kann die URL samt Schlüssel enthalten.
                status = getattr(getattr(error, "response", None), "status_code", None)
                log("WARNING", f"Server nicht erreichbar ({type(error).__name__}, HTTP {status})")
            return min(MAX_BACKOFF, 5 * self._failures)
        if self._failures:
            log("INFO", f"Server wieder erreichbar nach {self._failures} Fehlversuchen")
        self._failures = 0
        self.last_success = time.monotonic()
        self._controller.inbox.put(data)
        return None

    def start(self) -> None:
        threading.Thread(target=self._run, name="sync", daemon=True).start()

    def _run(self) -> None:
        while True:
            try:
                delay = self.once()
            except Exception as error:  # noqa: BLE001
                log("ERROR", f"Sync: {error!r}")
                delay = MAX_BACKOFF
            self._wait(delay)

    def _wait(self, delay: float | None) -> None:
        """Prüft das Intervall laufend: fährt ein Tor los, wird sofort schneller abgefragt."""
        start = time.monotonic()
        while time.monotonic() - start < (delay or self._controller.sync_interval):
            time.sleep(0.25)
