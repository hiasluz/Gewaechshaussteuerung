#!/usr/bin/env python3
"""Umstellung auf dem Raspberry Pi. Wird von `umstellen.ps1` / `umstellen.sh` aufgerufen.

    pi_install.py backup                 Sicherung als tar.gz auf die Standardausgabe
    sudo pi_install.py install           prüfen, sichern, umstellen, bei Fehlern zurück
    sudo pi_install.py rollback ORDNER   alte Version aus der Sicherung wiederherstellen

Pinbelegung, Zugangsdaten und Fühler-Zuordnung kommen aus der bestehenden
Installation. Bis zum Schritt "Umstellen" wird nichts verändert.
"""

import argparse
import ast
import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

NEW = Path(__file__).resolve().parent.parent  # hochgeladene neue Version
OLD_FILES = {  # Prüfsummen der letzten alten Version auf GitHub
    "greenhouse_web.py": "eab45154bb559a7905fb9344dbf532bb8e76f69d311ee4dbad0d51dedac4ae6a",
    "greenhouse_api_client.py": "0891a35442f531e5badf93ebd8e58ec4a297cdfbf2c86531b23bc5ecc2c625f5",
}
PROGRAMS = ("greenhouse_api_client.py", "greenhouse_web.py")
GATES = {"GH1_VORNE", "GH1_HINTEN", "GH2_VORNE", "GH2_HINTEN", "GH3_VORNE", "GH3_HINTEN"}
UNIT_DIR = Path(os.getenv("GH_UNIT_DIR", "/etc/systemd/system"))
BACKUP_NAME = "greenhouse_sicherung"
HEALTH_SECONDS = 45


class Abort(Exception):
    """Verständliche Meldung statt Stacktrace."""


def say(text=""):
    print(text, flush=True)


def run(*command, **kwargs):
    kwargs.setdefault("stdout", subprocess.PIPE)
    kwargs.setdefault("stderr", subprocess.STDOUT)
    return subprocess.run([str(c) for c in command], universal_newlines=True, **kwargs)


# ===== Bestehende Installation erkennen =====

def running_programs():
    """Laufende alte oder neue Steuerprogramme aus /proc."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            args = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")[:-1]
            if "python" not in os.path.basename(args[0]):
                continue
            script = next((a for a in args[1:] if os.path.basename(a) in PROGRAMS), None)
            if script:
                found.append({"pid": int(entry.name), "args": args, "script": script,
                              "cgroup": (entry / "cgroup").read_text(), "uid": entry.stat().st_uid})
        except (OSError, IndexError):
            continue
    return found


def unit_properties(unit):
    names = "User,WorkingDirectory,FragmentPath,DropInPaths,MainPID,ExecStart,UnitFileState"
    output = run("systemctl", "show", unit, "-p", names).stdout
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def greenhouse_units(processes):
    """Alle Dienste, die eines der beiden Steuerprogramme starten."""
    units = {}
    listing = run("systemctl", "list-unit-files", "--type=service", "--no-legend", "--no-pager").stdout
    for line in listing.splitlines():
        name = line.split()[0] if line.split() else ""
        if not name.endswith(".service") or name.endswith("@.service"):
            continue
        in_cgroup = any("/%s" % name in p["cgroup"] for p in processes)
        fragment = unit_properties(name) if in_cgroup or "greenhouse" in name else None
        path = Path(fragment["FragmentPath"]) if fragment and fragment.get("FragmentPath") else UNIT_DIR / name
        try:
            text = path.read_text(errors="replace")
        except OSError:
            text = ""
        if in_cgroup or any(program in text for program in PROGRAMS):
            units[name] = dict(fragment or unit_properties(name), text=text)
    return units


def resolve_python(process, unit):
    """Voller Pfad zum Python des alten Dienstes, damit seine Pakete erhalten bleiben."""
    command = None
    if process:
        command = process["args"][0]
        if not os.path.isabs(command):
            search = os.defpath
            try:
                raw = Path("/proc/%d/environ" % process["pid"]).read_bytes().decode(errors="replace")
                search = dict(i.split("=", 1) for i in raw.split("\0") if "=" in i).get("PATH", search)
                command = shutil.which(command, path=search) or str(
                    (Path("/proc/%d/cwd" % process["pid"]).resolve() / command))
            except OSError:
                command = shutil.which(command)
    elif unit:
        match = re.search(r"path=(\S+)", unit.get("ExecStart", ""))
        if match and "python" in os.path.basename(match.group(1)):
            command = match.group(1)
    if not command or not os.path.exists(command):
        command = shutil.which("python3") or sys.executable
    return command


def detect(require_unit=True):
    processes = running_programs()
    units = greenhouse_units(processes)

    def rank(item):
        name, unit = item
        starts_client = PROGRAMS[0] in unit["text"] or any(
            "/%s" % name in p["cgroup"] and p["script"].endswith(PROGRAMS[0]) for p in processes)
        return (starts_client, unit.get("MainPID", "0") != "0", unit.get("UnitFileState") == "enabled")

    name, unit = max(units.items(), key=rank) if units else (None, None)
    process = next((p for p in processes if name and "/%s" % name in p["cgroup"]), None) or (
        processes[0] if processes else None)
    if require_unit:
        for other in processes:
            if not any("/%s" % known in other["cgroup"] for known in units):
                raise Abort(
                    "Das Steuerprogramm läuft (PID %d), aber nicht als Dienst. Bitte erst beenden und "
                    "nachsehen, wer es startet (crontab -l, /etc/rc.local)." % other["pid"])

    folders = []
    if process and os.path.isabs(process["script"]):
        folders.append(Path(process["script"]).parent)
    if unit:
        match = re.search(r"(/[^\s;\"']+)/(?:%s)" % "|".join(map(re.escape, PROGRAMS)), unit["text"])
        if match:
            folders.append(Path(match.group(1)))
        if unit.get("WorkingDirectory"):
            folders.append(Path(unit["WorkingDirectory"].lstrip("-!")))
    invoking = os.getenv("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name
    folders += [Path(pwd.getpwnam(invoking).pw_dir) / "greenhouse", Path("/home/luz/greenhouse")]
    folder = next((f.resolve() for f in folders if (f / PROGRAMS[0]).is_file()), None)
    if folder is None:
        raise Abort("Die bestehende Installation wurde nicht gefunden. Gesucht in: %s"
                    % ", ".join(map(str, folders)))

    return {
        "folder": folder,
        "unit": name or "greenhouse-client.service",
        "unit_exists": unit is not None,
        "units": units,
        "python": resolve_python(process, unit),
        "user": (unit.get("User") or "root") if unit else folder.owner(),
    }


def find_env(folder):
    """Wie load_dotenv(): im Programmordner, sonst in den Ordnern darüber."""
    return next((d / ".env" for d in [folder] + list(folder.parents) if (d / ".env").is_file()), None)


# ===== Werte aus dem alten Programm lesen (ohne es auszuführen) =====

def read_old_values(path):
    wanted = ("MOTORS", "GPIO_SWITCHES", "SENSOR_ID_INDOOR", "SENSOR_ID_OUTDOOR")
    values = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in wanted:
            values[node.targets[0].id] = ast.literal_eval(node.value)
    return values


def hardware_from(values):
    motors = {name: list(pins) for name, pins in values.get("MOTORS", {}).items()}
    switches = dict(values.get("GPIO_SWITCHES", {}))
    if set(motors) != GATES:
        raise Abort("Unerwartete Tore im alten Programm: %s" % (", ".join(sorted(motors)) or "keine"))
    pins = [p for pair in motors.values() for p in pair] + list(switches.values())
    valid = all(len(pair) == 2 for pair in motors.values()) and all(
        type(p) is int and 0 <= p <= 27 for p in pins)
    if not valid or len(set(pins)) != len(pins) or not switches:
        raise Abort("Die Pinbelegung im alten Programm ist unvollständig oder doppelt belegt.")
    return {"motors": motors, "switches": switches}


def old_hardware(folder):
    old = folder / "greenhouse_web.py"
    if old.is_file():
        values = read_old_values(old)
        return hardware_from(values), values
    existing = folder / "hardware.json"  # Umstellung wird wiederholt
    if existing.is_file():
        return json.loads(existing.read_text(encoding="utf-8")), {}
    raise Abort("Weder greenhouse_web.py noch hardware.json in %s gefunden." % folder)


def find_sensors(info, values):
    """Zuordnung wie im alten Programm: feste IDs, sonst dieselbe Reihenfolge."""
    indoor, outdoor = values.get("SENSOR_ID_INDOOR"), values.get("SENSOR_ID_OUTDOOR")
    if indoor and outdoor:
        return indoor, outdoor
    code = ("from w1thermsensor import W1ThermSensor as W\n"
            "print('IDS', *[s.id for s in W.get_available_sensors()])")
    output = run(*as_user(info["user"], info["python"], "-c", code)).stdout
    line = next((l for l in output.splitlines() if l.startswith("IDS")), "IDS")
    ids = line.split()[1:]
    return (indoor or ids[0], outdoor or ids[1]) if len(ids) == 2 else None


# ===== Prüfungen =====

def as_user(user, *command):
    """Als Benutzer des Dienstes, damit auch seine eigenen Python-Pakete gefunden werden."""
    if os.getuid() != 0 or user == "root":
        return list(command)
    home = "HOME=" + pwd.getpwnam(user).pw_dir
    return ["runuser", "-u", user, "--", "env", home] + list(command)


CHECK_SERVER = r"""
import os, sys
import requests
from dotenv import dotenv_values
env = dotenv_values(sys.argv[1])
url, key = env.get("API_URL"), env.get("API_KEY")
if not url or not key:
    print("RESULT keine-daten"); sys.exit()
def get(**extra):
    return requests.get(url.rstrip("/") + "/status", timeout=15, **extra)
try:
    r, mode = get(headers={"X-API-Key": key}), "header"
    if r.status_code == 401:
        r, mode = get(params={"api_key": key}), "url"
except requests.RequestException as e:
    print("RESULT offline", type(e).__name__); sys.exit()
if r.status_code == 401:
    print("RESULT schluessel")
elif r.status_code != 200:
    print("RESULT http", r.status_code)
else:
    try:
        new = "gate_unknown" in r.json()
    except ValueError:
        new = False
    print("RESULT", "ok" if new else "alt", mode)
"""


def check_server(info, env):
    output = run(*as_user(info["user"], info["python"], "-c", CHECK_SERVER, env)).stdout
    result = next((l.split()[1:] for l in output.splitlines() if l.startswith("RESULT")), None)
    if not result:
        raise Abort("Serverprüfung nicht möglich:\n" + output[-600:])
    problems = {
        "keine-daten": "In %s fehlen API_URL oder API_KEY." % env,
        "offline": "Der Pi erreicht den Server nicht (%s). Hat er Internet?" % " ".join(result[1:]),
        "schluessel": "Der Server lehnt den API_KEY aus der .env ab.",
        "http": "Der Server antwortet mit HTTP %s. Ist die Migration importiert?" % " ".join(result[1:]),
        "alt": "Auf dem Server läuft noch die alte API. Erst den Server umstellen (UMSTELLUNG.md, Schritt 1).",
    }
    if result[0] != "ok":
        raise Abort(problems[result[0]])
    return result[1]


def missing_modules(info):
    code = ("import importlib.util as u\n"
            "names={'requests':'requests','dotenv':'python-dotenv','astral':'astral>=2.2','RPi':'RPi.GPIO'}\n"
            "print('MISSING', *[p for m,p in names.items() if u.find_spec(m) is None])\n"
            "import sys; print('VERSION', sys.version_info[0]*100+sys.version_info[1])\n"
            "from zoneinfo import ZoneInfo\n"
            "try: ZoneInfo('Europe/Berlin')\n"
            "except Exception: print('MISSING tzdata')\n")
    output = run(*as_user(info["user"], info["python"], "-c", code)).stdout
    version = re.search(r"VERSION (\d+)", output)
    if not version:
        raise Abort("Python %s lässt sich nicht starten:\n%s" % (info["python"], output[-400:]))
    if int(version.group(1)) < 309:
        raise Abort("Der Pi hat Python %s.%s, nötig ist mindestens 3.9. Dafür braucht er ein neueres "
                    "Raspberry Pi OS." % (version.group(1)[0], int(version.group(1)[1:])))
    return [p for line in output.splitlines() if line.startswith("MISSING") for p in line.split()[1:]]


def install_modules(info, modules):
    say("  Installiere fehlende Pakete: %s" % ", ".join(modules))
    command = [info["python"], "-m", "pip", "install"] + modules
    result = run(*command)
    if result.returncode and "externally-managed" in result.stdout:
        result = run(*(command + ["--break-system-packages"]))
    if result.returncode:
        raise Abort("Pakete ließen sich nicht installieren:\n" + result.stdout[-800:])


def check_autostart(user):
    """Ein zweiter Start neben dem Dienst würde dieselben Relais schalten."""
    texts = {"/etc/rc.local": "", "/etc/crontab": ""}
    for path in texts:
        if os.path.exists(path):
            texts[path] = Path(path).read_text(errors="replace")
    for name in {user, "root", os.getenv("SUDO_USER") or "root"}:
        texts["crontab von " + name] = run("crontab", "-l", "-u", name).stdout if shutil.which("crontab") else ""
    for source, text in texts.items():
        active = [l for l in text.splitlines() if not l.lstrip().startswith("#")]
        if any(program in line for line in active for program in PROGRAMS):
            raise Abort("%s startet das Steuerprogramm zusätzlich. Bitte die Zeile dort entfernen." % source)


# ===== Sicherung =====

def write_archive(info, fileobj):
    env = find_env(info["folder"])
    with tarfile.open(fileobj=fileobj, mode="w|gz") as tar:
        tar.add(str(info["folder"]), arcname=BACKUP_NAME + "/programm",
                filter=lambda t: None if "__pycache__" in t.name else t)
        if env and env.parent != info["folder"]:
            tar.add(str(env), arcname=BACKUP_NAME + "/env")
        for name, unit in info["units"].items():
            for path in [unit.get("FragmentPath")] + unit.get("DropInPaths", "").split():
                if path and os.path.isfile(path):
                    tar.add(path, arcname="%s/dienste/%s/%s" % (BACKUP_NAME, name, os.path.basename(path)))
        for path in ("/boot/firmware/config.txt", "/boot/config.txt"):
            if os.path.isfile(path):
                tar.add(path, arcname=BACKUP_NAME + "/boot_config.txt")
                break


def do_backup(_args):
    if sys.stdout.isatty():
        raise Abort("Bitte die Ausgabe in eine Datei umleiten.")
    write_archive(detect(require_unit=False), sys.stdout.buffer)


# ===== Umstellen =====

def unit_text(info):
    text = (NEW / "setup" / "greenhouse-client.service").read_text(encoding="utf-8")
    text = text.replace("/usr/bin/python3", info["python"]).replace("/home/luz/greenhouse", str(info["folder"]))
    text = re.sub(r"(?m)^User=.*$", "User=" + info["user"], text)
    old = info["units"].get(info["unit"], {}).get("text", "")
    keep = re.findall(r"(?m)^(?:Environment|EnvironmentFile)=.*$", old)
    return text.replace("[Service]\n", "\n".join(["[Service]"] + keep) + "\n")


def stage(info, hardware, server_mode, sensors, target):
    """Baut die neue Version neben der alten auf und probiert, ob sie sich laden lässt."""
    target.mkdir()
    shutil.copytree(str(NEW / "greenhouse"), str(target / "greenhouse"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(str(NEW / "setup"), str(target / "setup"), ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("greenhouse_api_client.py", "requirements.txt"):
        shutil.copy(str(NEW / name), str(target / name))
    for path in target.rglob("*"):  # Windows-Zeilenenden entfernen
        if path.suffix in (".py", ".sh", ".service", ".txt"):
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    (target / "hardware.json").write_text(
        json.dumps(hardware, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    source = find_env(info["folder"])
    text = source.read_text(encoding="utf-8")
    present = {l.split("=", 1)[0].replace("export ", "").strip() for l in text.splitlines()
               if "=" in l and l.split("=", 1)[1].strip()}
    added = []
    if sensors:
        added += ["%s=%s" % pair for pair in zip(("SENSOR_ID_INDOOR", "SENSOR_ID_OUTDOOR"), sensors)]
    if server_mode == "url":
        added.append("API_KEY_IN_URL=1")
    added = [line for line in added if line.split("=")[0] not in present]
    if added:
        text = text.rstrip("\n") + "\n\n# Bei der Umstellung übernommen\n" + "\n".join(added) + "\n"
    env = target / ".env"
    env.touch(mode=0o600)
    env.write_text(text, encoding="utf-8")

    (target / "state").mkdir()
    account = pwd.getpwnam(info["user"])
    if os.getuid() == 0:
        for path in [target] + list(target.rglob("*")):
            os.chown(str(path), account.pw_uid, account.pw_gid)
    result = run(*as_user(info["user"], info["python"], "-B", "-c", "import greenhouse.main, greenhouse.relays_off"),
                 cwd=str(target))
    if result.returncode:
        raise Abort("Die neue Version lässt sich auf diesem Pi nicht laden:\n" + result.stdout[-800:])


def wait_stopped():
    for _ in range(20):
        if not running_programs():
            return
        time.sleep(0.5)
    raise Abort("Das alte Programm läuft nach dem Stopp noch. Es wurde nichts ersetzt.")


def relays_off(info):
    result = run(*as_user(info["user"], info["python"], "-B", "-m", "greenhouse.relays_off"), cwd=str(info["folder"]))
    if result.returncode:
        raise Abort("Relais ließen sich nicht ausschalten:\n" + result.stdout[-400:])


def healthy(info):
    """Läuft stabil und hat Einstellungen vom Server erhalten."""
    state = info["folder"] / "state" / "state.json"
    first_ok = None
    for _ in range(HEALTH_SECONDS):
        active = run("systemctl", "is-active", info["unit"]).stdout.strip() == "active"
        try:
            connected = bool(json.loads(state.read_text(encoding="utf-8")).get("config"))
        except (OSError, ValueError):
            connected = False
        if not active:
            first_ok = None
        elif connected:
            first_ok = first_ok or time.time()
            if time.time() - first_ok >= 5:
                return True
        time.sleep(1)
    return False


def save_backup(info, folder):
    folder.mkdir(mode=0o700)
    with open(str(folder / "sicherung.tar.gz"), "wb") as handle:
        write_archive(info, handle)
    with tarfile.open(str(folder / "sicherung.tar.gz")) as tar:  # lesbar?
        names = set(tar.getnames())
    if "%s/programm/%s" % (BACKUP_NAME, PROGRAMS[0]) not in names:
        raise Abort("Die Sicherung ist unvollständig.")
    meta = {
        "folder": str(info["folder"]), "unit": info["unit"],
        "units": {name: {"path": u.get("FragmentPath") or "", "dropins": u.get("DropInPaths", "").split(),
                         "enabled": u.get("UnitFileState") == "enabled",
                         "active": u.get("MainPID", "0") != "0"}
                  for name, u in info["units"].items()},
    }
    (folder / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.copy(str(Path(__file__).resolve()), str(folder / "pi_install.py"))


def do_install(_args):
    if os.getuid() != 0:
        raise Abort("Bitte mit sudo starten.")
    say("[1/4] Bestehende Installation prüfen")
    info = detect()
    folder = info["folder"]
    env = find_env(folder)
    if env is None:
        raise Abort("Keine .env mit den Zugangsdaten gefunden.")
    say("  Ordner: %s   Dienst: %s   Benutzer: %s" % (folder, info["unit"], info["user"]))
    changed = [name for name, digest in OLD_FILES.items() if (folder / name).is_file()
               and hashlib.sha256((folder / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest]
    if changed and (folder / "greenhouse_web.py").is_file():
        say("  Hinweis: %s weicht von GitHub ab. Pins und Fühler-IDs werden vom Pi übernommen,"
            % " und ".join(changed))
        say("  andere eigene Änderungen nicht. Sie bleiben in der Sicherung.")
    hardware, values = old_hardware(folder)
    check_autostart(info["user"])
    modules = missing_modules(info)
    if modules:
        install_modules(info, modules)
    server_mode = check_server(info, env)
    say("  Server erreichbar, neue API vorhanden")
    sensors = find_sensors(info, values)

    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    backup = folder.parent / ("%s_%s" % (BACKUP_NAME, stamp))
    say("[2/4] Sicherung auf dem Pi: %s" % backup)
    save_backup(info, backup)

    say("[3/4] Neue Version vorbereiten")
    target = folder.parent / (folder.name + "_neu")
    if target.exists():
        shutil.rmtree(str(target))  # Rest eines früheren, abgebrochenen Versuchs
    stage(info, hardware, server_mode, sensors, target)

    say("[4/4] Umstellen (das alte Programm beendet erst seine laufende Fahrt, bis zu 2 Minuten)")
    try:
        for name in info["units"]:
            run("systemctl", "stop", name)
        wait_stopped()
        for name in ("greenhouse", "setup", "state"):
            if (folder / name).is_dir():
                shutil.rmtree(str(folder / name))
        for entry in list(target.iterdir()):
            destination = folder / entry.name
            if destination.is_file():
                destination.unlink()
            shutil.move(str(entry), str(destination))
        target.rmdir()
        if (folder / "greenhouse_web.py").exists():
            (folder / "greenhouse_web.py").unlink()
        relays_off(info)
        for name, unit in info["units"].items():
            for path in unit.get("DropInPaths", "").split():
                os.unlink(path)
            if name != info["unit"]:
                run("systemctl", "disable", name)
        (UNIT_DIR / info["unit"]).write_text(unit_text(info), encoding="utf-8")
        run("systemctl", "daemon-reload")
        run("systemctl", "enable", info["unit"])
        result = run("systemctl", "restart", info["unit"])
        if result.returncode:
            raise Abort("Der Dienst startet nicht: " + result.stdout.strip())
        say("  Warte auf den ersten Kontakt mit dem Server ...")
        if not healthy(info):
            raise Abort("Der neue Dienst läuft nicht stabil.")
    except BaseException as error:
        say("\nFEHLER: %s" % error)
        say(run("journalctl", "-u", info["unit"], "-n", "15", "--no-pager").stdout)
        say("Stelle die alte Version wieder her ...")
        restore(backup)
        raise Abort("Umstellung fehlgeschlagen. Die alte Version läuft wieder.")

    report(info, hardware, sensors, backup)


def report(info, hardware, sensors, backup):
    say("\nFERTIG. Die neue Version läuft und hat Kontakt zum Server.\n")
    say("Vom Pi übernommene Pins (AUF, ZU):")
    for name, pins in hardware["motors"].items():
        say("  %-12s %s" % (name, pins))
    say("  " + ", ".join("%s: %s" % item for item in hardware["switches"].items()))
    if sensors:
        for label, sensor in zip(("Innen", "Außen"), sensors):
            path = Path("/sys/bus/w1/devices") / ("28-" + sensor.replace("28-", "")) / "w1_slave"
            try:
                value = "%.1f °C" % (int(path.read_text().split("t=")[1]) / 1000)
            except (OSError, IndexError, ValueError):
                value = "gerade nicht lesbar"
            say("Fühler %s: %s, %s" % (label, sensor, value))
        say("  Bitte prüfen, ob innen und außen stimmen.")
    else:
        say("ACHTUNG: Es wurden nicht genau zwei Fühler gefunden. SENSOR_ID_INDOOR und")
        say("  SENSOR_ID_OUTDOOR bitte in %s prüfen, sonst regelt die Automatik nicht." % (info["folder"] / ".env"))
    say("\nDer Pi steht auf MANUELL. Weiter mit UMSTELLUNG.md, Schritt 3 (Tore testen).")
    say("Zurück zur alten Version:\n  sudo python3 %s/pi_install.py rollback %s" % (backup, backup))


# ===== Zurück =====

def restore(backup):
    meta = json.loads((backup / "meta.json").read_text(encoding="utf-8"))
    folder = Path(meta["folder"])
    run("systemctl", "stop", meta["unit"])
    wait_stopped()
    unpacked = backup / "entpackt"
    if unpacked.exists():
        shutil.rmtree(str(unpacked))
    # -p und --numeric-owner erhalten Rechte und Besitzer
    result = run("sh", "-c", 'mkdir "$1" && tar -xzpf "$2" --numeric-owner -C "$1"', "sh",
                 unpacked, backup / "sicherung.tar.gz")
    if result.returncode:
        raise Abort("Sicherung lässt sich nicht entpacken: " + result.stdout)
    failed = folder.parent / ("greenhouse_ersetzt_" + time.strftime("%Y-%m-%d_%H%M%S"))
    os.rename(str(folder), str(failed))
    shutil.move(str(unpacked / BACKUP_NAME / "programm"), str(folder))
    if not meta["units"]:  # vor der Umstellung gab es keinen Dienst
        run("systemctl", "disable", meta["unit"])
        (UNIT_DIR / meta["unit"]).unlink()
    for name, unit in meta["units"].items():
        source = unpacked / BACKUP_NAME / "dienste" / name
        own = UNIT_DIR / name
        if unit["path"] and Path(unit["path"]) != own and own.exists():
            own.unlink()
        for path in [unit["path"]] + unit["dropins"]:
            if path:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(str(source / os.path.basename(path)), path)
    run("systemctl", "daemon-reload")
    for name, unit in meta["units"].items():
        run("systemctl", "enable" if unit["enabled"] else "disable", name)
        if unit["active"]:
            run("systemctl", "restart", name)
    shutil.rmtree(str(unpacked))
    say("Alte Version wiederhergestellt. Die ersetzte liegt in %s" % failed)


def do_rollback(args):
    if os.getuid() != 0:
        raise Abort("Bitte mit sudo starten.")
    restore(Path(args.folder).resolve())


# ===== Aufruf =====

def detached(function, args):
    """Läuft weiter, auch wenn die SSH-Verbindung mitten in der Umstellung abreißt."""
    log = Path("/var/log/greenhouse_umstellung.log")
    log.write_text("")
    pid = os.fork()
    if pid == 0:
        os.setsid()
        handle = open(str(log), "a", buffering=1, encoding="utf-8")
        os.dup2(handle.fileno(), 1)
        os.dup2(handle.fileno(), 2)
        os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
        sys.stdout = handle
        code = guarded(function, args)
        handle.flush()
        os._exit(code)
    with open(str(log), encoding="utf-8") as reader:
        while True:
            done, status = os.waitpid(pid, os.WNOHANG)
            print(reader.read(), end="", flush=True)
            if done:
                return os.WEXITSTATUS(status) if os.WIFEXITED(status) else 1
            time.sleep(0.3)


def guarded(function, args):
    try:
        function(args)
        return 0
    except Abort as error:
        print("\nABBRUCH: %s" % error, file=sys.stderr, flush=True)
    except Exception as error:  # noqa: BLE001
        print("\nABBRUCH: unerwarteter Fehler: %r" % error, file=sys.stderr, flush=True)
    return 1


def main():
    parser = argparse.ArgumentParser(description="Umstellung der Gewächshaussteuerung")
    commands = parser.add_subparsers(dest="command")
    commands.required = True
    commands.add_parser("backup").set_defaults(function=do_backup)
    commands.add_parser("install").set_defaults(function=do_install)
    rollback = commands.add_parser("rollback")
    rollback.add_argument("folder")
    rollback.set_defaults(function=do_rollback)
    args = parser.parse_args()
    if args.command == "backup" or os.getuid() != 0:
        return guarded(args.function, args)
    return detached(args.function, args)


if __name__ == "__main__":
    sys.exit(main())
