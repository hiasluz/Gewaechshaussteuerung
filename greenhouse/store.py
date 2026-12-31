"""Speichert den Zustand ausfallsicher als JSON-Datei auf dem Pi."""

from __future__ import annotations

import json
import os
from pathlib import Path


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            print(f"[WARNING] Zustandsdatei unlesbar, starte ohne: {error}", flush=True)
            return {}

    def save(self, data: dict) -> None:
        """Schreibt erst daneben und benennt dann um: nie eine halbe Datei."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)
