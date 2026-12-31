import importlib.util
import json
from pathlib import Path

import pytest

from greenhouse.config import MOTORS, SWITCHES, load_hardware

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pi_install", ROOT / "setup" / "pi_install.py")
pi_install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pi_install)

OLD = """
import RPi.GPIO as GPIO
SENSOR_ID_INDOOR = "abc"
SENSOR_ID_OUTDOOR = ""
MOTORS = {motors}
GPIO_SWITCHES = {switches}
GPIO.setmode(GPIO.BCM)
"""


def old_program(tmp_path, **changes):
    motors = {**{name: list(pins) for name, pins in MOTORS.items()}, **changes}
    path = tmp_path / "greenhouse_web.py"
    path.write_text(OLD.format(motors=motors, switches=SWITCHES), encoding="utf-8")
    return pi_install.read_old_values(path)


def test_abweichende_pins_werden_vom_pi_uebernommen(tmp_path):
    values = old_program(tmp_path, GH3_HINTEN=[24, 5])
    assert values["SENSOR_ID_INDOOR"] == "abc"
    path = tmp_path / "hardware.json"
    path.write_text(json.dumps(pi_install.hardware_from(values)), encoding="utf-8")
    motors, switches = load_hardware(path)
    assert motors == {**MOTORS, "GH3_HINTEN": (24, 5)}
    assert switches == SWITCHES


@pytest.mark.parametrize("pins", [[17, 5], [24], [24, 99], ["24", 5]])
def test_unsinnige_pins_werden_abgelehnt(tmp_path, pins):
    with pytest.raises(pi_install.Abort):
        pi_install.hardware_from(old_program(tmp_path, GH3_HINTEN=pins))
    path = tmp_path / "hardware.json"
    path.write_text(json.dumps({"motors": {**MOTORS, "GH3_HINTEN": pins}, "switches": SWITCHES}))
    with pytest.raises(ValueError):
        load_hardware(path)
