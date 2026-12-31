import copy
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from greenhouse import ventilation
from greenhouse.config import MOTORS, Settings

GATE = "GH1_VORNE"
AUTO = ("SET_MODE", {"mode": "AUTO"})
MANUAL = ("SET_MODE", {"mode": "MANUAL"})
WINTER_1255 = datetime(2026, 1, 15, 10, 55, tzinfo=timezone.utc)  # 11:55 MEZ


# --- Modus und Automatik ---

def test_a1_manuell_schaltet_automatik_ab(pi):
    pi.calibrate(100)
    pi.temps = (5.0, 0.0)  # viel zu kalt, Tor-Auto überall an
    pi.run(1200)
    assert set(pi.real.values()) == {100.0}


def test_auto_bewegt_nur_tore_mit_tor_auto(pi):
    pi.calibrate(0)
    pi.config["gates"][GATE]["auto"] = False
    pi.config["gates"]["GH1_HINTEN"]["enabled"] = False
    pi.temps = (35.0, 30.0)
    pi.server(AUTO)
    pi.run(100)
    assert pi.real[GATE] == 0 and pi.real["GH1_HINTEN"] == 0
    assert pi.real["GH2_VORNE"] > 20


def test_b3_zu_warm_schliesst_nie_ein_tor(pi):
    pi.calibrate(0)
    pi.server("OPEN_GH1_VORNE")
    pi.run(150)
    pi.config["gates"][GATE]["auto"] = True
    pi.temps = (35.0, 30.0)
    pi.server(AUTO)
    for _ in range(100):
        pi.run(10)
        assert pi.real[GATE] == 100
    assert set(pi.real.values()) == {100.0}


def test_b4_wartezeit_zwischen_regelschritten(pi):
    pi.calibrate(0)
    pi.temps = (27.0, 25.0)  # 1° über Toleranz: 10%-Schritte
    pi.server(AUTO)
    pi.run(170)
    assert pi.real[GATE] == pytest.approx(10, abs=1)
    pi.run(60)
    assert pi.real[GATE] == pytest.approx(20, abs=1)


@pytest.mark.parametrize("temp_in,temp_out,expected", [
    (27, 20, 10), (30, 20, 20), (35, 25, 30), (35, 0, 15), (25, 0, None),
])
def test_b5_schritt_folgt_abweichung_vom_ziel(temp_in, temp_out, expected):
    from greenhouse.climate import decide
    assert decide(temp_in, temp_out, {"X": 0.0}, Settings()).get("X") == expected


def test_b7_ohne_innenfuehler_bewegt_automatik_nichts(pi):
    pi.calibrate(0)
    pi.temps = (None, 35.0)
    pi.server(AUTO)
    pi.run(600)
    assert set(pi.real.values()) == {0.0}
    assert any("Innenfühler" in alert for alert in pi.c.snapshot["alerts"])


def test_b8_modus_ueberlebt_neustart(pi):
    pi.server(AUTO)
    pi.run(1)
    pi.crash()
    assert pi.c.mode == "AUTO"


def test_auto_auf_manuell_stoppt_laufende_automatikfahrt(pi):
    pi.calibrate(0)
    pi.temps = (40.0, 35.0)
    pi.server(AUTO)
    pi.run(10)
    assert pi.board.on
    pi.server(MANUAL)
    pi.run(0.1)
    assert not pi.board.on


def test_einzelbefehl_nimmt_nur_dieses_tor_aus_der_automatik(pi):
    pi.server(AUTO)
    pi.run(1)
    pi.server("PARTIAL_GH1_VORNE_40")
    pi.run(1)
    assert pi.c.mode == "AUTO"
    assert not pi.c._auto(GATE) and pi.c._auto("GH2_VORNE")


# --- Befehle ---

def test_a9_befehl_laeuft_nicht_doppelt_und_wird_bis_zur_bestaetigung_gemeldet(pi):
    pi.calibrate(0)
    items = pi.server("PARTIAL_40")
    pi.run(70)
    pi.server("PARTIAL_60")
    pi.run(40)
    pi.crash()
    pi.c.inbox.put({"commands": items, "config": copy.deepcopy(pi.config)})  # Quittung ging verloren
    pi.run(30)
    assert pi.positions()[GATE] == pytest.approx(60, abs=1)
    assert items[0]["id"] in [a["id"] for a in pi.c.snapshot["acks"]]
    pi.c.inbox.put({"commands": [], "acked": [items[0]["id"]], "config": copy.deepcopy(pi.config)})
    pi.run(0.1)
    assert items[0]["id"] not in [a["id"] for a in pi.c.snapshot["acks"]]


def test_stopp_verwirft_befehle_davor(pi):
    pi.server("OPEN_ALL", "STOP")
    pi.run(5)
    assert not pi.board.on
    assert [a["status"] for a in pi.c.snapshot["acks"]] == ["failed", "completed"]


def test_wintermodus_faehrt_nie(pi):
    pi.calibrate(0)
    pi.config["gates"][GATE]["enabled"] = False
    pi.server("OPEN_ALL", "OPEN_GH1_VORNE")
    pi.run(150)
    assert pi.real[GATE] == 0 and pi.real["GH2_VORNE"] == 100


# --- Lüftung ---

def _vor_mittag(pi):
    pi.config["ventilation"] = {"midday": True}
    pi.now = WINTER_1255


def test_a2_b2_lueftung_endet_ohne_internet_und_stellt_zustand_her(pi):
    _vor_mittag(pi)
    pi.server("PARTIAL_40")
    pi.run(240)  # ab hier kommt nichts mehr vom Server
    pi.run(600)
    assert set(pi.real.values()) == {100.0}
    pi.run(1200)
    for name in MOTORS:
        assert pi.real[name] == pytest.approx(40, abs=2)
    assert pi.c.mode == "MANUAL"


def test_b1_automatik_schliesst_nicht_waehrend_der_lueftung(pi):
    pi.calibrate(0)
    _vor_mittag(pi)
    pi.temps = (5.0, 0.0)
    pi.server(AUTO)
    pi.run(300 + 150)
    for _ in range(100):
        pi.run(10)
        assert set(pi.real.values()) == {100.0}
    pi.run(400)
    assert set(pi.real.values()) == {0.0}
    assert pi.c.mode == "AUTO"


@pytest.mark.parametrize("offline_minutes", [1, 60])
def test_a2_neustart_waehrend_der_lueftung(pi, offline_minutes):
    from datetime import timedelta
    pi.calibrate(0)
    _vor_mittag(pi)
    pi.server()
    pi.run(300 + 60)  # Tore öffnen noch
    pi.now += timedelta(minutes=offline_minutes)
    pi.crash()
    pi.run(200)
    assert set(pi.real.values()) == ({100.0} if offline_minutes == 1 else {0.0})
    pi.run(1500)
    assert set(pi.real.values()) == {0.0}


def test_neustart_waehrend_der_rueckfahrt(pi):
    pi.calibrate(0)
    _vor_mittag(pi)
    pi.server()
    pi.run(300 + 1200 + 40)
    assert 0 < pi.real[GATE] < 100
    pi.crash()
    pi.run(200)
    assert set(pi.real.values()) == {0.0}


def test_neustart_mit_unsicherer_uhr_schliesst_nach_lueftung(pi):
    pi.calibrate(0)
    _vor_mittag(pi)
    pi.server()
    pi.run(300 + 200)
    pi.time_ok = False
    pi.crash()
    pi.run(200)
    assert set(pi.real.values()) == {0.0}


def test_handbefehl_beendet_die_lueftungsphase(pi):
    pi.calibrate(0)
    _vor_mittag(pi)
    pi.server()
    pi.run(300 + 200)
    pi.server("CLOSE_ALL")
    pi.run(200)
    pi.crash()
    for _ in range(120):
        pi.run(10)
        assert set(pi.real.values()) == {0.0}


@pytest.mark.parametrize("day", [(2026, 1, 15), (2026, 7, 15), (2026, 3, 29), (2026, 10, 25)])
def test_b6_mittag_ist_zwoelf_uhr_ortszeit(day):
    config = {"midday": True, "custom": [{"name": "x", "start": "14:00:00", "end": "14:30:00"}]}
    midday, custom = ventilation.phases_for_day(config, datetime(*day).date(), 47.8, 7.6)
    berlin = ZoneInfo("Europe/Berlin")
    assert midday.start.astimezone(berlin).strftime("%H:%M") == "12:00"
    assert custom.end.astimezone(berlin).strftime("%H:%M") == "14:30"


def test_phase_ueber_mitternacht_laeuft_weiter():
    config = {"custom": [{"name": "Nacht", "start": "23:30", "end": "00:30"}]}
    after_midnight = datetime(2026, 1, 15, 23, 15, tzinfo=timezone.utc)  # 00:15 MEZ
    assert ventilation.active_phase(config, after_midnight, 47.8, 7.6).name == "Nacht"


def test_kaputte_phase_verhindert_andere_nicht():
    config = {"custom": [{"start": None, "end": "x"}, {"name": "ok", "start": "14:00", "end": "15:00"}]}
    now = datetime(2026, 1, 15, 13, 30, tzinfo=timezone.utc)
    assert ventilation.active_phase(config, now, 47.8, 7.6).name == "ok"


# --- Bewässerung ---

def test_c6_wasser_aus_bei_verbindungsverlust_und_bleibt_aus(pi):
    pi.config["switches"] = [{"name": "Bewässerung 1", "on": True}]
    pi.server()
    pi.run(60)
    assert 20 in pi.board.on
    pi.run(1800)
    assert 20 not in pi.board.on
    pi.server()  # Server kennt die Abschaltung noch nicht
    pi.run(5)
    assert 20 not in pi.board.on
    assert pi.c.snapshot["switches_off"] == ["Bewässerung 1"]
    pi.config["switches"] = [{"name": "Bewässerung 1", "on": False}]
    pi.server(switches_off_ack=["Bewässerung 1"])
    pi.run(1)
    pi.config["switches"] = [{"name": "Bewässerung 1", "on": True}]
    pi.server()
    pi.run(1)
    assert 20 in pi.board.on


def test_wasser_bleibt_nach_neustart_aus_bis_server_antwortet(pi):
    pi.config["switches"] = [{"name": "Bewässerung 1", "on": True}]
    pi.server()
    pi.run(5)
    pi.crash()
    pi.run(60)
    assert not pi.board.on
