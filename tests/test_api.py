"""Prüft die echte PHP-API. Läuft nur mit TEST_API_URL (siehe README, Tests)."""

import os
import subprocess

import pytest
import requests

URL = os.getenv("TEST_API_URL")
DB = os.getenv("TEST_DB_COMMAND", "").split()
KEY = {"X-API-Key": "testkey"}
pytestmark = pytest.mark.skipif(not URL, reason="TEST_API_URL nicht gesetzt")


def sql(statement):
    return subprocess.run([*DB, "-N", "-e", statement], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(autouse=True)
def clean():
    sql("DELETE FROM commands; DELETE FROM login_failures; DELETE FROM custom_ventilation_phases; "
        "UPDATE gate_auto_mode SET auto_enabled=1; UPDATE gate_status SET enabled=1, position=0, position_known=1")


@pytest.fixture
def web():
    session = requests.Session()
    assert session.post(f"{URL}/login", json={"password": "test"}).status_code == 200
    # Secure-Cookies gehen im Test über http
    for cookie in session.cookies:
        cookie.secure = False
    return session


def sync(**data):
    response = requests.post(f"{URL}/sync", json=data, headers=KEY)
    assert response.status_code == 200, response.text
    return response.json()


def test_ohne_anmeldung_kein_zugriff():
    for path in ("status", "ventilation", "gate-status", "gate-auto-mode", "gate-enabled",
                 "gpio-switches", "ventilation/custom-phases", "settings", "command"):
        assert requests.get(f"{URL}/{path}").status_code == 401, path
    assert requests.post(f"{URL}/sync", json={}).status_code == 401
    assert requests.post(f"{URL}/sync", json={}, headers={"X-API-Key": "falsch"}).status_code == 401
    # Mit alter config.php bleibt der Schlüssel in der URL für die Umstellung erlaubt.
    expected = 200 if os.getenv("TEST_OLD_CONFIG") else 401
    assert requests.get(f"{URL}/status?api_key=testkey").status_code == expected


def test_login_limit():
    codes = [requests.post(f"{URL}/login", json={"password": "x"}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    assert requests.post(f"{URL}/login", json={"password": "test"}).status_code == 429


def test_a9_befehl_bleibt_offen_bis_zur_quittung(web):
    command_id = web.post(f"{URL}/command", json={"command": "OPEN_ALL"}).json()["id"]
    assert [c["id"] for c in sync()["commands"]] == [command_id]
    assert [c["id"] for c in sync()["commands"]] == [command_id]
    answer = sync(acks=[{"id": command_id, "status": "completed", "error": None}])
    assert answer["commands"] == [] and answer["acked"] == [command_id]


def test_a8_alte_befehle_verfallen(web):
    web.post(f"{URL}/command", json={"command": "OPEN_ALL"})
    sql("UPDATE commands SET created_at = NOW() - INTERVAL 6 MINUTE")
    assert sync()["commands"] == []
    assert requests.get(f"{URL}/command", headers=KEY).json() == []
    assert web.get(f"{URL}/status").json()["recent_commands"][0]["status"] == "expired"


@pytest.mark.parametrize("body", [
    {"command": "PARTIAL_500"}, {"command": "PARTIAL_GH1_VORNE_101"}, {"command": "OPEN_GH9_VORNE"},
    {"command": "SET_MODE"}, {"command": "SET_MODE", "parameters": {"mode": "X"}},
    {"command": "OPEN_ALL\n"}, {"command": ["STOP"]}, {},
])
def test_c3_ungueltige_befehle(web, body):
    assert web.post(f"{URL}/command", json=body).status_code == 400
    assert sync()["commands"] == []


@pytest.mark.parametrize("command", ["OPEN_GH1_VORNE", "CLOSE_GH1_VORNE", "PARTIAL_GH1_VORNE_40"])
def test_c4_einzelbefehl_schaltet_nur_dieses_tor_auf_hand(web, command):
    web.post(f"{URL}/command", json={"command": command})
    gates = sync()["config"]["gates"]
    assert [name for name, gate in gates.items() if not gate["auto"]] == ["GH1_VORNE"]


def test_status_wird_angezeigt(web):
    sync(mode="AUTO", temp_indoor=21.5, is_busy=True, alerts=["Fühler"], gates={
        "GH1_VORNE": {"position": 40, "moving": "OPEN"}, "GH2_VORNE": {"position": None, "moving": None}})
    status = web.get(f"{URL}/status").json()
    assert status["mode"] == "AUTO" and status["is_busy"] == 1 and status["pi_age_seconds"] <= 2
    assert status["alerts"] == ["Fühler"]
    assert status["gate_positions"]["GH1_VORNE"] == 40
    assert status["gate_moving"] == {"GH1_VORNE": "OPEN"} and status["gate_unknown"] == ["GH2_VORNE"]


def test_wasser_abschaltung_kommt_in_der_oberflaeche_an(web):
    web.post(f"{URL}/gpio-switches", json={"name": "Bewässerung 1", "state": False})
    assert sync()["config"]["switches"][0] == {"name": "Bewässerung 1", "on": True}
    answer = sync(switches_off=["Bewässerung 1"])
    assert answer["switches_off_ack"] == ["Bewässerung 1"]
    assert answer["config"]["switches"][0]["on"] is False


def test_einstellungen_werden_ganz_oder_gar_nicht_gespeichert(web):
    before = sync()["config"]["settings"]
    bad = {"DEFAULT_TARGET_TEMP": 30, "MOTOR_OVERRUN": 999}
    assert web.post(f"{URL}/settings", json=bad).status_code == 400
    assert sync()["config"]["settings"] == before
    assert {"MOTOR_OVERRUN", "CONTROL_INTERVAL", "WATER_OFFLINE_MINUTES"} <= set(before)


def test_individuelle_lueftung(web):
    phase = {"name": "N", "start_time": "05:05", "end_time": "05:30", "enabled": True}
    assert web.post(f"{URL}/ventilation/custom-phases", json=phase).status_code == 200
    assert web.post(f"{URL}/ventilation/custom-phases", json=phase).status_code == 409
    assert sync()["config"]["ventilation"]["custom"] == [{"name": "N", "start": "05:05:00", "end": "05:30:00"}]


def test_alte_pi_software_laeuft_weiter(web):
    """Rückweg: die alten Endpunkte funktionieren unverändert."""
    web.post(f"{URL}/command", json={"command": "OPEN_ALL"})
    command = requests.get(f"{URL}/command", headers=KEY).json()[0]
    assert requests.post(f"{URL}/command/{command['id']}/complete", headers=KEY).status_code == 200
    old = {"temp_indoor": 20, "mode": "MANUAL", "last_action": "x", "is_busy": False, "gate_positions": {"GH1_VORNE": 55}}
    assert requests.post(f"{URL}/status", json=old, headers=KEY).status_code == 200
    status = web.get(f"{URL}/status").json()
    assert status["gate_positions"]["GH1_VORNE"] == 55 and status["pi_age_seconds"] <= 2
    for path in ("settings", "gate-status", "gate-auto-mode", "gate-enabled", "ventilation", "gpio-switches"):
        assert requests.get(f"{URL}/{path}", headers=KEY).status_code == 200
