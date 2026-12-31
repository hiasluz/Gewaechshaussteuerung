import sys
from types import ModuleType
from unittest.mock import MagicMock

from greenhouse.hardware import GpioBoard


def test_relais_sind_active_low_und_starten_aus(monkeypatch):
    gpio = MagicMock(HIGH=1, LOW=0)
    package = ModuleType("RPi")
    package.GPIO = gpio
    monkeypatch.setitem(sys.modules, "RPi", package)
    monkeypatch.setitem(sys.modules, "RPi.GPIO", gpio)

    board = GpioBoard()
    assert gpio.setup.call_count == 16
    assert all(call.kwargs == {"initial": 1} for call in gpio.setup.call_args_list)

    board.motor("GH1_VORNE", "OPEN")
    # erst ZU (27) aus, dann AUF (17) ein
    assert [call.args for call in gpio.output.call_args_list] == [(27, 1), (17, 0)]
