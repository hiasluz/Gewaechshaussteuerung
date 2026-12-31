import pytest

from greenhouse.config import MOTORS

GATE = "GH1_VORNE"


def test_a3_schliessen_faehrt_auch_bei_geglaubten_null_prozent(pi):
    pi.calibrate(0)
    pi.real[GATE] = 60.0  # jemand hat das Tor von Hand verstellt
    pi.server("CLOSE_GH1_VORNE")
    pi.run(150)
    assert pi.real[GATE] == 0


def test_a4_unbekannte_position_wird_nicht_null(pi):
    assert set(pi.positions().values()) == {None}
    assert pi.c.snapshot["gates"][GATE]["position"] is None


def test_a4_position_ueberlebt_neustart_ohne_server(pi):
    pi.calibrate(0)
    pi.server("PARTIAL_GH1_VORNE_40")
    pi.run(70)
    pi.crash()
    assert pi.positions()[GATE] == pytest.approx(40, abs=0.5)


def test_a4_abbruch_waehrend_der_fahrt_macht_position_unbekannt(pi):
    pi.calibrate(0)
    pi.server("OPEN_ALL")
    pi.run(60)
    pi.crash()
    assert set(pi.positions().values()) == {None}
    pi.run(300)
    assert pi.board.on == set()  # bei MANUELL fährt nichts von selbst los


def test_a5_viele_kleine_schritte_driften_nicht(pi):
    pi.calibrate(0)
    for target in range(5, 100, 5):
        pi.server(f"PARTIAL_{target}")
        pi.run(9)
    for name in MOTORS:
        assert pi.real[name] == pytest.approx(95, abs=1.5)
        assert pi.positions()[name] == pytest.approx(pi.real[name], abs=1.5)
    pi.server("PARTIAL_100")
    pi.run(30)
    assert set(pi.real.values()) == {100.0}


def test_a6_beenden_waehrend_der_fahrt_schaltet_alles_aus(pi):
    pi.calibrate(0)
    pi.server("OPEN_ALL")
    pi.run(67.5)
    pi.c.shutdown()
    assert pi.board.on == set()
    pi.boot()
    assert pi.positions()[GATE] == pytest.approx(50, abs=1)


def test_a7_stopp_waehrend_der_fahrt(pi):
    pi.calibrate(0)
    pi.server("OPEN_ALL")
    pi.run(30)
    assert len(pi.board.on) == 6
    pi.server("STOP")
    pi.run(0.1)
    assert pi.board.on == set()
    pi.run(60)
    assert pi.board.on == set()
    assert pi.positions()[GATE] == pytest.approx(pi.real[GATE], abs=1)


def test_richtungswechsel_mit_pause(pi):
    pi.calibrate(0)
    pi.server("OPEN_GH1_VORNE")
    pi.run(30)
    pi.server("CLOSE_GH1_VORNE")
    pi.run(0.3)
    assert pi.board.direction(GATE) is None
    pi.run(0.5)
    assert pi.board.direction(GATE) == "CLOSE"


def test_zwischenziel_bei_unbekannter_position_faehrt_erst_in_endschalter(pi):
    pi.real[GATE] = 77.0
    pi.server("PARTIAL_GH1_VORNE_20")
    pi.run(200)
    assert pi.real[GATE] == pytest.approx(20, abs=1)
    assert pi.positions()[GATE] == pytest.approx(20, abs=1)


def test_volle_speicherkarte_verhindert_abschalten_nicht(pi, monkeypatch):
    pi.calibrate(0)

    def full(_data):
        raise OSError("No space left on device")

    monkeypatch.setattr(pi.c._store, "save", full)
    pi.server("PARTIAL_20")
    pi.run(60)
    assert pi.board.on == set()
    assert any("Speichern" in alert for alert in pi.c.snapshot["alerts"])


@pytest.mark.parametrize("command", ["PARTIAL_500", "PARTIAL_GH1_VORNE_101", "OPEN_GH9_VORNE", "UNSINN"])
def test_c3_ungueltige_befehle_werden_als_fehler_gemeldet(pi, command):
    pi.server(command)
    pi.run(1)
    assert pi.board.on == set()
    assert pi.c.snapshot["acks"][0]["status"] == "failed"


def test_nachlauf_kalibriert_am_endschalter(pi):
    pi.calibrate(0)
    pi.server("PARTIAL_GH1_VORNE_50")
    pi.run(80)
    pi.real[GATE] = 44.0  # Tor hinkt real 6 % hinterher
    pi.server("PARTIAL_GH1_VORNE_100")
    pi.run(90)
    assert pi.real[GATE] == 100
    assert not pi.board.on
