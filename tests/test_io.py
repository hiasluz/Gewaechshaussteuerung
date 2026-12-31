import requests

from greenhouse.config import Settings
from greenhouse.sensors import Sensors, parse
from greenhouse.store import Store
from greenhouse.sync import Sync

OK = "aa : crc=aa YES\naa t={}\n"


def test_fuehlerwerte():
    assert parse(OK.format(21437)) == 21.4
    assert parse(OK.format(-3500)) == -3.5
    assert parse(OK.format(85000)) is None
    assert parse(OK.format(21437).replace("YES", "NO")) is None
    assert parse("") is None


def test_b7_fuehler_werden_nie_vertauscht_und_veralten(tmp_path):
    (tmp_path / "28-out").mkdir()
    (tmp_path / "28-out" / "w1_slave").write_text(OK.format(3000))
    now = [0.0]
    sensors = Sensors("in", "28-out", base=tmp_path, clock=lambda: now[0])
    sensors.read_once()
    assert sensors.temperatures() == (None, 3.0)
    now[0] = 301
    assert sensors.temperatures() == (None, None)


def test_unlesbarer_zustand_ist_kein_absturz(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"mode": "AU')
    assert Store(path).load() == {}


def test_unsinnige_einstellungen_werden_ignoriert():
    settings = Settings()
    rejected = settings.update({"MOTOR_RUNTIME_OPEN": 5, "TEMP_HYSTERESIS": "x", "DEFAULT_TARGET_TEMP": "22"})
    assert rejected == ["TEMP_HYSTERESIS", "MOTOR_RUNTIME_OPEN"]
    assert (settings.runtime_open, settings.hysteresis, settings.target_temp) == (135, 2, 22)


def test_a10_serverausfall_blockiert_nicht_und_verraet_keinen_schluessel(pi, monkeypatch, capsys):
    sync = Sync(pi.c, "http://x.invalid/api", "GEHEIM", key_in_url=True)

    def fail(url, **kwargs):
        raise requests.ConnectionError(f"{url}?api_key=GEHEIM")

    monkeypatch.setattr(sync._session, "post", fail)
    assert [sync.once() for _ in range(3)] == [5, 10, 15]
    assert "GEHEIM" not in capsys.readouterr().out
    assert pi.c.inbox.empty()


def test_abfrage_wird_schnell_sobald_ein_tor_faehrt(pi):
    pi.calibrate(0)
    pi.server()
    pi.run(120)
    pi.c.inbox.put({"acked": [a["id"] for a in pi.c.snapshot["acks"]], "config": pi.config})
    pi.run(1)
    assert pi.c.sync_interval == 10
    pi.temps = (40.0, 35.0)
    pi.server(("SET_MODE", {"mode": "AUTO"}))
    pi.run(1)
    assert pi.c.sync_interval == 2
