"""Startpunkt des Dienstes auf dem Raspberry Pi."""

from __future__ import annotations

import os
import signal
import socket
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from .controller import Controller, log
from .hardware import FakeBoard, GpioBoard
from .network import WlanSwitch
from .sensors import Sensors
from .store import Store
from .sync import Sync

ROOT = Path(__file__).resolve().parent.parent
TICK_IDLE = 1.0
TICK_MOVING = 0.1
NTP_FLAG = Path("/run/systemd/timesync/synchronized")


def _flag(name: str) -> bool:
    return os.getenv(name, "0").strip().lower() in ("1", "true", "ja", "yes")


def notify_systemd(message: str) -> None:
    address = os.getenv("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.sendto(message.encode(), address)


def main() -> int:
    load_dotenv(ROOT / ".env")
    api_url, api_key = os.getenv("API_URL"), os.getenv("API_KEY")
    if not api_url or not api_key:
        log("ERROR", "API_URL oder API_KEY fehlt in .env")
        return 1

    simulated = _flag("GREENHOUSE_SIMULATE")
    board = FakeBoard(verbose=True) if simulated else GpioBoard()
    sensors = Sensors(os.getenv("SENSOR_ID_INDOOR", ""), os.getenv("SENSOR_ID_OUTDOOR", ""),
                      base=Path(os.getenv("W1_PATH", "/sys/bus/w1/devices")))
    # Der Pi hat keine Uhr mit Batterie: nach Stromausfall ist die Zeit erst
    # nach dem Abgleich über das Internet verlässlich.
    time_ok = (lambda: True) if simulated else NTP_FLAG.exists
    aux = (lambda on: None) if simulated else WlanSwitch(_flag("ZUSATZ_AN_IST_HOTSPOT")).request
    controller = Controller(
        board,
        Store(os.getenv("STATE_FILE") or ROOT / "state" / "state.json"),
        clock=time.monotonic,
        temperatures=sensors.temperatures,
        time_ok=time_ok,
        on_aux_switch=aux,
    )

    stopping = False

    def request_stop(_signal, _frame) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    sensors.start()
    Sync(controller, api_url, api_key, key_in_url=_flag("API_KEY_IN_URL")).start()
    log("INFO", f"Gestartet, Modus {controller.mode}{' (SIMULATION)' if simulated else ''}")
    notify_systemd("READY=1")

    try:
        while not stopping:
            controller.tick()
            notify_systemd("WATCHDOG=1")
            time.sleep(TICK_MOVING if controller.gates.busy() else TICK_IDLE)
    finally:
        # Zuerst die Relais, danach alles, was noch schiefgehen könnte.
        board.motors_off()
        controller.shutdown()
        log("INFO", "Beendet, alle Relais aus")
    return 0


if __name__ == "__main__":
    sys.exit(main())
