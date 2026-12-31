"""Temperaturregelung als reine Rechenfunktion."""

from __future__ import annotations

from .config import Settings

COLD_OUTSIDE = 15.0  # °C kälter als innen: beim Öffnen nur halbe Schritte


def step_size(excess: float) -> float:
    """Schrittweite in % nach Abweichung über die Toleranz hinaus."""
    if excess <= 2:
        return 10.0
    if excess <= 5:
        return 20.0
    return 30.0


def decide(
    temp_in: float,
    temp_out: float | None,
    positions: dict[str, float | None],
    settings: Settings,
) -> dict[str, float]:
    """Liefert neue Zielpositionen; leeres Ergebnis heißt: nichts bewegen.

    Jedes Tor rechnet von seiner eigenen Position aus. Deshalb öffnet "zu warm"
    nur und "zu kalt" schließt nur.
    """
    deviation = temp_in - settings.target_temp
    excess = abs(deviation) - settings.hysteresis
    if excess <= 0:
        return {}

    step = step_size(excess)
    opening = deviation > 0
    if opening and temp_out is not None and temp_in - temp_out >= COLD_OUTSIDE:
        step /= 2

    end = 100.0 if opening else 0.0
    targets = {}
    for name, pos in positions.items():
        if pos == end:
            continue
        if pos is None:  # unbekannt: in die gewünschte Richtung kalibrieren
            targets[name] = end
        else:
            targets[name] = min(100.0, pos + step) if opening else max(0.0, pos - step)
    return targets
