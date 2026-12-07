"""Leitstand (Issue #80 B), reine Stdlib:

    cd backend && python -m tests.test_leitstand

Der Chat als Fenster auf eine echte Claude-Code-Sitzung, die als
Orchestrator auftritt: eigener gebundener Kanal mit Orchestrator-Identität,
Tunnel NUR auf die Leitstand-Maschine, je Nachricht ein `claude --print
--resume` per SSH, Freigaben im Chat, neue Post wird von selbst zugestellt.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from tests.test_mcp_tools import _mcp_server_laden

AGENTS_YAML = """agents:
  - name: werkstatt
    connection: {{type: ssh, host: 192.0.2.10, user: dev, key_file: {key}, mcp_port: 9000}}
  - name: notebook
    connection: {{type: token}}
"""


def _frisch(ws: Path):
    ms = _mcp_server_laden(ws)
    from app import config
    config.DATA_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    key = ws / "key"
    key.write_text("x")
    config.AGENTS_YAML.write_text(AGENTS_YAML.format(key=key), encoding="utf-8")
    return ms, config


def test_kanal_und_tunnel_nur_mit_leitstand(ws: Path) -> None:
    """Ohne Leitstand: nichts Neues. Mit: ein Kanal `orchestrator` (alle Tools)
    und ein zweiter Tunnel NUR auf die Leitstand-Maschine, auf eigenem Port."""
    _ms, config = _frisch(ws)
    from app import leitstand, mcp_scope, mcp_tunnel
    scopes, _ = mcp_scope.compute_scopes(mcp_scope.agenten_fuer_kanaele())
    assert set(scopes) == {"werkstatt", "notebook"}, scopes
    assert leitstand.einstellung() == {"maschine": "", "workdir": "", "port": 9099, "post": True, "an": False}
    config.save_settings({"leitstand": {"maschine": "werkstatt", "workdir": "/srv/leit", "port": 9098}})
    scopes, warnungen = mcp_scope.compute_scopes(mcp_scope.agenten_fuer_kanaele())
    assert set(scopes) == {"werkstatt", "notebook", "orchestrator"} and not warnungen, (scopes, warnungen)
    assert scopes["orchestrator"]["tools"] is None, "der Orchestrator hat alle Tools"
    assert len({sc["port"] for sc in scopes.values()}) == 3, "eigener Port"
    assert "orchestrator" not in [a["name"] for a in config.load_agents_full()], \
        "der Leitstand-Kanal taucht NICHT als Agent auf (Listen, Gesundheit, Automatik)"
    mcp_scope.write_port_map(scopes)
    tunnel = mcp_tunnel._load_ssh_agents()
    assert set(tunnel) == {"werkstatt", "orchestrator@werkstatt"}, set(tunnel)
    t = tunnel["orchestrator@werkstatt"]
    assert t["host"] == "192.0.2.10" and t["remote_port"] == 9098 and t["ziel_port"] == scopes["orchestrator"]["port"]
    assert tunnel["werkstatt"]["remote_port"] == 9000, "der normale Tunnel der Maschine bleibt"
    assert leitstand.mcp_url() == "http://127.0.0.1:9098/mcp"
    # Leitstand auf einer Maschine ohne Schlüssel(-datei): kein Leitstand-Tunnel
    config.save_settings({"leitstand": {"maschine": "notebook", "workdir": "/x"}})
    assert "orchestrator@notebook" not in mcp_tunnel._load_ssh_agents()
    # kaputte Einstellung schaltet nur den Leitstand ab
    config.save_settings({"leitstand": "kaputt"})
    assert leitstand.kanal_agent() is None and "orchestrator" not in \
        mcp_scope.compute_scopes(mcp_scope.agenten_fuer_kanaele())[0]


def test_eingaben_werden_geprueft(ws: Path) -> None:
    _ms, config = _frisch(ws)
    from app import leitstand
    leitstand.pruefe_eingabe("werkstatt", "/srv/leit", 9099)
    leitstand.pruefe_eingabe("", "", 0)   # leer = ausschalten
    for maschine, ordner, port, satz in (("gibtsnicht", "/x", 9099, "gibt es nicht"),
                                         ("notebook", "/x", 9099, "SSH-Maschine"),
                                         ("werkstatt", "", 9099, "Arbeitsverzeichnis"),
                                         ("werkstatt", "/x\nrm", 9099, "Arbeitsverzeichnis"),
                                         ("werkstatt", "/x", 80, "Port"),
                                         ("werkstatt", "/x", 9000, "MCP-Port der Maschine selbst")):
        try:
            leitstand.pruefe_eingabe(maschine, ordner, port)
            raise AssertionError(f"{maschine}/{ordner!r}/{port} darf nicht durchgehen")
        except leitstand.LeitstandFehler as exc:
            assert satz in str(exc), (satz, str(exc))


TESTS = [test_kanal_und_tunnel_nur_mit_leitstand,
         test_eingaben_werden_geprueft]


def main() -> None:
    for test in TESTS:
        tmp = Path(tempfile.mkdtemp(prefix="leitstand-"))
        try:
            test(tmp)
            print(f"OK  {test.__name__}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"alle {len(TESTS)} Tests zum Leitstand grün")


if __name__ == "__main__":
    main()
