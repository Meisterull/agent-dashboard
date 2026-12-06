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
    assert profil.profil("werkstatt") == {"model": "sonnet", "effort": "medium",
                                          "auf_maschine": False, "ssh": True}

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
    assert eng == '{"a":"}{\\"","model":"neu","z":[1,{"q":"]"}],\n  "effortLevel": "low"}', eng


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


TESTS = [test_ueberlagerung_laesst_die_datei_in_ruhe,
         test_herkunft_leeren_und_zuruecksetzen,
         test_pruefung_ist_streng_und_ganz_oder_gar_nicht,
         test_verlauf_und_zurueckrollen,
         test_mcp_allowlist_greift_ohne_neustart,
         test_watcher_startet_bei_neuen_einstellungen_sanft_neu,
         test_projekt_terminal_startet_mit_profil,
         test_profil_auf_die_maschine,
         test_was_laeuft_meldet_die_sitzung]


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
