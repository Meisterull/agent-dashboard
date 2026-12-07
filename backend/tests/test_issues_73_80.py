"""Issues #73–#80 (06.12.2026), reine Stdlib:

    cd backend && python -m tests.test_issues_73_80

  #73  Agenten-Einstellungen aus dem Dashboard: Überlagerungsdatei über
       agents.yaml (die byte-gleich bleibt), Herkunft je Feld, strenge
       Prüfung, Verlauf mit Zurückrollen; die MCP-Allowlist greift ohne
       Neustart, der Watcher startet bei geänderten Einstellungen sanft neu.
  #75  Profil (Modell + Reasoning) auch interaktiv: Projekt-Terminals starten
       `claude --model … --effort …`; auf Wunsch stehen `model`/`effortLevel`
       in ~/.claude/settings.json der Maschine — nur diese Schlüssel; was
       läuft, meldet die Sitzung selbst (`session_status`), sonst „unbekannt".
  #78  Subagenten je Maschine: aus (Werkzeug gesperrt) | bibliothek (nur die
       aus agents/) | frei, dazu ein festes Modell für alle Subagenten — in
       der Automatik als Watcher-Flags, im Handbetrieb in den Einstellungen
       der Maschine (permissions.deny, env), der Rest byte-gleich.
  #77  Gesundheit je Maschine: wer liest das Postfach (Automatik / Sitzung /
       niemand), offene Post mit Alter, hängende Ansprüche; Fern-Befunde
       (Claude-Code-Version, Anmeldung, Tunnel) ohne Mail-Adresse; Hinweis
       „niemand liest" (Default aus, einmal je Tag).
  #74  Verbrauch der interaktiven Sitzungen per OpenTelemetry: OTLP/JSON
       auf dem gebundenen Kanal des Agenten, Zuwächse je Tag und Modell
       verbucht, Doppel-Meldungen erkannt, nichts Persönliches gespeichert;
       Tagesgrenze wird im Handbetrieb nur gemeldet.
  #79  Einrichtungs-Assistent: Host-Key bewusst bestätigen (kein stilles
       Merken für neu angelegte Verbindungen), Klartext-Hinweise mit Befehl,
       Skills und Inbox-Wache nur schreiben, wenn sie fehlen oder abweichen,
       Probe-Nachricht, Token-Maschinen; die Inbox-Wache selbst meldet nur
       NEUE Post und überbrückt Verbindungsfehler.
  #80  (Teil A) Modell und Reasoning-Stufe je Unterhaltung: provider-neutral
       in cfg["reasoning"], Ollama bekommt `think`, Anthropic `effort`; an
       jeder Antwort stehen Modell und Stufe; die Wahl hängt in chat.db an
       der Unterhaltung (alte Datenbanken werden nachgezogen).
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

from tests.test_mcp_tools import _mcp_server_laden, _tools

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

AGENTS_YAML = """# handgepflegt — mit Kommentaren, die bleiben müssen
agents:
  - name: werkstatt
    description: Werkstatt-Rechner   # so steht es in der Datei
    model: opus
    connection:
      type: ssh
      host: 192.0.2.10
      user: dev
      key_file: {key}
      workdir: /srv/arbeit
      automatik_timeout: 3600
      tools: [inbox, send_message]
  - name: notebook
    connection:
      type: token
"""


def _frisch(ws: Path):
    """Sauberer Modulstand mit eigener config/ → (mcp_server, config, agent_einstellungen)."""
    ms = _mcp_server_laden(ws)
    from app import agent_einstellungen as ae
    from app import config
    config.DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    key = ws / "key"
    key.write_text("x")
    config.AGENTS_YAML.write_text(AGENTS_YAML.format(key=key), encoding="utf-8")
    return ms, config, ae


def _agent(config, name: str) -> dict:
    return next(a for a in config.load_agents_full() if a["name"] == name)


# --- #73 --------------------------------------------------------------------

def test_ueberlagerung_laesst_die_datei_in_ruhe(ws: Path) -> None:
    """Akzeptanz: Modell im Dialog setzen → der nächste Automatik-Lauf startet
    mit --model …; agents.yaml bleibt byte-gleich."""
    _ms, config, ae = _frisch(ws)
    vorher = config.AGENTS_YAML.read_bytes()
    from app import auto_watcher
    assert " --model opus" in auto_watcher._modell_flags(auto_watcher._ssh_cfg(_agent(config, "werkstatt")))
    ergebnis = ae.aendere("werkstatt", {"model": "sonnet", "effort": "medium",
                                        "disallowed_tools": ["Bash(rm *)", "WebFetch"]})
    assert ergebnis["version"]["version"] == 1, ergebnis["version"]
    cfg = auto_watcher._ssh_cfg(_agent(config, "werkstatt"))
    assert " --model sonnet" in auto_watcher._modell_flags(cfg), cfg
    assert auto_watcher._effort_flags(cfg) == " --effort medium", cfg
    assert cfg["disallowed_tools"] == ["Bash(rm *)", "WebFetch"], cfg
    assert cfg["workdir"] == "/srv/arbeit", "was nicht überlagert ist, kommt weiter aus der Datei"
    assert config.AGENTS_YAML.read_bytes() == vorher, "agents.yaml muss byte-gleich bleiben"
    assert _agent(config, "werkstatt")["overlay"] == ["disallowed_tools", "effort", "model"]
    # reiner Dateistand bleibt abrufbar
    roh = next(a for a in config.load_agents_full(mit_overlay=False) if a["name"] == "werkstatt")
    assert roh["model"] == "opus" and "overlay" not in roh, roh


def test_herkunft_leeren_und_zuruecksetzen(ws: Path) -> None:
    _ms, config, ae = _frisch(ws)
    f = ae.stand("werkstatt")["felder"]
    assert (f["model"]["wert"], f["model"]["quelle"]) == ("opus", "yaml")
    assert (f["workdir"]["wert"], f["workdir"]["quelle"]) == ("/srv/arbeit", "yaml"), \
        "auch Werte unter connection: zählen als Datei"
    assert (f["effort"]["wert"], f["effort"]["quelle"]) == (None, "standard")
    assert f["tools"]["wert"] == ["inbox", "send_message"] and f["tools"]["wirkt"] == "sofort"
    # bewusst LEEREN: None überlagert die Datei — auch einen Wert unter connection:
    ae.aendere("werkstatt", {"model": None, "automatik_timeout": None})
    f = ae.stand("werkstatt")["felder"]
    assert (f["model"]["wert"], f["model"]["quelle"], f["model"]["yaml"]) == (None, "dashboard", "opus")
    from app import auto_watcher
    cfg = auto_watcher._ssh_cfg(_agent(config, "werkstatt"))
    assert cfg["model"] is None and cfg["automatik_timeout"] is None, cfg
    assert auto_watcher._zeit_flags(cfg) == "", "der yaml-Wert 3600 darf nicht wieder durchschlagen"
    # ZURÜCKSETZEN: die Überlagerung fällt weg, die Datei gilt wieder
    ae.aendere("werkstatt", zuruecksetzen=["model", "automatik_timeout"])
    f = ae.stand("werkstatt")["felder"]
    assert (f["model"]["wert"], f["model"]["quelle"]) == ("opus", "yaml")
    assert not config.lade_agenten_overlay().get("werkstatt")
    assert ae.stand("gibts-nicht") is None


def test_pruefung_ist_streng_und_ganz_oder_gar_nicht(ws: Path) -> None:
    _ms, config, ae = _frisch(ws)
    schlecht = {
        "model": "opus; rm -rf ~", "effort": "ultra", "permission_mode": "alles",
        "allowed_tools": ["Bash(git *", "Read"], "disallowed_tools": "Edit, Bash(echo a,b), x,",
        "tools": ["inbox", "erfunden"], "automatik_timeout": 5, "resume": "ja",
        "max_kosten_tag": -1, "workdir": "/srv/a\nb", "modelle_erlaubt": ["sonnet", "$(id)"],
    }
    for feld, wert in schlecht.items():
        if feld == "disallowed_tools":
            assert ae.pruefe(feld, wert) == ["Edit", "Bash(echo a,b)", "x"], "Komma IN der Klammer gehört zum Muster"
            continue
        try:
            ae.pruefe(feld, wert)
            raise AssertionError(f"{feld}={wert!r} hätte scheitern müssen")
        except ae.EinstellungFehler as exc:
            assert str(exc).startswith(feld + ":"), exc
    for feld in ("host", "key_file", "connection", "name", "token"):
        try:
            ae.pruefe(feld, "x")
            raise AssertionError(f"{feld} darf nicht einstellbar sein")
        except ae.EinstellungFehler:
            pass
    assert ae.pruefe("max_kosten_lauf", "2.50") == 2.5 and ae.pruefe("max_kosten_lauf", 0) is None
    assert ae.pruefe("automatik_leerlauf", "0") == 0 and ae.pruefe("resume", False) is False
    assert ae.pruefe("modelle_erlaubt", "sonnet, haiku ,sonnet") == ["sonnet", "haiku"]
    assert ae.pruefe("tools", None) is None and ae.pruefe("tools", []) == []
    # ein ungültiger Wert verhindert die GANZE Änderung
    try:
        ae.aendere("werkstatt", {"model": "sonnet", "effort": "ultra"})
        raise AssertionError("muss scheitern")
    except ae.EinstellungFehler as exc:
        assert "effort" in str(exc), exc
    assert ae.stand("werkstatt")["felder"]["model"]["quelle"] == "yaml", "nichts gespeichert"
    assert ae.verlauf("werkstatt") == []
    # eine von Hand manipulierte Überlagerung kann keine Verbindungsdaten umbiegen
    config.AGENTS_EINSTELLUNGEN.write_text(json.dumps({"agents": {"werkstatt": {
        "host": "boese.example", "key_file": "/etc/shadow", "model": "haiku"}}}), encoding="utf-8")
    a = _agent(config, "werkstatt")
    assert a["connection"]["host"] == "192.0.2.10" and "host" not in a and a["model"] == "haiku", a


def test_verlauf_und_zurueckrollen(ws: Path) -> None:
    """Akzeptanz: „Zurückrollen" stellt den vorigen Stand her; der Verlauf
    zeigt, wer was wann geändert hat."""
    _ms, config, ae = _frisch(ws)
    ae.aendere("werkstatt", {"model": "sonnet"})
    ae.aendere("werkstatt", {"model": "haiku", "max_kosten_tag": 20})
    assert ae.aendere("werkstatt", {"model": "haiku"})["version"] is None, "nichts geändert → keine Version"
    v = ae.verlauf("werkstatt")
    assert [e["version"] for e in v] == [2, 1], v
    assert v[0]["wer"] == "dashboard" and v[0]["zeit"], v[0]
    aend = {a["feld"]: (a["alt"], a["neu"]) for a in v[0]["aenderungen"]}
    assert aend == {"model": ("sonnet", "haiku"), "max_kosten_tag": (None, 20.0)}, aend
    assert {a["feld"]: (a["alt"], a["neu"]) for a in v[1]["aenderungen"]} == {"model": ("opus", "sonnet")}, \
        "alt ist der WIRKSAME Wert — beim ersten Mal der aus der Datei"
    # Version 2 zurückrollen → Stand nach Version 1
    ergebnis = ae.rolle_zurueck("werkstatt", 2)
    f = ergebnis["stand"]["felder"]
    assert f["model"]["wert"] == "sonnet" and f["max_kosten_tag"]["quelle"] == "standard", f
    v = ae.verlauf("werkstatt")
    assert v[0]["version"] == 3 and "Version 2" in v[0]["hinweis"], v[0]
    # Version 1 zurückrollen → reiner Dateistand
    ae.rolle_zurueck("werkstatt", 1)
    assert ae.stand("werkstatt")["felder"]["model"] == {"wert": "opus", "quelle": "yaml", "yaml": "opus", "wirkt": "lauf"}
    try:
        ae.rolle_zurueck("werkstatt", 99)
        raise AssertionError("unbekannte Version")
    except ae.EinstellungFehler:
        pass
    # Verbindung gelöscht: die Überlagerung geht mit
    ae.aendere("werkstatt", {"model": "haiku"})
    ae.vergiss("werkstatt")
    assert "werkstatt" not in config.lade_agenten_overlay()


def test_mcp_allowlist_greift_ohne_neustart(ws: Path) -> None:
    """Akzeptanz: eine `tools`-Änderung wirkt ohne `supervisorctl restart`."""
    ms, config, ae = _frisch(ws)
    ms.SCOPES_TTL = 0.0     # im Test nicht auf den Merk-Zeitraum warten
    assert ms.tools_erlaubt("werkstatt") == {"inbox", "send_message"}
    assert ms.tools_erlaubt("notebook") == set(ms.mcp_scope.TOKEN_GRUNDTOOLS), "Token-Kanal: Grundmenge"
    ae.aendere("werkstatt", {"tools": ["inbox", "send_message", "remind"]})
    assert ms.tools_erlaubt("werkstatt") == {"inbox", "send_message", "remind"}
    ae.aendere("werkstatt", {"tools": None})
    assert ms.tools_erlaubt("werkstatt") is None, "None = alle Tools"
    ae.aendere("werkstatt", zuruecksetzen=["tools"])
    assert ms.tools_erlaubt("werkstatt") == {"inbox", "send_message"}
    assert ms.tools_erlaubt("gibts-nicht") == set(), "unbekannter Agent: nichts"
    # eine gerade kaputte Datei nimmt keinem Kanal die Tools weg
    config.AGENTS_YAML.write_text("agents: [", encoding="utf-8")
    assert ms.tools_erlaubt("werkstatt") in ({"inbox", "send_message"}, set())


def test_watcher_startet_bei_neuen_einstellungen_sanft_neu(ws: Path) -> None:
    _ms, config, ae = _frisch(ws)
    from app import auto_watcher
    config.save_settings({"automatik": {"werkstatt": True}})

    class Leitung:
        def __init__(self): self.geschrieben = []
        def write(self, text): self.geschrieben.append(text)

    class Prozess:
        def __init__(self): self.stdin = Leitung(); self.ende = asyncio.Event()
        async def wait(self):
            await self.ende.wait()

    async def lauf() -> None:
        manager = auto_watcher.AutoWatcherManager()
        w = auto_watcher._Watcher("werkstatt")
        w.proc = Prozess()
        w.task = asyncio.create_task(asyncio.sleep(3600))
        w.cfg_sig = auto_watcher._cfg_signatur(auto_watcher._ssh_cfg(_agent(config, "werkstatt")))
        w.setze("an")
        manager._watcher["werkstatt"] = w
        manager._reconcile()
        await asyncio.sleep(0)
        assert not w.beenden and w.proc.stdin.geschrieben == [], "unverändert → kein Neustart"
        ae.aendere("werkstatt", {"model": "sonnet"})
        manager._reconcile()
        await asyncio.sleep(0.05)
        assert w.beenden and w.proc.stdin.geschrieben == ["stop\n"], \
            "geänderte Einstellungen → sanft stoppen (laufender Task darf fertig werden)"
        assert w.status == "stoppt", w.status
        w.proc.ende.set()
        await asyncio.sleep(0.05)
        w.task.cancel()
        for t in list(manager._hintergrund):
            t.cancel()

    asyncio.run(lauf())
    assert auto_watcher._cfg_signatur(None) == ""


# --- #75 --------------------------------------------------------------------

def test_projekt_terminal_startet_mit_profil(ws: Path) -> None:
    """Akzeptanz: Agent mit Profil sonnet/medium → `claude --model sonnet
    --effort medium`; ohne Profil ändert sich nichts."""
    _ms, config, ae = _frisch(ws)
    from app import profil, ssh_bridge
    p = {"model": "sonnet", "effort": "medium"}
    f = profil.claude_mit_profil
    assert f("claude", p) == "claude --model sonnet --effort medium"
    assert f("claude --continue", p) == "claude --continue --model sonnet --effort medium"
    assert f("/home/u/.local/bin/claude --continue", p).endswith("--continue --model sonnet --effort medium")
    # wer selbst etwas angibt, behält seinen Willen
    assert f("claude --model opus", p) == "claude --model opus --effort medium"
    assert f("claude --model=opus --effort high", p) == "claude --model=opus --effort high"
    # kein claude, verkettete Befehle, kaputte Anführungszeichen: unangetastet
    for befehl in ("bash", "./start.sh", "claude || bash", "claude; ls", "claude && echo x",
                   "claude $(id)", "claude 'unfertig", "claudette", ""):
        assert f(befehl, p) == befehl, befehl
    assert f("claude --continue", {"model": None, "effort": None}) == "claude --continue"
    assert f("claude", {"model": "opus", "effort": None}) == "claude --model opus"
    assert f("claude", None) == "claude"
    # Ende zu Ende: Profil aus dem Dialog → Startzeile des Projekt-Terminals
    ae.aendere("werkstatt", {"model": "sonnet", "effort": "medium"})
    p_ist = profil.profil("werkstatt")
    assert (p_ist["model"], p_ist["effort"], p_ist["auf_maschine"], p_ist["ssh"]) == \
        ("sonnet", "medium", False, True), p_ist

    class Verbindung:
        async def run(self, *_a, **_kw):
            class Ergebnis:
                exit_status = 0
            return Ergebnis()

    projekt = {"name": "zeitalter", "pfad": "/srv/arbeit/zeitalter", "befehl": "claude --continue"}
    zeile, tmux = asyncio.run(ssh_bridge._projekt_start(Verbindung(), projekt, "werkstatt"))
    assert tmux and "claude --continue --model sonnet --effort medium" in zeile, zeile
    assert projekt["befehl"] == "claude --continue", "die Projektliste selbst bleibt unverändert"
    ohne, _ = asyncio.run(ssh_bridge._projekt_start(Verbindung(), projekt, "notebook"))
    assert "--model" not in ohne and "--effort" not in ohne, "ohne Profil ändert sich nichts"


SETTINGS = """{
  "permissions": {
    "allow": ["Bash(git *)", "Read"],
    "deny": []
  },
  "env": {"ÄÖÜ_HINWEIS": "bleibt — auch Umlaute"},
  "model": "opus",
  "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo fertig"}]}]}
}
"""


def test_profil_auf_die_maschine(ws: Path) -> None:
    """Akzeptanz: geändert werden NUR `model` und `effortLevel`, alle anderen
    Schlüssel bleiben byte-gleich."""
    _ms, _config, _ae = _frisch(ws)
    from app import profil
    from tests.sftp_doppel import SftpDoppel
    sftp = SftpDoppel(ws / "maschine")
    heim = ws / "maschine" / "home"
    (heim / ".claude").mkdir(parents=True)
    datei = heim / ".claude" / "settings.json"
    datei.write_text(SETTINGS, encoding="utf-8")
    p = {"model": "sonnet", "effort": "medium"}
    ergebnis = asyncio.run(profil.schreibe_auf_maschine(sftp, p))
    assert ergebnis["geschrieben"] == {"model": "sonnet", "effortLevel": "medium"}, ergebnis
    assert ergebnis["unveraendert"] is False and ergebnis["sicherung"], ergebnis
    neu = datei.read_text(encoding="utf-8")
    alt_zeilen, neu_zeilen = SETTINGS.splitlines(), neu.splitlines()
    anders = [z for z in neu_zeilen if z not in alt_zeilen]
    # genau drei Zeilen: der neue Modell-Wert, die angefügte Stufe — und die
    # bisher letzte Zeile, die dafür ein Komma bekommt. Sonst NICHTS: die von
    # Hand einzeilig geschriebenen Listen bleiben einzeilig.
    assert anders == ['  "model": "sonnet",',
                      '  "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo fertig"}]}]},',
                      '  "effortLevel": "medium"'], anders
    assert len(neu_zeilen) == len(alt_zeilen) + 1
    daten = json.loads(neu)
    vorher = json.loads(SETTINGS)
    assert {k: v for k, v in daten.items() if k not in ("model", "effortLevel")} == \
        {k: v for k, v in vorher.items() if k != "model"}, "alle anderen Schlüssel unverändert"
    assert list(daten)[:4] == list(vorher), "Reihenfolge bleibt, Neues kommt ans Ende"
    assert "ÄÖÜ_HINWEIS" in neu and neu.endswith("}\n"), "Umlaute und Zeilenende bleiben"
    assert (heim / ".claude" / "settings.json.dashboard-sicherung").read_text(encoding="utf-8") == SETTINGS
    assert not (heim / ".claude" / "settings.json.dashboard-neu").exists()
    # zweiter Lauf: nichts zu tun, nichts angefasst
    stempel = datei.stat().st_mtime_ns
    assert asyncio.run(profil.schreibe_auf_maschine(sftp, p))["unveraendert"] is True
    assert datei.stat().st_mtime_ns == stempel
    # leerer Profil-Wert lässt den Schlüssel auf der Maschine in Ruhe
    asyncio.run(profil.schreibe_auf_maschine(sftp, {"model": None, "effort": "high"}))
    daten = json.loads(datei.read_text(encoding="utf-8"))
    assert (daten["model"], daten["effortLevel"]) == ("sonnet", "high"), daten
    leer = asyncio.run(profil.schreibe_auf_maschine(sftp, {"model": None, "effort": None}))
    assert leer["geschrieben"] == {} and "nichts zu schreiben" in leer["hinweis"], leer
    assert leer["unveraendert"] is True
    # kaputtes JSON wird nicht angefasst
    datei.write_text('{"model": "opus",', encoding="utf-8")
    try:
        asyncio.run(profil.schreibe_auf_maschine(sftp, p))
        raise AssertionError("kaputtes JSON muss abgelehnt werden")
    except profil.ProfilFehler as exc:
        assert "nicht angefasst" in str(exc), exc
    assert datei.read_text(encoding="utf-8") == '{"model": "opus",'
    # noch keine Datei: sie entsteht mit genau diesen zwei Schlüsseln
    datei.unlink()
    frisch = asyncio.run(profil.schreibe_auf_maschine(sftp, p))
    assert frisch["sicherung"] is None and json.loads(datei.read_text()) == {"model": "sonnet", "effortLevel": "medium"}
    # Tabs als Einrückung bleiben Tabs
    text, geaendert = profil.fuege_ein('{\n\t"a": 1\n}', {"model": "x"})
    assert geaendert and text == '{\n\t"a": 1,\n\t"model": "x"\n}', repr(text)
    # leeres Objekt, einzeilige Datei, Klammern und Anführungszeichen im Nachbarn
    assert json.loads(profil.fuege_ein("{}", {"model": "x"})[0]) == {"model": "x"}
    eng, _ = profil.fuege_ein('{"a":"}{\\"","model":"alt","z":[1,{"q":"]"}]}',
                              {"model": "neu", "effortLevel": "low"})
    assert eng == '{"a":"}{\\"","model":"neu","z":[1,{"q":"]"}], "effortLevel": "low"}', eng


def test_was_laeuft_meldet_die_sitzung(ws: Path) -> None:
    ms, _config, ae = _frisch(ws)
    from datetime import datetime, timedelta
    from app import profil
    root = ws / "mailboxes"
    (root / "werkstatt").mkdir(parents=True, exist_ok=True)
    assert profil.sitzungen(root, "werkstatt") == [], "ohne Meldung: unbekannt"
    ae.aendere("werkstatt", {"model": "sonnet", "effort": "medium", "profil_auf_maschine": True})
    assert profil.profil("werkstatt")["auf_maschine"] is True
    t = _tools(ms, identity="werkstatt")
    antwort = t["session_status"](model="claude-opus-5-5", effort="high", project="zeitalter")
    assert antwort["gemeldet"]["modell"] == "claude-opus-5-5" and antwort["gemeldet"]["effort"] == "high", antwort
    assert antwort["profil"] == {"model": "sonnet", "effort": "medium"}, "zum Vergleich: das Soll"
    assert "error" in t["session_status"](model="opus", effort="ultra")
    laeuft = profil.sitzungen(root, "werkstatt")
    assert len(laeuft) == 1 and laeuft[0]["projekt"] == "zeitalter" and laeuft[0]["minuten"] == 0, laeuft
    # die Verbrauchsmeldung kennt nur das Modell — die Stufe bleibt stehen
    profil.melde_sitzung(root, "werkstatt", modell="claude-sonnet-5-5", projekt="zeitalter",
                         quelle="telemetrie")
    eintrag = profil.sitzungen(root, "werkstatt")[0]
    assert (eintrag["modell"], eintrag["effort"], eintrag["quelle"]) == ("claude-sonnet-5-5", "high", "telemetrie")
    # Unsinn als Modellname wird nicht gespeichert
    profil.melde_sitzung(root, "werkstatt", modell="opus; rm -rf", projekt="anderes")
    assert "modell" not in next(e for e in profil.sitzungen(root, "werkstatt") if e["projekt"] == "anderes")
    # nach 12 h gilt die Meldung nicht mehr → wieder unbekannt
    spaeter = datetime.now().astimezone() + timedelta(hours=13)
    assert profil.sitzungen(root, "werkstatt", jetzt=spaeter) == []
    # das neue Feld im Dialog: nur an/aus
    assert ae.pruefe("profil_auf_maschine", True) is True
    try:
        ae.pruefe("profil_auf_maschine", "ja")
        raise AssertionError("nur an/aus")
    except ae.EinstellungFehler:
        pass
    assert "session_status" in ms.mcp_scope.TOKEN_GRUNDTOOLS, "auch Token-Maschinen melden sich"


# --- #78 --------------------------------------------------------------------

# Gefaktes claude für die Subagenten-Fälle: hält Argumente und die
# Umgebungsvariable fest und spielt einen Lauf nach, in dem ein Subagent
# gestartet (bzw. sein Start verweigert) wird — Form wie mit 2.1.337 gemessen.
FAKE_SUB = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
hier = Path(__file__).resolve().parent
if "--help" in sys.argv:
    print("--effort <x>\n--max-budget-usd <x>"); sys.exit(0)
auftrag = sys.stdin.read()
(hier / "argv.json").write_text(json.dumps(sys.argv[1:]))
(hier / "env.json").write_text(json.dumps({"modell": os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL")}))
ev = lambda o: print(json.dumps(o), flush=True)
ev({"type": "system", "subtype": "init", "session_id": "11111111-2222-3333-4444-555555555555",
    "model": "claude-haiku-5-5", "tools": ["Task", "Bash"],
    "agents": ["claude", "Explore", "general-purpose", "suche", "brandneu"]})
if "verweigert" in auftrag:
    ev({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Agent",
        "input": {"subagent_type": "Explore", "prompt": "such"}}]}})
    ev({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True,
        "content": "Agent type 'Explore' has been denied by permission rule 'Agent(Explore)' from cliArg."}]}})
    ev({"type": "result", "result": "ohne Subagent erledigt", "is_error": False, "total_cost_usd": 0.01,
        "usage": {"input_tokens": 4, "output_tokens": 9}, "session_id": "11111111-2222-3333-4444-555555555555",
        "modelUsage": {"claude-haiku-5-5": {"costUSD": 0.01}}, "subagent_stats": {"spawned": 0, "by_type": {}}})
else:
    ev({"type": "result", "result": "FERTIG", "is_error": False, "total_cost_usd": 0.0432,
        "usage": {"input_tokens": 4, "output_tokens": 163}, "session_id": "11111111-2222-3333-4444-555555555555",
        "modelUsage": {"claude-haiku-5-5": {"costUSD": 0.0025}, "claude-sonnet-5-5": {"costUSD": 0.0407}},
        "subagent_stats": {"spawned": 1, "completed": 1, "by_type": {"suche": 1}}})
"""


def _fake_sub(ordner: Path):
    import agent_watcher as aw
    pfad = ordner / "claude-fake"
    pfad.write_text(FAKE_SUB, encoding="utf-8")
    pfad.chmod(0o755)
    aw._KANN.pop(str(pfad), None)
    aw._GELERNTE_SUBAGENTEN.clear()
    aw.LAUF_EINST.pop("subagenten", None)
    aw.LAUF_EINST.pop("disallowed_tools", None)
    return aw, str(pfad)


def test_subagenten_regeln_im_watcher(ws: Path) -> None:
    aw, claude = _fake_sub(ws)
    assert aw.subagenten_regeln("aus") == ["Agent", "Task"], "beide Namen des Werkzeugs"
    assert aw.subagenten_regeln("frei") == [] and aw.subagenten_regeln(None) == []
    nur = aw.subagenten_regeln("bibliothek", ["suche", "review"])
    assert nur == [f"Agent({t})" for t in sorted(aw.EINGEBAUTE_SUBAGENTEN)], nur
    assert "Agent(suche)" not in nur
    # zusammen mit den verbotenen Werkzeugen des Agenten (#73) EIN Argument
    aw.LAUF_EINST["disallowed_tools"] = "WebFetch,Bash(rm *)"
    aw.LAUF_EINST["subagenten"] = {"modus": "aus"}
    assert aw.verbotene_werkzeuge() == "WebFetch,Bash(rm *),Agent,Task"
    cmd = aw.baue_claude_cmd("claude", disallowed_tools=aw.verbotene_werkzeuge(), agents_datei="/x/agents.json")
    assert cmd[cmd.index("--disallowed-tools") + 1] == "WebFetch,Bash(rm *),Agent,Task"
    assert cmd[-2:] == ["--agents", "/x/agents.json"], cmd
    aw.LAUF_EINST.clear()


def test_subagenten_aus_bibliothek_und_festes_modell(ws: Path) -> None:
    """Akzeptanz: „aus" sperrt das Werkzeug; „frei, haiku" lässt Subagenten
    mit dem festen Modell laufen — sichtbar im Verbrauch; eine verweigerte
    Subagenten-Art steht unter `verweigert` im Lauf."""
    aw, claude = _fake_sub(ws)
    lies = lambda n: json.loads((ws / n).read_text(encoding="utf-8"))
    # aus
    aw.LAUF_EINST["subagenten"] = {"modus": "aus", "namen": [], "datei": None, "modell": None}
    lauf: dict = {}
    aw.run_claude_sitzung(None, "worker", "t1", claude, "bau das", ws, False, lauf_meta=lauf)
    argv = lies("argv.json")
    assert argv[argv.index("--disallowed-tools") + 1] == "Agent,Task" and "--agents" not in argv, argv
    assert lauf.get("subagenten_modus") == "aus", lauf
    assert lies("env.json") == {"modell": None}
    # nur Bibliothek + festes Modell
    bib = ws / "agents.json"
    bib.write_text(json.dumps({"suche": {"description": "x", "prompt": "y"}}), encoding="utf-8")
    assert aw.lade_subagenten_namen(bib) == ["suche"] and aw.lade_subagenten_namen(ws / "fehlt.json") == []
    aw.LAUF_EINST["subagenten"] = {"modus": "bibliothek", "namen": ["suche"], "datei": str(bib), "modell": "haiku"}
    lauf, verbrauch = {}, {}
    result, _log, rc = aw.run_claude_sitzung(None, "worker", "t2", claude, "verweigert: nimm Explore", ws, False,
                                             verbrauch=verbrauch, lauf_meta=lauf)
    argv = lies("argv.json")
    verbote = argv[argv.index("--disallowed-tools") + 1].split(",")
    assert "Agent(Explore)" in verbote and "Agent(general-purpose)" in verbote and "Agent(suche)" not in verbote, verbote
    assert argv[argv.index("--agents") + 1] == str(bib), argv
    assert lies("env.json") == {"modell": "haiku"}, "festes Modell als CLAUDE_CODE_SUBAGENT_MODEL"
    assert rc == 0 and lauf["verweigert"] == [{"tool": "Agent", "eingabe": lauf["verweigert"][0]["eingabe"]}], lauf
    assert "subagenten" not in lauf, "keiner gestartet"
    assert "nur Bibliothek" in _log and "nicht freigegeben" not in _log, \
        f"der Hinweis nennt die Regel, nicht eine fehlende Freigabe: {_log}"
    # der neue eingebaute Typ aus dem init-Event ist ab dem nächsten Lauf gesperrt
    assert "brandneu" in aw._GELERNTE_SUBAGENTEN
    aw.run_claude_sitzung(None, "worker", "t3", claude, "bau das", ws, False, lauf_meta={})
    argv = lies("argv.json")
    assert "Agent(brandneu)" in argv[argv.index("--disallowed-tools") + 1].split(","), argv
    # frei mit festem Modell: Subagent läuft, Kosten je Modell stehen im Verbrauch
    aw.LAUF_EINST["subagenten"] = {"modus": "frei", "namen": ["suche"], "datei": str(bib), "modell": "sonnet"}
    lauf, verbrauch = {}, {}
    aw.run_claude_sitzung(None, "worker", "t4", claude, "bau das", ws, False, verbrauch=verbrauch, lauf_meta=lauf)
    argv = lies("argv.json")
    assert "--disallowed-tools" not in argv and "--agents" in argv, argv
    assert lies("env.json") == {"modell": "sonnet"}
    assert lauf["subagenten"] == {"gestartet": 1, "typen": {"suche": 1}}, lauf
    assert verbrauch["modelle"] == {"claude-haiku-5-5": 0.0025, "claude-sonnet-5-5": 0.0407}, verbrauch
    # ohne Einstellung ändert sich nichts
    aw.LAUF_EINST.clear()
    aw.run_claude_sitzung(None, "worker", "t5", claude, "bau das", ws, False, lauf_meta={})
    argv = lies("argv.json")
    assert "--disallowed-tools" not in argv and "--agents" not in argv and lies("env.json") == {"modell": None}


def test_subagenten_einstellung_und_flags(ws: Path) -> None:
    _ms, config, ae = _frisch(ws)
    from app import auto_watcher, subagenten
    assert sorted(subagenten.bibliothek()) == ["review", "suche"], "Bibliothek aus agents/ im Repo"
    bib = json.loads(subagenten.als_json())
    assert bib["suche"]["model"] == "haiku" and bib["suche"]["tools"] == ["Read", "Grep", "Glob"], bib["suche"]
    assert bib["review"]["model"] == "sonnet" and bib["review"]["prompt"], bib["review"]
    f = auto_watcher._subagenten_flags
    assert f({}) == ""
    assert f({"subagenten": "aus"}) == " --subagenten aus"
    assert f({"subagenten": "bibliothek", "subagenten_modell": "haiku"}) == \
        " --subagenten bibliothek --subagenten-datei .agent-dashboard/agents.json --subagenten-modell haiku"
    assert f({"subagenten": "alles; rm -rf ~", "subagenten_modell": "$(id)"}) == ""
    ae.aendere("werkstatt", {"subagenten": "aus", "subagenten_modell": "haiku"})
    cfg = auto_watcher._ssh_cfg(_agent(config, "werkstatt"))
    assert f(cfg) == " --subagenten aus --subagenten-modell haiku", cfg
    try:
        ae.pruefe("subagenten", "manchmal")
        raise AssertionError("nur aus | bibliothek | frei")
    except ae.EinstellungFehler:
        pass
    # die Liste der Verbote: fremde Einträge bleiben, unsere werden ersetzt
    alt = ["Bash(rm *)", "Agent", "Agent(Explore)", "Agent(eigener-typ)", "Task"]
    assert subagenten.deny_liste(alt, "frei") == ["Bash(rm *)", "Agent(eigener-typ)"]
    assert subagenten.deny_liste(alt, "aus") == ["Bash(rm *)", "Agent(eigener-typ)", "Agent", "Task"]
    nur = subagenten.deny_liste(["Bash(rm *)"], "bibliothek")
    assert nur[0] == "Bash(rm *)" and "Agent(Explore)" in nur and "Agent" not in nur, nur


def test_subagenten_regeln_auf_die_maschine(ws: Path) -> None:
    """Akzeptanz Handbetrieb: die Datei enthält nur die geänderten Schlüssel
    zusätzlich, der Rest ist byte-gleich."""
    _ms, _config, _ae = _frisch(ws)
    from app import profil
    from tests.sftp_doppel import SftpDoppel
    sftp = SftpDoppel(ws / "maschine")
    heim = ws / "maschine" / "home"
    (heim / ".claude").mkdir(parents=True)
    datei = heim / ".claude" / "settings.json"
    datei.write_text(SETTINGS, encoding="utf-8")
    aus = {"model": None, "effort": None, "subagenten": "aus", "subagenten_modell": "haiku"}
    ergebnis = asyncio.run(profil.schreibe_auf_maschine(sftp, aus))
    assert ergebnis["geschrieben"] == {"env.CLAUDE_CODE_SUBAGENT_MODEL": "haiku",
                                       "permissions.deny": ["Agent", "Task"]}, ergebnis
    neu = datei.read_text(encoding="utf-8")
    anders = [z for z in neu.splitlines() if z not in SETTINGS.splitlines()]
    assert anders == ['    "deny": ["Agent", "Task"]',
                      '  "env": {"ÄÖÜ_HINWEIS": "bleibt — auch Umlaute", "CLAUDE_CODE_SUBAGENT_MODEL": "haiku"},'], anders
    assert len(neu.splitlines()) == len(SETTINGS.splitlines()), "keine Zeile kam dazu, keine fiel weg"
    daten = json.loads(neu)
    assert daten["permissions"]["allow"] == ["Bash(git *)", "Read"] and daten["model"] == "opus", daten
    assert ergebnis["bibliothek"] == [], "im Modus aus keine Bibliothek"
    # Modus-Wechsel: nur Bibliothek → eingebaute Typen einzeln gesperrt, Dateien liegen bereit
    nur = {**aus, "subagenten": "bibliothek"}
    ergebnis = asyncio.run(profil.schreibe_auf_maschine(sftp, nur))
    deny = json.loads(datei.read_text(encoding="utf-8"))["permissions"]["deny"]
    assert "Agent" not in deny and "Agent(Explore)" in deny and "Agent(general-purpose)" in deny, deny
    assert sorted(ergebnis["bibliothek"]) == ["review", "suche"], ergebnis
    suche = (heim / ".claude" / "agents" / "suche.md").read_text(encoding="utf-8")
    assert suche.startswith("---\nname: suche") and "model: haiku" in suche
    # ein eigenes Verbot des Menschen und ein eigener Subagent bleiben
    daten = json.loads(datei.read_text(encoding="utf-8"))
    daten["permissions"]["deny"].insert(0, "Bash(rm *)")
    datei.write_text(json.dumps(daten, indent=2), encoding="utf-8")
    (heim / ".claude" / "agents" / "eigener.md").write_text("---\nname: eigener\n---\nx", encoding="utf-8")
    frei = {**aus, "subagenten": "frei"}
    ergebnis = asyncio.run(profil.schreibe_auf_maschine(sftp, frei))
    assert json.loads(datei.read_text(encoding="utf-8"))["permissions"]["deny"] == ["Bash(rm *)"]
    assert ergebnis["bibliothek"] == [] and (heim / ".claude" / "agents" / "eigener.md").exists()
    # nichts eingestellt: die Regeln auf der Maschine bleiben, wie sie sind
    stempel = datei.read_text(encoding="utf-8")
    asyncio.run(profil.schreibe_auf_maschine(sftp, {"model": None, "effort": None,
                                                    "subagenten": None, "subagenten_modell": None}))
    assert datei.read_text(encoding="utf-8") == stempel
    # Datei ohne permissions/env: beide Objekte entstehen, sonst ändert sich nichts
    datei.write_text('{\n  "model": "opus"\n}\n', encoding="utf-8")
    asyncio.run(profil.schreibe_auf_maschine(sftp, aus))
    assert datei.read_text(encoding="utf-8") == (
        '{\n  "model": "opus",\n  "env": {\n    "CLAUDE_CODE_SUBAGENT_MODEL": "haiku"\n  },\n'
        '  "permissions": {\n    "deny": [\n      "Agent",\n      "Task"\n    ]\n  }\n}\n'), datei.read_text()


# --- #77 --------------------------------------------------------------------

def _post(root: Path, agent: str, env: dict, vor_min: float = 0, ordner: str = "inbox") -> None:
    from datetime import datetime, timedelta
    ziel = root / agent / ordner
    ziel.mkdir(parents=True, exist_ok=True)
    zeit = (datetime.now().astimezone() - timedelta(minutes=vor_min)).isoformat(timespec="seconds")
    daten = {"id": env.get("id"), "kind": "task", "created_at": zeit, **env}
    (ziel / f"{daten['id']}.json").write_text(json.dumps(daten), encoding="utf-8")


def test_gesundheit_postfach_und_wer_liest(ws: Path) -> None:
    """Akzeptanz: eine Maschine ohne Automatik und ohne Wache zeigt „liest:
    niemand" und das Alter der ältesten offenen Post; der hängende
    Watcher-Task aus #69 fällt als „Watcher · 11 Tage" sofort auf."""
    import os
    import time
    from datetime import datetime, timedelta
    _ms, config, _ae = _frisch(ws)
    from app import gesundheit as g
    root = ws / "mailboxes"
    _post(root, "werkstatt", {"id": "task-alt"}, vor_min=16 * 1440)
    _post(root, "werkstatt", {"id": "msg-1", "kind": "message"}, vor_min=30)
    _post(root, "werkstatt", {"id": "task-geplant",
                              "nicht_vor": (datetime.now().astimezone() + timedelta(days=1)).isoformat()})
    elf_tage = (datetime.now().astimezone() - timedelta(days=11)).isoformat(timespec="seconds")
    _post(root, "werkstatt", {"id": "task-haengt", "claim_von": "watcher", "claimed_at": elf_tage,
                              "zuletzt_aktiv": elf_tage}, ordner="inbox/.processing")
    _post(root, "werkstatt", {"id": "task-frage", "status": "needs_confirm", "claimed_at": elf_tage},
          ordner="inbox/.processing")
    (root / "orchestrator" / "inbox").mkdir(parents=True)
    p = g.postfach(root, "werkstatt")
    assert p["arten"] == {"task": 1, "message": 1} and p["offen"] == 2, p
    assert p["aeltestes_min"] >= 16 * 1440 - 1, "geplante Tasks zählen nicht als liegende Post"
    haengt = next(t for t in p["in_arbeit"] if t["id"] == "task-haengt")
    assert haengt["von"] == "watcher" and haengt["minuten"] // 1440 == 11, haengt
    assert g.wer_liest(root, "werkstatt", set()) == {"wer": "niemand", "aktiv_min": None}
    assert g.wer_liest(root, "werkstatt", {"werkstatt"})["wer"] == "automatik", "IST-Zustand des Managers"
    marke = root / "werkstatt" / ".aktiv"
    marke.touch()
    assert g.wer_liest(root, "werkstatt", set())["wer"] == "sitzung", "MCP-Aktivität < 5 min"
    os.utime(marke, (time.time() - 3600, time.time() - 3600))
    liest = g.wer_liest(root, "werkstatt", set())
    assert liest["wer"] == "niemand" and liest["aktiv_min"] == 60, liest
    # die Zeilen der Übersicht: konfigurierte Agenten + reine Postfächer
    z = {x["agent"]: x for x in g.zeilen(root, set(), {"werkstatt": 9100, "notebook": 9101})}
    assert set(z) == {"werkstatt", "notebook", "orchestrator"}, set(z)
    w = z["werkstatt"]
    assert w["typ"] == "ssh" and w["ampel"]["liest"] == "rot" and w["ampel"]["post"] == "rot", w["ampel"]
    assert w["ampel"]["erreichbar"] == "grau", "noch nie per SSH geprüft: unbekannt, nicht grün"
    assert z["notebook"]["typ"] == "token" and z["notebook"]["ampel"]["mcp"] == "gruen"
    assert z["notebook"]["ampel"]["liest"] == "gelb", "niemand, aber auch keine Post"
    assert z["orchestrator"]["typ"] == "postfach" and z["orchestrator"]["ampel"]["post"] == "gruen"


def test_gesundheit_fern_befunde_ohne_persoenliches(ws: Path) -> None:
    """Akzeptanz: Version und Anmeldung werden ohne Nebenwirkung ermittelt —
    und von der Anmeldung bleibt nichts Persönliches hängen."""
    _ms, _config, _ae = _frisch(ws)
    from app import gesundheit as g
    ausgabe = "\n".join([
        "@@os=Linux", "@@claude=/home/dev/.local/bin/claude", "@@version=2.1.300 (Claude Code)",
        '@@auth={"loggedIn":true,"authMethod":"claude.ai","email":"jemand@example.org",'
        '"orgName":"Firma GmbH","orgId":"abc","subscriptionType":"max","loginExpiresAt":"2099-01-01T00:00:00Z"}',
        "@@tunnel=ok", "@@mcp=ja", "@@tmux=nein", "Willkommensgruß der Shell ohne Markierung"])
    w = g.werte_aus(ausgabe)
    assert w["claude"] == {"pfad": "/home/dev/.local/bin/claude", "version": "2.1.300"}, w
    assert w["auth"] == {"angemeldet": True, "art": "claude.ai", "abo": "max",
                         "gilt_bis": "2099-01-01T00:00:00Z"}, w["auth"]
    assert "example.org" not in json.dumps(w) and "Firma" not in json.dumps(w), "keine Mail, keine Organisation"
    assert (w["tunnel"], w["mcp_registriert"], w["tmux"], w["os"]) == ("ok", True, False, "Linux")
    leer = g.werte_aus("irgendwas\n@@claude=\n@@auth=kaputt{")
    assert leer["claude"] == {"pfad": None, "version": None} and leer["auth"] is None, leer
    # der Prüfbefehl liest nur — keine schreibenden Befehle, der Port ist eine Zahl
    befehl = g.pruef_befehl(9100)
    assert "/dev/tcp/127.0.0.1/9100" in befehl and "auth status --json" in befehl
    for verboten in ("claude update", " rm ", "login", "logout", " > ", "mcp add"):
        assert verboten not in befehl, verboten
    assert "/dev/tcp" not in g.pruef_befehl(None)
    # Ampeln aus den Befunden: zwei Maschinen, eine mit älterer Version
    g.merke("werkstatt", {**w, "erreichbar": True})
    (ws / "config" / "agents_ui.yaml").write_text(
        "agents:\n  - name: neu\n    connection: {type: ssh, host: 192.0.2.11, key_file: " + str(ws / "key") + "}\n")
    g.merke("neu", {"erreichbar": True, "claude": {"pfad": "/x/claude", "version": "2.1.337"},
                    "auth": {"angemeldet": False, "art": None, "abo": None, "gilt_bis": None},
                    "tunnel": "zu", "mcp_registriert": False})
    z = {x["agent"]: x for x in g.zeilen(ws / "mailboxes", set(), {})}
    assert z["werkstatt"]["ampel"]["claude"] == "gelb", "älter als die neueste bekannte Version"
    assert z["neu"]["ampel"]["claude"] == "gruen" and z["neu"]["ampel"]["angemeldet"] == "rot"
    assert z["werkstatt"]["ampel"]["mcp"] == "gruen" and z["neu"]["ampel"]["mcp"] == "rot"
    g.merke("neu", {"erreichbar": False, "fehler": "Connection refused"})
    z = {x["agent"]: x for x in g.zeilen(ws / "mailboxes", set(), {})}
    assert z["neu"]["ampel"]["erreichbar"] == "rot" and z["neu"]["ampel"]["claude"] == "grau"
    assert g.versions_text("v2.1.5-beta") == "2.1.5" and g.versions_text("") is None


def test_niemand_liest_hinweis(ws: Path) -> None:
    from datetime import datetime, timedelta
    _ms, _config, _ae = _frisch(ws)
    from app import ereignisse, gesundheit as g
    root = ws / "mailboxes"
    _post(root, "werkstatt", {"id": "task-alt"}, vor_min=6 * 60)
    an = {"niemand_liest": {"an": True, "stunden": 4}}
    assert g.pruefe_hinweis(root, "werkstatt", {}, set()) is None, "Default aus"
    assert g.pruefe_hinweis(root, "werkstatt", an, {"werkstatt"}) is None, "die Automatik liest"
    e = g.pruefe_hinweis(root, "werkstatt", an, set())
    assert e and e["art"] == "niemand" and "1 offene Einträge (1× task)" in e["text"] and "seit 6 h" in e["text"], e
    assert g.pruefe_hinweis(root, "werkstatt", an, set()) is None, "höchstens einmal je Agent und Tag"
    morgen = datetime.now().astimezone() + timedelta(days=1)
    assert g.pruefe_hinweis(root, "werkstatt", an, set(), jetzt=morgen), "am nächsten Tag wieder"
    assert len([x for x in ereignisse.lies(root, "werkstatt")["eintraege"] if x["art"] == "niemand"]) == 2
    # abbestellt bzw. pausiert
    uebermorgen = morgen + timedelta(days=1)
    assert g.pruefe_hinweis(root, "werkstatt", {"niemand_liest": {"an": True, "ohne": ["werkstatt"]}},
                            set(), jetzt=uebermorgen) is None
    pause = {"niemand_liest": {"an": True, "pause_bis": {"werkstatt": (uebermorgen + timedelta(days=3)).isoformat()}}}
    assert g.pruefe_hinweis(root, "werkstatt", pause, set(), jetzt=uebermorgen) is None
    # junge Post oder gar keine: kein Hinweis
    _post(root, "notebook", {"id": "task-neu"}, vor_min=10)
    assert g.pruefe_hinweis(root, "notebook", an, set()) is None
    (root / "leer" / "inbox").mkdir(parents=True)
    assert g.pruefe_hinweis(root, "leer", an, set()) is None
    # der Push dazu trägt die Knöpfe „1 Woche Pause" / „Abbestellen"
    from app import events
    bündler = events.EreignisPush(sperre_s=0)
    bündler.baseline(root)
    _post(root, "erp", {"id": "task-alt"}, vor_min=6 * 60)
    g.pruefe_hinweis(root, "erp", an, set())
    meldungen = [m for m in bündler.verarbeite(root, {"erp"}) if m.get("art") == "niemand"]
    assert len(meldungen) == 1 and meldungen[0]["optionen"] == ["pause7", "abbestellen"], meldungen


# --- #74 --------------------------------------------------------------------

def _otlp(sitzung: str, zeit_ns: int, kosten: float, tokens: dict, modell: str = "claude-opus-5-5",
          effort: str = "high", quelle: str = "main") -> dict:
    """Eine Meldung in der Form, die Claude Code 2.1.337 wirklich schickt —
    samt der persönlichen Attribute, die NICHT gespeichert werden dürfen."""
    gemein = [{"key": "user.id", "value": {"stringValue": "geheime-nutzer-id"}},
              {"key": "session.id", "value": {"stringValue": sitzung}},
              {"key": "organization.id", "value": {"stringValue": "geheime-org"}},
              {"key": "user.email", "value": {"stringValue": "jemand@example.org"}},
              {"key": "user.account_uuid", "value": {"stringValue": "geheimes-konto"}},
              {"key": "terminal.type", "value": {"stringValue": "ssh-session"}},
              {"key": "model", "value": {"stringValue": modell}},
              {"key": "query_source", "value": {"stringValue": quelle}},
              {"key": "effort", "value": {"stringValue": effort}}]
    punkt = lambda wert, extra=(): {"attributes": gemein + list(extra), "timeUnixNano": str(zeit_ns),
                                    "startTimeUnixNano": str(zeit_ns - 10**9), "asDouble": wert}
    return {"resourceMetrics": [{
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
        "scopeMetrics": [{"scope": {"name": "com.anthropic.claude_code"}, "metrics": [
            {"name": "claude_code.session.count", "sum": {"aggregationTemporality": 1, "isMonotonic": True,
                                                         "dataPoints": [punkt(1)]}},
            {"name": "claude_code.cost.usage", "unit": "USD",
             "sum": {"aggregationTemporality": 1, "isMonotonic": True, "dataPoints": [punkt(kosten)]}},
            {"name": "claude_code.token.usage", "unit": "tokens",
             "sum": {"aggregationTemporality": 1, "isMonotonic": True, "dataPoints": [
                 punkt(n, [{"key": "type", "value": {"stringValue": art}}]) for art, n in tokens.items()]}},
            {"name": "claude_code.active_time.total", "unit": "s",
             "sum": {"aggregationTemporality": 1, "isMonotonic": True, "dataPoints": [punkt(12.5)]}},
        ]}]}]}


def test_verbrauchsmeldung_wird_verbucht(ws: Path) -> None:
    """Akzeptanz: eine interaktive Sitzung erzeugt einen Verbrauchseintrag —
    je Tag und Modell, Zuwächse aufaddiert, nichts Persönliches gespeichert."""
    import time
    from datetime import datetime
    _ms, _config, ae = _frisch(ws)
    from app import profil, telemetrie as tm
    root = ws / "mailboxes"
    jetzt = datetime.now().astimezone()
    ns = int(time.time() * 1e9)
    tokens = {"input": 20, "output": 400, "cacheRead": 24000, "cacheCreation": 0}
    assert tm.uebersicht(root, "werkstatt") is None, "noch nie gemeldet"
    r = tm.nimm_an(root, "werkstatt", _otlp("sitz-1", ns, 0.25, tokens), jetzt)
    assert r == {"punkte": 6, "verbucht": 6}, r
    # der Exporter wiederholt dieselbe Meldung nach einem Netzfehler: zählt nicht doppelt
    assert tm.nimm_an(root, "werkstatt", _otlp("sitz-1", ns, 0.25, tokens), jetzt)["verbucht"] == 0
    # nächste Meldung (Zuwachs) und eine zweite Sitzung mit anderem Modell
    tm.nimm_an(root, "werkstatt", _otlp("sitz-1", ns + 60 * 10**9, 0.5, {"input": 5, "output": 100}), jetzt)
    tm.nimm_an(root, "werkstatt", _otlp("sitz-2", ns, 0.04, {"input": 3, "output": 30},
                                        modell="claude-haiku-5-5", effort="low", quelle="subagent"), jetzt)
    u = tm.uebersicht(root, "werkstatt", jetzt)
    assert u["heute"]["tokens"] == 20 + 400 + 24000 + 5 + 100 + 3 + 30, u["heute"]
    assert abs(u["heute"]["kosten"] - 0.79) < 1e-9 and u["heute"]["sitzungen"] == 2, u["heute"]
    assert u["heute"]["aktiv_s"] == 37.5, u["heute"]
    assert [(m["modell"], round(m["kosten"], 2)) for m in u["modelle"]] == \
        [("claude-opus-5-5", 0.75), ("claude-haiku-5-5", 0.04)], u["modelle"]
    assert {s["effort"]: round(s["kosten"], 2) for s in u["stufen"]} == {"high": 0.75, "low": 0.04}
    assert {q["quelle"]: round(q["kosten"], 2) for q in u["quellen"]} == {"main": 0.75, "subagent": 0.04}
    assert len(u["tage"]) == 7 and u["tage"][1]["tokens"] == 0
    roh = (root / "werkstatt" / tm.DATEI).read_text(encoding="utf-8")
    for geheim in ("example.org", "geheime-nutzer-id", "geheime-org", "geheimes-konto", "ssh-session"):
        assert geheim not in roh, f"{geheim} darf nicht gespeichert werden"
    # „was läuft" (#75) kennt jetzt Modell UND Stufe — aus der Meldung
    laeuft = profil.sitzungen(root, "werkstatt")
    assert laeuft and laeuft[0]["quelle"] == "telemetrie" and laeuft[0]["effort"] in ("high", "low"), laeuft
    # Tagesbericht nennt die Sitzungen getrennt
    assert tm.heute_kurz(root, "werkstatt")["tokens"] == u["heute"]["tokens"]
    from app import tagesbericht
    bericht = tagesbericht.erstelle(root, "werkstatt")
    assert bericht["sitzungen"]["kosten"] == u["heute"]["kosten"] and "Sitzungen 0,79 $" in bericht["kurz"], bericht["kurz"]
    # kumulative Summen (wären Gesamtstände, keine Zuwächse) und Unsinn werden nicht aufaddiert
    kumulativ = _otlp("sitz-3", ns + 10**9, 99.0, {"input": 10**9})
    for m in kumulativ["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]:
        m["sum"]["aggregationTemporality"] = 2
    assert tm.nimm_an(root, "werkstatt", kumulativ, jetzt) == {"punkte": 0, "verbucht": 0}
    for unsinn in (None, [], {"resourceMetrics": "x"}, {"resourceMetrics": [{"scopeMetrics": [{"metrics": [{"name": 5}]}]}]}):
        assert tm.nimm_an(root, "werkstatt", unsinn, jetzt)["verbucht"] == 0
    assert abs(tm.uebersicht(root, "werkstatt", jetzt)["heute"]["kosten"] - 0.79) < 1e-9
    # abschaltbar je Agent: „aus" verwirft die Meldung
    ae.aendere("werkstatt", {"verbrauchsmeldung": False})
    aus = tm.nimm_an(root, "werkstatt", _otlp("sitz-4", ns + 5 * 10**9, 5.0, {"input": 1}), jetzt)
    assert aus.get("aus") is True and abs(tm.uebersicht(root, "werkstatt", jetzt)["heute"]["kosten"] - 0.79) < 1e-9


def test_verbrauchsmeldung_tagesgrenze_nur_gemeldet(ws: Path) -> None:
    import time
    from datetime import datetime
    _ms, _config, ae = _frisch(ws)
    from app import ereignisse, telemetrie as tm
    root = ws / "mailboxes"
    ae.aendere("werkstatt", {"max_kosten_tag": 1})
    jetzt = datetime.now().astimezone()
    ns = int(time.time() * 1e9)
    tm.nimm_an(root, "werkstatt", _otlp("s", ns, 0.6, {"input": 1}), jetzt)
    kosten_ev = lambda: [e for e in ereignisse.lies(root, "werkstatt")["eintraege"] if e["art"] == "kosten"]
    assert kosten_ev() == [], "unter der Grenze: nichts"
    tm.nimm_an(root, "werkstatt", _otlp("s", ns + 10**9, 0.6, {"input": 1}), jetzt)
    e = kosten_ev()
    assert len(e) == 1 and "nur zur Kenntnis" in e[0]["text"] and e[0]["details"]["handbetrieb"] is True, e
    tm.nimm_an(root, "werkstatt", _otlp("s", ns + 2 * 10**9, 0.6, {"input": 1}), jetzt)
    assert len(kosten_ev()) == 1, "einmal je Tag"
    # keine Sperre: die Tagessperre der Automatik (#55) bleibt davon unberührt
    from app import kosten
    assert kosten.gesperrt(root, "werkstatt") is None


def test_verbrauchsmeldung_einrichten(ws: Path) -> None:
    _ms, _config, _ae = _frisch(ws)
    from app import profil, telemetrie as tm
    from tests.sftp_doppel import SftpDoppel
    sftp = SftpDoppel(ws / "maschine")
    heim = ws / "maschine" / "home"
    (heim / ".claude").mkdir(parents=True)
    datei = heim / ".claude" / "settings.json"
    datei.write_text(SETTINGS, encoding="utf-8")
    werte = tm.env_werte("http://127.0.0.1:9100" + tm.ROUTE)
    ergebnis = asyncio.run(profil.schreibe_werte(sftp, werte))
    assert ergebnis["unveraendert"] is False and ergebnis["sicherung"], ergebnis
    env = json.loads(datei.read_text(encoding="utf-8"))["env"]
    assert env == {"ÄÖÜ_HINWEIS": "bleibt — auch Umlaute", "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
                   "OTEL_METRICS_EXPORTER": "otlp", "OTEL_EXPORTER_OTLP_METRICS_PROTOCOL": "http/json",
                   "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT": "http://127.0.0.1:9100/mcp/otel/v1/metrics"}, env
    neu = datei.read_text(encoding="utf-8")
    anders = [z for z in neu.splitlines() if z not in SETTINGS.splitlines()]
    assert len(anders) == 1 and anders[0].startswith('  "env": {"ÄÖÜ_HINWEIS"'), \
        f"nur die env-Zeile ändert sich: {anders}"
    assert asyncio.run(profil.schreibe_werte(sftp, werte))["unveraendert"] is True
    # abschalten: nur der eine Schalter kippt, der Rest bleibt
    asyncio.run(profil.schreibe_werte(sftp, tm.env_werte("", an=False)))
    env = json.loads(datei.read_text(encoding="utf-8"))["env"]
    assert env["CLAUDE_CODE_ENABLE_TELEMETRY"] == "0" and env["OTEL_METRICS_EXPORTER"] == "otlp", env
    # Token-Maschine: zusätzlich der Kopf mit dem Bearer-Token
    token = tm.env_werte("https://dash.example/mcp/notebook/otel/v1/metrics", True, "Authorization=Bearer X")
    assert token[("env", "OTEL_EXPORTER_OTLP_METRICS_HEADERS")] == "Authorization=Bearer X"


# --- #79 --------------------------------------------------------------------

class _FakeKey:
    def __init__(self, kennung: str):
        self.kennung = kennung

    def get_fingerprint(self):
        return f"SHA256:{self.kennung}"

    def get_algorithm(self):
        return "ssh-ed25519"

    def export_public_key(self):
        return f"ssh-ed25519 AAAA{self.kennung}\n".encode()


class _FakeAsyncssh:
    """Gerade so viel asyncssh, wie Host-Key-Prüfung und connect_ssh brauchen
    (auf dem Host fehlt das Paket; echt läuft es in der Container-Probe)."""

    class HostKeyNotVerifiable(Exception):
        pass

    def __init__(self):
        self.server_key = _FakeKey("eins")
        self.verbunden = 0

    async def get_server_host_key(self, host, port):
        return self.server_key

    def import_public_key(self, text):
        return _FakeKey(text.split()[1][4:])

    async def connect(self, **kw):
        gemerkt = Path(kw["known_hosts"]).read_text(encoding="utf-8").splitlines()
        if f"{kw['host']} ssh-ed25519 AAAA{self.server_key.kennung}" not in gemerkt:
            raise self.HostKeyNotVerifiable("Host key is not trusted")
        self.verbunden += 1
        return "verbindung"


def _ui_maschine(config, ws: Path, name: str = "neu", bestaetigen: bool = True) -> None:
    config.KEYS_DIR.mkdir(parents=True, exist_ok=True)
    key = config.KEYS_DIR / f"{name}_key"
    key.write_text("x")
    (config.KEYS_DIR / f"{name}_key.pub").write_text("ssh-ed25519 AAAAschluessel dashboard\n")
    config.add_ui_connection(name, "192.0.2.77", 22, "dev", str(key), hostkey_bestaetigen=bestaetigen)


def test_hostkey_wird_bewusst_bestaetigt(ws: Path) -> None:
    """Akzeptanz Schritt 2: der Fingerabdruck wird gezeigt und erst nach der
    Bestätigung gemerkt — vorher verbindet niemand still (Tunnel, Terminal)."""
    _ms, config, _ae = _frisch(ws)
    from app import einrichtung as er
    from app import ssh_connect
    fake = _FakeAsyncssh()
    sys.modules["asyncssh"] = fake
    try:
        _ui_maschine(config, ws)
        conn = _agent(config, "neu")["connection"]
        assert conn["hostkey"] == "bestaetigen"
        # vor der Bestätigung: kein stilles Merken, Klartext statt Verbindung
        try:
            asyncio.run(ssh_connect.connect_ssh(conn))
            raise AssertionError("ohne Bestätigung darf nicht verbunden werden")
        except ssh_connect.HostKeyUnbestaetigt as exc:
            assert "noch nicht bestätigt" in str(exc)
        assert ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8") == "", "nichts gemerkt"
        stand = asyncio.run(er.hostkey("neu"))
        assert stand["zustand"] == "neu" and stand["fingerabdruck"] == "SHA256:eins" and not stand["ok"]
        assert "ssh-keygen -lf" in stand["vergleich_befehl"]
        # ein anderer Fingerabdruck als der angezeigte wird NICHT bestätigt
        try:
            asyncio.run(er.hostkey_bestaetigen("neu", "SHA256:falsch"))
            raise AssertionError("falscher Fingerabdruck muss scheitern")
        except er.EinrichtungFehler:
            pass
        assert asyncio.run(er.hostkey_bestaetigen("neu", "SHA256:eins"))["geaendert"] is True
        assert asyncio.run(er.hostkey("neu"))["zustand"] == "bestaetigt"
        assert asyncio.run(ssh_connect.connect_ssh(conn)) == "verbindung"
        # idempotent: noch einmal bestätigen ändert nichts
        vorher = ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8")
        assert asyncio.run(er.hostkey_bestaetigen("neu", "SHA256:eins"))["geaendert"] is False
        assert ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8") == vorher
        # der Rechner zeigt plötzlich einen ANDEREN Schlüssel: Zustand „geaendert",
        # ersetzt wird nur ausdrücklich — und fremde Zeilen bleiben stehen
        with open(ssh_connect.KNOWN_HOSTS, "a", encoding="utf-8") as f:
            f.write("192.0.2.99 ssh-ed25519 AAAAandere\n")
        fake.server_key = _FakeKey("zwei")
        stand = asyncio.run(er.hostkey("neu"))
        assert stand["zustand"] == "geaendert" and stand["gemerkt"] == "SHA256:eins", stand
        try:
            asyncio.run(er.hostkey_bestaetigen("neu", "SHA256:zwei"))
            raise AssertionError("ein gemerkter anderer Schlüssel wird nicht still ersetzt")
        except er.EinrichtungFehler as exc:
            assert "ANDERER" in str(exc)
        asyncio.run(er.hostkey_bestaetigen("neu", "SHA256:zwei", ersetzen=True))
        zeilen = ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8").splitlines()
        assert zeilen == ["192.0.2.99 ssh-ed25519 AAAAandere", "192.0.2.77 ssh-ed25519 AAAAzwei"], zeilen
        # bestehende Verbindungen ohne das Merkmal: TOFU wie bisher
        _ui_maschine(config, ws, "alt", bestaetigen=False)
        alt = dict(_agent(config, "alt")["connection"], host="192.0.2.78")
        assert asyncio.run(ssh_connect.connect_ssh(alt)) == "verbindung"
        assert "192.0.2.78 ssh-ed25519 AAAAzwei" in ssh_connect.KNOWN_HOSTS.read_text(encoding="utf-8")
    finally:
        sys.modules.pop("asyncssh", None)


def test_einrichtung_hinweise_im_klartext(ws: Path) -> None:
    """Akzeptanz Schritt 3: was fehlt, steht mit dem passenden Befehl da."""
    _ms, _config, _ae = _frisch(ws)
    from app import einrichtung as er
    from app import gesundheit
    leer = gesundheit.werte_aus("@@os=Linux\n@@claude=\n@@mcp=nein\n@@tmux=nein\n"
                                "@@python=sh: 1: python3: not found\n")
    leer["erreichbar"] = True
    assert leer["python"] is None
    befehle = [h["befehl"] for h in er.hinweise(leer)]
    assert befehle == ["sudo apt install -y python3", "curl -fsSL https://claude.ai/install.sh | bash",
                       "sudo apt install -y tmux"], befehle
    fertig = gesundheit.werte_aus('@@os=Linux\n@@claude=/home/dev/.local/bin/claude\n'
                                  '@@version=2.1.337 (Claude Code)\n@@auth={"loggedIn": false}\n'
                                  '@@mcp=ja\n@@tmux=ja\n@@python=Python 3.12.3\n')
    fertig["erreichbar"] = True
    assert fertig["python"] == "3.12.3"
    assert [h["befehl"] for h in er.hinweise(fertig)] == ["claude auth login"]
    fertig["auth"]["angemeldet"] = True
    assert er.hinweise(fertig) == []
    weg = er.hinweise({"erreichbar": False, "fehler": "Permission denied"})
    assert len(weg) == 1 and "Einrichtungsbefehl" in weg[0]["was"] and weg[0]["grund"] == "Permission denied"
    # die Adresse, die auf der Maschine schon registriert ist, wird erkannt
    assert er._registrierte_url('{"mcpServers": {"dashboard": {"type": "http", "url": "http://127.0.0.1:9000/mcp"}}}') \
        == "http://127.0.0.1:9000/mcp"
    assert er._registrierte_url("{kaputt") is None and er._registrierte_url(None) is None


def test_einrichtung_skills_und_wache_idempotent(ws: Path) -> None:
    """Akzeptanz: „Prüfen / reparieren" ändert nichts, was schon stimmt —
    und stellt wieder her, was fehlt oder abweicht."""
    _ms, _config, _ae = _frisch(ws)
    from app import einrichtung as er
    from tests.sftp_doppel import SftpDoppel
    sftp = SftpDoppel(ws / "maschine")
    heim = ws / "maschine" / "home"
    fremd = heim / ".claude" / "skills" / "eigener" / "SKILL.md"
    fremd.parent.mkdir(parents=True)
    fremd.write_text("mein eigener Skill", encoding="utf-8")
    erste = asyncio.run(er._skills_hinlegen(sftp))
    assert "inbox-wache" in erste and "dateiaustausch" in erste, erste
    quelle = (REPO / "skills" / "inbox-wache" / "SKILL.md").read_text(encoding="utf-8")
    ziel = heim / ".claude" / "skills" / "inbox-wache" / "SKILL.md"
    assert ziel.read_text(encoding="utf-8") == quelle
    stempel = ziel.stat().st_mtime_ns
    assert asyncio.run(er._skills_hinlegen(sftp)) == [], "zweiter Lauf schreibt nichts"
    assert ziel.stat().st_mtime_ns == stempel
    ziel.write_text("verbastelt", encoding="utf-8")
    assert asyncio.run(er._skills_hinlegen(sftp)) == ["inbox-wache"], "nur der abweichende Skill"
    assert fremd.read_text(encoding="utf-8") == "mein eigener Skill", "fremde Skills bleiben"
    skript = er._wache_skript()
    assert skript is not None and skript.name == "inbox_wache.py"
    assert asyncio.run(er._wache_hinlegen(sftp, skript)) is True
    assert (heim / ".agent-dashboard" / "inbox_wache.py").read_text(encoding="utf-8") == \
        skript.read_text(encoding="utf-8")
    assert asyncio.run(er._wache_hinlegen(sftp, skript)) is False
    # der Skill nennt genau den Pfad, an den das Skript gelegt wird
    assert "~/" + er.WACHE_REMOTE in quelle


def test_einrichtung_probe(ws: Path) -> None:
    """Akzeptanz Schritt 6: Testnachricht — wartet, gelesen, beantwortet."""
    _ms, config, _ae = _frisch(ws)
    from app import einrichtung as er
    from app.mailbox import Mailbox
    root = ws / "mailboxes"
    assert er.probe_stand(root, "werkstatt")["zustand"] == "keine"
    start = er.probe_starten(root, "werkstatt")
    post = Mailbox(root, "werkstatt").read_inbox()
    assert len(post) == 1 and post[0]["kind"] == "message" and post[0]["weckt"] is False
    assert start["code"] in post[0]["text"] and "send_message" in post[0]["text"]
    stand = er.probe_stand(root, "werkstatt", set())
    assert stand["zustand"] == "wartet" and stand["liest"] == "niemand" and "Inbox-Wache" in stand["hinweis"]
    assert "hinweis" not in er.probe_stand(root, "werkstatt", {"werkstatt"}), "Automatik läuft: kein Hinweis"
    # die Maschine antwortet über den normalen Weg
    Mailbox(root, "orchestrator").post({"kind": "message", "sender": "werkstatt", "to": "orchestrator",
                                        "text": f"Probe {start['code']} angekommen"})
    assert er.probe_stand(root, "werkstatt")["zustand"] == "beantwortet"
    # eine Antwort von jemand anderem zählt nicht; nur gelesen = „gelesen"
    zweite = er.probe_starten(root, "notebook")
    Mailbox(root, "orchestrator").post({"kind": "message", "sender": "werkstatt", "to": "orchestrator",
                                        "text": f"Probe {zweite['code']} angekommen"})
    assert er.probe_stand(root, "notebook")["zustand"] == "wartet"
    Mailbox(root, "notebook").mark_read(zweite["id"])
    stand = er.probe_stand(root, "notebook")
    assert stand["zustand"] == "gelesen" and stand["ok"] is True
    ueber = er.ueberblick(root, "werkstatt", set())
    assert ueber["probe"]["zustand"] == "beantwortet" and ueber["verbindung"]["typ"] == "ssh"
    assert ueber["wache_im_dashboard"] is True


def test_einrichtung_token_maschine(ws: Path) -> None:
    """Windows/hinter NAT: Token erzeugen, Anleitung für Claude Code/Desktop."""
    _ms, config, _ae = _frisch(ws)
    from app import einrichtung as er
    from app import mcp_token
    neu = er.token_maschine("laptop", "https://dash.example/")
    assert neu["url"] == "https://dash.example/mcp/laptop" and len(neu["token"]) >= 40
    assert neu["claude_code"] == ("claude mcp add --scope user --transport http dashboard "
                                  f"https://dash.example/mcp/laptop --header \"Authorization: Bearer {neu['token']}\"")
    datei = config.KEYS_DIR / "laptop_token"
    assert datei.read_text(encoding="utf-8").strip() == neu["token"]
    assert datei.stat().st_mode & 0o777 == 0o600
    eintrag = _agent(config, "laptop")
    assert eintrag["connection"] == {"type": "token", "token_file": str(datei)} and eintrag["source"] == "ui"
    assert neu["token"] not in config.AGENTS_UI_YAML.read_text(encoding="utf-8"), "Token nie in der Konfiguration"
    assert mcp_token.erwarteter_token("laptop") == neu["token"]
    for kaputt in ("laptop", "werkstatt", "mit leer", "../x", ""):
        try:
            er.token_maschine(kaputt, "https://dash.example")
            raise AssertionError(f"{kaputt!r} darf nicht angelegt werden")
        except er.EinrichtungFehler:
            pass
    # später zeigt die Anleitung die Adresse, aber nie wieder den Token
    spaeter = er.token_anleitung("laptop", "https://dash.example")
    assert neu["token"] not in json.dumps(spaeter) and "<Token dieser Maschine>" in spaeter["claude_code"]
    assert er.verbindung("laptop")["ok"] is True
    # MCP-Port: nur für im Dashboard angelegte SSH-Verbindungen
    _ui_maschine(config, ws, "kiste")
    assert er.setze_mcp_port("kiste", 9011) == {"port": 9011}
    assert _agent(config, "kiste")["connection"]["mcp_port"] == 9011
    assert er.verbindung("kiste")["mcp_port"] == 9011 and "authorized_keys" in er.verbindung("kiste")["setup_befehl"]
    for name, port in (("werkstatt", 9011), ("kiste", 80), ("laptop", 9011)):
        try:
            er.setze_mcp_port(name, port)
            raise AssertionError(f"{name}:{port} darf nicht gehen")
        except er.EinrichtungFehler:
            pass


class _WacheClient:
    """Spielt den MCP-Kanal für die Inbox-Wache: eine Folge von Postfach-Ständen."""

    def __init__(self, staende, stoerungen=0):
        self.staende, self.stoerungen = list(staende), stoerungen
        self.aufrufe, self.session_id, self.verbunden = [], None, 0

    def connect(self):
        if self.stoerungen > 0:
            self.stoerungen -= 1
            raise OSError("Verbindung abgelehnt")
        self.verbunden += 1

    def call(self, tool, argumente=None):
        self.aufrufe.append((tool, argumente or {}))
        if tool == "session_status":
            return {"ok": True}
        return self.staende.pop(0) if len(self.staende) > 1 else self.staende[0]


def test_inbox_wache_meldet_nur_neue_post(ws: Path) -> None:
    """Die neu geschriebene Wache: endet bei NEUER Post mit einer Liste, meldet
    Wartendes nicht alle zwei Minuten erneut, überbrückt Verbindungsfehler."""
    import contextlib
    import io

    import inbox_wache as iw
    # läuft der Test selbst in Claude Code, stünde dessen Sitzung in der
    # Umgebung — die frische Sitzung (#81) hat ihren eigenen Test
    import os
    for var in ("CLAUDE_CODE_SESSION_ID", "TMUX_PANE"):
        os.environ.pop(var, None)
    gemeldet = ws / "gemeldet.json"
    frage = {"id": "q1", "kind": "question", "sender": "planer", "text": "Welche Datenbank?\n  Bitte kurz."}
    task = {"id": "t1", "kind": "task", "sender": "orchestrator", "instruction": "Baue das Modul " + "x" * 300}
    schlaf = []
    uhr = iter(range(0, 100000, 120))

    def lauf(client, **kw):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = iw.wache(client, 120, kw.pop("max_sekunden", 0), kw.pop("alles", False), gemeldet,
                          kw.pop("status", None), schlafen=schlaf.append, uhr=lambda: next(uhr), **kw)
        return rc, aus.getvalue()

    # 1) zwei leere Abfragen, dann Post: Ende mit Liste; Status einmal beim Start
    client = _WacheClient([[], [], [frage, task]])
    rc, text = lauf(client, status={"model": "opus", "effort": "high", "project": None})
    assert rc == 0 and len(schlaf) == 2 and schlaf[0] == 120, schlaf
    assert client.aufrufe[0] == ("session_status", {"model": "opus", "effort": "high"}), client.aufrufe[0]
    assert [a[0] for a in client.aufrufe].count("session_status") == 1
    zeilen = text.splitlines()
    assert zeilen[0] == "NEUE POST im Dashboard-Postfach: 1× Rückfrage, 1× Task", zeilen[0]
    assert zeilen[1] == "- Rückfrage q1 von planer: Welche Datenbank? Bitte kurz.", zeilen[1]
    assert zeilen[2].startswith("- Task t1 von orchestrator: Baue das Modul") and len(zeilen[2]) < 200
    assert "inbox()" in zeilen[-1] and "neu starten" in zeilen[-1]
    assert json.loads(gemeldet.read_text()) == ["q1", "t1"]
    # 2) neu gestartet, die Rückfrage wartet noch: KEIN erneutes Wecken — erst die neue Nachricht
    neu = {"id": "m7", "kind": "message", "sender": "planer", "text": "Nachtrag"}
    schlaf.clear()
    rc, text = lauf(_WacheClient([[frage], [frage], [frage, neu]]))
    assert len(schlaf) == 2 and text.splitlines()[0].endswith("1× Nachricht") and "q1" not in text, text
    # 3) --alles meldet den Bestand einmal; ohne Angaben kein session_status
    client = _WacheClient([[frage, neu]])
    rc, text = lauf(client, alles=True)
    assert "q1" in text and "m7" in text and client.aufrufe[0][0] == "inbox"
    # 4) Verbindungsfehler: still weiter versuchen, dann normal melden
    schlaf.clear()
    client = _WacheClient([[{"id": "m8", "kind": "message", "sender": "x", "text": "da"}]], stoerungen=3)
    rc, text = lauf(client)
    assert rc == 0 and len(schlaf) == 3 and client.verbunden == 1 and "m8" in text
    # 5) Zeitgrenze ohne Post: sauberes Ende mit Hinweis; --einmal sieht einmal nach
    rc, text = lauf(_WacheClient([[]]), max_sekunden=300)
    assert rc == 0 and "Zeitgrenze" in text
    rc, text = lauf(_WacheClient([[]]), einmal=True)
    assert rc == 0 and "keine neue Post" in text
    rc, text = lauf(_WacheClient([[]], stoerungen=1), einmal=True)
    assert rc == 3 and "nicht erreichbar" in text
    # 6) Adresse aus ~/.claude.json, wie `claude mcp add` sie ablegt
    cj = ws / "claude.json"
    cj.write_text(json.dumps({"mcpServers": {"dashboard": {"type": "http", "url": "http://127.0.0.1:9007/mcp"},
                                             "anderer": {"url": "http://x"}}}), encoding="utf-8")
    assert iw.mcp_url_aus_claude(cj) == "http://127.0.0.1:9007/mcp"
    cj.write_text("{kaputt", encoding="utf-8")
    assert iw.mcp_url_aus_claude(cj) is None and iw.mcp_url_aus_claude(ws / "fehlt.json") is None


# --- #80 (Teil A) -----------------------------------------------------------

def _ollama_doppel():
    """Ein Ollama zum Anfassen: /api/chat und /api/show, drei Modelle —
    „denker" (kann denken), „stumm" (lehnt `think` ab, wie das echte Ollama),
    „weg" (abgekündigt, 410 mit Begründung im Rumpf)."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    anfragen: list[tuple[str, dict]] = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            anfragen.append((self.path, body))
            modell = body.get("model")
            if modell == "weg":
                code, daten = 410, {"error": "weg was retired on September 25, 2026. Try neu:cloud."}
            elif self.path == "/api/show":
                code, daten = 200, {"capabilities": ["completion", "tools"] + (["thinking"] if modell == "denker" else [])}
            elif modell == "stumm" and "think" in body:
                code, daten = 400, {"error": "registry.ollama.ai/library/stumm does not support thinking"}
            else:
                code, daten = 200, {"message": {"content": "ok"}}
            roh = json.dumps(daten).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, anfragen


def test_reasoning_je_unterhaltung_ollama(ws: Path) -> None:
    """Akzeptanz A: Ollama bekommt `think` — und nur, wenn eine Stufe gewählt ist."""
    from app import llm
    server, anfragen = _ollama_doppel()
    try:
        cfg = {"provider": "ollama", "model": "denker", "base_url": f"http://127.0.0.1:{server.server_port}"}
        frage = [{"role": "user", "content": "hi"}]
        llm._ollama_call_sync(cfg, "s", frage, [])
        assert "think" not in anfragen[-1][1], "Standard: Feld weglassen, Verhalten wie bisher"
        for stufe, erwartet in (("aus", False), ("low", "low"), ("medium", "medium"),
                                ("high", "high"), ("xhigh", "high"), ("max", "high")):
            llm._ollama_call_sync({**cfg, "reasoning": stufe}, "s", frage, [])
            assert anfragen[-1][1]["think"] == erwartet, (stufe, anfragen[-1][1].get("think"))
        # Modell ohne Denk-Fähigkeit: läuft ohne den Schalter, und das steht dabei
        anfragen.clear()
        r = llm._ollama_call_sync({**cfg, "model": "stumm", "reasoning": "high"}, "s", frage, [])
        assert r["text"] == "ok" and r["reasoning_ignoriert"] is True
        assert ["think" in a[1] for a in anfragen] == [True, False], "einmal mit, dann ohne"
        assert "reasoning_ignoriert" not in llm._ollama_call_sync({**cfg, "model": "stumm"}, "s", frage, [])
        # der Satz des Providers statt „HTTP Error 410: Gone"
        try:
            llm._ollama_call_sync({**cfg, "model": "weg"}, "s", frage, [])
            raise AssertionError("abgekündigtes Modell muss scheitern")
        except llm.ProviderFehler as exc:
            assert "Ollama 410" in str(exc) and "retired on September 25, 2026" in str(exc), str(exc)
        # Fähigkeiten → angebotene Stufen; die Auskunft wird gemerkt
        llm._faehigkeiten.clear()
        anfragen.clear()
        assert llm.reasoning_optionen(cfg, llm.modell_faehigkeiten(cfg, "denker")) == ["aus", "low", "medium", "high"]
        assert llm.reasoning_optionen(cfg, llm.modell_faehigkeiten(cfg, "stumm")) == []
        assert llm.modell_faehigkeiten(cfg, "weg") is None, "unbekannt, nicht „kann nichts“"
        assert llm.reasoning_optionen(cfg, None) == ["aus", "low", "medium", "high"]
        vorher = len(anfragen)
        llm.modell_faehigkeiten(cfg, "denker")
        assert len(anfragen) == vorher == 3, "zweite Frage kommt aus dem Gedächtnis"
        # der Loop schreibt Modell + Stufe an JEDE Antwort und ins Ergebnis

        async def kein_tool(name, inp):
            return ""
        verlauf = list(frage)
        erg = asyncio.run(llm.run_turn({**cfg, "reasoning": "low"}, "s", verlauf, [], kein_tool))
        assert (erg["modell"], erg["reasoning"]) == ("denker", "low") and "reasoning_ignoriert" not in erg
        assert (verlauf[-1]["modell"], verlauf[-1]["reasoning"]) == ("denker", "low")
        verlauf = list(frage)
        erg = asyncio.run(llm.run_turn({**cfg, "model": "stumm", "reasoning": "high"}, "s", verlauf, [], kein_tool))
        assert erg["reasoning_ignoriert"] is True and verlauf[-1]["reasoning_ignoriert"] is True
        # die Zusatzfelder gehen NICHT an den Provider zurück
        llm._ollama_call_sync(cfg, "s", verlauf + frage, [])
        assert all(set(m) <= {"role", "content", "tool_calls", "tool_name"} for m in anfragen[-1][1]["messages"])
        # Fehler aus der MCP-Session kommen verpackt an: der Kern zählt
        verpackt = ExceptionGroup("unhandled errors in a TaskGroup", [
            ExceptionGroup("innen", [llm.ProviderFehler("Ollama 410: weg was retired")])])
        assert str(llm.fehler_kern(verpackt)) == "Ollama 410: weg was retired"
        abbruch = ExceptionGroup("g", [RuntimeError("Nebenwirkung"), llm.TurnAbbruch("vom Nutzer abgebrochen")])
        assert isinstance(llm.fehler_kern(abbruch), llm.TurnAbbruch), "ein Abbruch in der Gruppe gewinnt"
        schlicht = ValueError("x")
        assert llm.fehler_kern(schlicht) is schlicht
        assert llm.modell_ok("kimi-k3:cloud") and llm.modell_ok("hf.co/org/modell:Q4_K_M")
        assert not any(llm.modell_ok(x) for x in ("", "a b", "x;rm -rf", "-vorn", "ü", "x" * 201, None, 7))
        assert llm.reasoning_ok("max") and not llm.reasoning_ok("ultra") and not llm.reasoning_ok("")
    finally:
        server.shutdown()


def test_reasoning_je_unterhaltung_anthropic(ws: Path) -> None:
    """Akzeptanz A: Anthropic bekommt `effort` — Standard bleibt `high`, das
    adaptive Denken bleibt an. Gegen ein nachgebautes SDK (kein Schlüssel hier)."""
    import types
    from types import SimpleNamespace as NS

    from app import llm
    gesehen: list[dict] = []

    class Nachrichten:
        async def create(self, **kw):
            gesehen.append(kw)
            block = NS(type="text", text="ok", model_dump=lambda **k: {"type": "text", "text": "ok"})
            return NS(content=[block], stop_reason="end_turn")

    stufen = {"supported": True, "low": {"supported": True}, "medium": {"supported": True},
              "high": {"supported": True}, "xhigh": {"supported": False}, "max": {"supported": True}}

    class Modelle:
        def list(self):
            return iter([NS(id="claude-sonnet-4-6"), NS(id="claude-opus-4-8")])

        def retrieve(self, modell):
            if modell == "unbekannt":
                raise RuntimeError("404")
            return NS(capabilities={"effort": stufen if modell != "claude-haiku-4-5" else {"supported": False}})

    fake = types.ModuleType("anthropic")
    fake.AsyncAnthropic = lambda: NS(messages=Nachrichten())
    fake.Anthropic = lambda: NS(models=Modelle())
    sys.modules["anthropic"] = fake
    alt_client = llm._anthropic_client
    llm._anthropic_client = None
    llm._faehigkeiten.clear()
    try:
        cfg = {"provider": "anthropic", "model": "claude-opus-4-8"}
        for stufe, erwartet in (("", "high"), ("low", "low"), ("medium", "medium"), ("xhigh", "xhigh"),
                                ("max", "max"), ("aus", "low")):
            asyncio.run(llm._anthropic_call({**cfg, "reasoning": stufe}, "s", [{"role": "user", "content": "hi"}], []))
            assert gesehen[-1]["output_config"] == {"effort": erwartet}, (stufe, gesehen[-1]["output_config"])
            assert gesehen[-1]["thinking"] == {"type": "adaptive"} and gesehen[-1]["model"] == "claude-opus-4-8"
        asyncio.run(llm._anthropic_call(cfg, "s", [{"role": "user", "content": "hi"}], []))
        assert gesehen[-1]["output_config"] == {"effort": "high"}, "ohne Wahl: wie vor dem Umbau"
        assert llm.list_models(cfg) == ["claude-opus-4-8", "claude-sonnet-4-6"]
        # nur was das Modell laut Models API annimmt
        assert llm.reasoning_optionen(cfg, llm.modell_faehigkeiten(cfg, "claude-opus-4-8")) == ["low", "medium", "high", "max"]
        assert llm.reasoning_optionen(cfg, llm.modell_faehigkeiten(cfg, "claude-haiku-4-5")) == []
        assert llm.modell_faehigkeiten(cfg, "unbekannt") is None
        assert llm.reasoning_optionen(cfg, None) == ["low", "medium", "high", "xhigh", "max"]
    finally:
        sys.modules.pop("anthropic", None)
        llm._anthropic_client = alt_client
        llm._faehigkeiten.clear()


def test_chat_wahl_haengt_an_der_unterhaltung(ws: Path) -> None:
    """Akzeptanz A: Modell + Stufe stehen in chat.db an der Session — auch in
    einer Datenbank von vor dem Umbau; `save` überschreibt sie nicht."""
    import importlib
    import os
    import sqlite3
    db = ws / "chat.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL);
        CREATE TABLE messages (session_id TEXT NOT NULL, idx INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (session_id, idx));
        INSERT INTO sessions VALUES ('alt', 'von früher', 1.0, 1.0);
        INSERT INTO messages VALUES ('alt', 0, '{"role": "user", "content": "von früher"}');
        INSERT INTO messages VALUES ('alt', 1, '{"role": "assistant", "content": "ja"}');
    """)
    con.commit()
    con.close()
    os.environ["WORKSPACE_DIR"] = str(ws)
    from app import chat_store
    store = importlib.reload(chat_store)
    store._init_done = False
    assert store.einstellung("alt") == {"model": "", "reasoning": ""}, "alte Unterhaltung: Standard"
    assert store.einstellung(None) == {"model": "", "reasoning": ""}
    assert [m["content"] for m in store.load("alt")] == ["von früher", "ja"], "der Verlauf bleibt"
    # wer nur am Schalter dreht, legt keine leere Unterhaltung an
    assert store.setze_einstellung("neu", "kimi-k3:cloud", "low") is False
    assert [s["id"] for s in store.list_sessions()] == ["alt"]
    assert store.setze_einstellung("alt", "kimi-k3:cloud", "aus") is True
    assert store.einstellung("alt") == {"model": "kimi-k3:cloud", "reasoning": "aus"}
    store.setze_einstellung("alt", None, "high")
    assert store.einstellung("alt") == {"model": "kimi-k3:cloud", "reasoning": "high"}, "None lässt den Wert"
    store.setze_einstellung("alt", "", None)
    assert store.einstellung("alt") == {"model": "", "reasoning": "high"}, "leer = zurück auf Standard"
    store.setze_einstellung("alt", "kimi-k3:cloud", None)
    verlauf = store.load("alt") + [
        {"role": "user", "content": "und jetzt?"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "inbox", "input": {}}],
         "modell": "kimi-k3:cloud", "reasoning": "high"},
        {"role": "tool", "tool_call_id": "c1", "name": "inbox", "content": "[]"},
        {"role": "assistant", "content": "nichts da", "tool_calls": [], "modell": "stumm", "reasoning": "high",
         "reasoning_ignoriert": True},
        {"role": "assistant", "content": "Standard", "tool_calls": [], "modell": "kimi-k2.6:cloud", "reasoning": ""},
    ]
    store.save("alt", verlauf)
    assert store.einstellung("alt") == {"model": "kimi-k3:cloud", "reasoning": "high"}, "save lässt die Wahl stehen"
    liste = store.list_sessions()
    assert (liste[0]["model"], liste[0]["reasoning"]) == ("kimi-k3:cloud", "high")
    anzeige = store.display_messages("alt")
    assert "modell" not in anzeige[1], "Antwort von vor dem Umbau: keine Angabe statt einer erfundenen"
    assert (anzeige[3]["modell"], anzeige[3]["stufe"]) == ("kimi-k3:cloud", "high")
    assert anzeige[4]["stufe_ignoriert"] is True and anzeige[4]["modell"] == "stumm"
    assert (anzeige[5]["modell"], anzeige[5]["stufe"]) == ("kimi-k2.6:cloud", "")
    store.delete_session("alt")
    assert store.einstellung("alt") == {"model": "", "reasoning": ""}


TESTS = [test_ueberlagerung_laesst_die_datei_in_ruhe,
         test_herkunft_leeren_und_zuruecksetzen,
         test_pruefung_ist_streng_und_ganz_oder_gar_nicht,
         test_verlauf_und_zurueckrollen,
         test_mcp_allowlist_greift_ohne_neustart,
         test_watcher_startet_bei_neuen_einstellungen_sanft_neu,
         test_projekt_terminal_startet_mit_profil,
         test_profil_auf_die_maschine,
         test_was_laeuft_meldet_die_sitzung,
         test_subagenten_regeln_im_watcher,
         test_subagenten_aus_bibliothek_und_festes_modell,
         test_subagenten_einstellung_und_flags,
         test_subagenten_regeln_auf_die_maschine,
         test_gesundheit_postfach_und_wer_liest,
         test_gesundheit_fern_befunde_ohne_persoenliches,
         test_niemand_liest_hinweis,
         test_verbrauchsmeldung_wird_verbucht,
         test_verbrauchsmeldung_tagesgrenze_nur_gemeldet,
         test_verbrauchsmeldung_einrichten,
         test_hostkey_wird_bewusst_bestaetigt,
         test_einrichtung_hinweise_im_klartext,
         test_einrichtung_skills_und_wache_idempotent,
         test_einrichtung_probe,
         test_einrichtung_token_maschine,
         test_inbox_wache_meldet_nur_neue_post,
         test_reasoning_je_unterhaltung_ollama,
         test_reasoning_je_unterhaltung_anthropic,
         test_chat_wahl_haengt_an_der_unterhaltung]


def main() -> None:
    for test in TESTS:
        tmp = Path(tempfile.mkdtemp(prefix="issues-73-80-"))
        try:
            test(tmp)
            print(f"OK  {test.__name__}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"alle {len(TESTS)} Tests zu den Issues #73–#80 grün")


if __name__ == "__main__":
    main()
