"""Schaltet alle Relais aus. Läuft nach jedem Ende des Dienstes, auch nach einem Absturz."""

from .hardware import GpioBoard

if __name__ == "__main__":
    GpioBoard().all_off()
    print("[INFO] Relais ausgeschaltet", flush=True)
