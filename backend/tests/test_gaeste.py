"""Gast-Benutzer (25.12.2026, app/benutzer.py).
    cd backend && python -m tests.test_gaeste

Geprüft: Passwort + Token (alte Admin-Token gelten weiter, Gast-Token sterben
mit Löschen/Abschalten/Passwortwechsel), die Allowlist der Middleware, die
Terminal-sids, die Pfadprüfung gegen eine echte Platte (.., Symlinks, Links
ins Leere, Projektordner selbst), Gast-Verbindungen sind keine Agenten.
Mit FastAPI (Container) zusätzlich: ALLE Routen der App gegen die Allowlist,
jede freigegebene Datei-Route prüft den Pfad, Middleware + WebSocket echt.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="gaeste-"))
_WS = _TMP / "ws"
(_WS / "config").mkdir(parents=True)
os.environ["WORKSPACE_DIR"] = str(_WS)
os.environ["DATA_CONFIG_DIR"] = str(_WS / "config")
os.environ["ADMIN_INITIAL_PASSWORD"] = "admin-geheim"
os.environ["SESSION_SECRET"] = "test-secret-gaeste"

from app import auth, benutzer, config, projekte  # noqa: E402

GAST = "gast-erika"


def _agents_ui(eintraege: list[dict]) -> None:
    import yaml
    config.AGENTS_UI_YAML.write_text(yaml.safe_dump({"agents": eintraege}), encoding="utf-8")


def _grund() -> None:
    _agents_ui([
        {"name": "server", "connection": {"type": "ssh", "host": "h", "user": "seb", "key_file": "/k"}},
        {"name": GAST, "gast": True,
         "connection": {"type": "ssh", "host": "h", "user": "erika", "key_file": "/k2"}},
    ])
    projekte.speichere("server", [{"name": "fotobuch", "pfad": "/srv/wd", "befehl": "claude"},
                                  {"name": "geheim", "pfad": "/srv/geheim"}])


class TestBenutzer(unittest.TestCase):
    def setUp(self):
        benutzer.DATEI.unlink(missing_ok=True)
        _grund()

    def test_passwort_nur_als_hash(self):
        benutzer.setze("erika", passwort="lang-genug-1", verbindung=GAST, neu=True)
        roh = benutzer.DATEI.read_text()
        self.assertNotIn("lang-genug-1", roh)
        self.assertEqual(oct(benutzer.DATEI.stat().st_mode & 0o777), "0o600")
        self.assertIsNotNone(benutzer.pruefe_passwort("erika", "lang-genug-1"))
        self.assertIsNone(benutzer.pruefe_passwort("erika", "falsch-falsch"))
        self.assertIsNone(benutzer.pruefe_passwort("niemand", "lang-genug-1"))
        self.assertNotIn("hash", benutzer.oeffentlich(benutzer.hole("erika")))

    def test_regeln(self):
        for name in ("admin", "root", "Erika!", "", "a" * 40):
            with self.assertRaises(benutzer.BenutzerFehler, msg=name):
                benutzer.setze(name, passwort="lang-genug-1", neu=True)
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.setze("kurz", passwort="1234", neu=True)
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.setze("ohne", neu=True)
        benutzer.setze("erika", passwort="lang-genug-1", neu=True)
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.setze("erika", passwort="lang-genug-1", neu=True)

    def test_token_lebt_und_stirbt(self):
        benutzer.setze("erika", passwort="lang-genug-1", verbindung=GAST, neu=True)
        tok = auth.make_gast_token(benutzer.hole("erika"))
        s = auth.sitzung(tok)
        self.assertEqual((s["rolle"], s["benutzer"]["name"]), ("gast", "erika"))
        # alte Admin-Token bleiben gültig, falsches ist keins
        self.assertEqual(auth.sitzung(auth.make_token()), {"rolle": "admin"})
        self.assertIsNone(auth.sitzung("123.abc"))
        self.assertIsNone(auth.sitzung(None))
        # Signatur deckt Name und Version: umgeschrieben = ungültig
        kopf, sig = tok.rsplit(".", 1)
        self.assertIsNone(auth.sitzung(kopf.replace("erika", "erikb") + "." + sig))
        self.assertIsNone(auth.sitzung(tok[:-1] + ("0" if tok[-1] != "0" else "1")))
        # Projekte ändern lässt die Sitzung leben
        benutzer.setze("erika", projekte=["fotobuch"])
        self.assertIsNotNone(auth.sitzung(tok))
        # Passwortwechsel → raus
        benutzer.setze("erika", passwort="neues-passwort")
        self.assertIsNone(auth.sitzung(tok))
        tok = auth.make_gast_token(benutzer.hole("erika"))
        benutzer.setze("erika", an=False)
        self.assertIsNone(auth.sitzung(tok))
        self.assertIsNone(benutzer.pruefe_passwort("erika", "neues-passwort"))
        benutzer.setze("erika", an=True)
        tok = auth.make_gast_token(benutzer.hole("erika"))
        benutzer.entferne("erika")
        self.assertIsNone(auth.sitzung(tok))

    def test_abgelaufen(self):
        benutzer.setze("erika", passwort="lang-genug-1", neu=True)
        b = benutzer.hole("erika")
        alt = benutzer.token_fuer(b, int(time.time()) - auth.SESSION_TTL - 5, auth._secret())
        self.assertIsNone(auth.sitzung(alt))

    def test_erlaubt(self):
        b = {"name": "erika", "verbindung": GAST, "projekte": ["fotobuch"]}
        ja = [("GET", "/api/auth/check"), ("POST", "/api/auth/logout"), ("GET", "/api/ich"),
              ("GET", "/api/ssh/sessions"), ("GET", "/api/projekte"),
              ("GET", f"/api/remote/{GAST}/files"), ("PUT", f"/api/remote/{GAST}/file"),
              ("POST", f"/api/remote/{GAST}/upload"), ("GET", f"/api/remote/{GAST}/download-ordner"),
              ("GET", f"/api/ssh/{GAST}/buffer")]
        nein = [("GET", "/api/auth/verify"), ("GET", "/api/settings"), ("GET", "/api/events"),
                ("GET", "/api/connections"), ("POST", "/api/chat"), ("GET", "/api/benutzer"),
                ("PUT", f"/api/projekte/{GAST}"), ("GET", "/api/remote/server/files"),
                ("POST", "/api/remote/server/eingang"), ("GET", "/api/ssh/server/buffer"),
                ("GET", f"/api/remote/{GAST}/files/../x"), ("GET", "/api/lagebild"),
                ("POST", f"/api/projekte/{GAST}/fotobuch/neustart"),
                ("GET", f"/api/projekte/{GAST}/geheim/konto"), ("GET", "/api/files"),
                ("GET", f"/api/projekte/{GAST}/fotobuch/konto")]
        for m, p in ja:
            self.assertTrue(benutzer.erlaubt(b, m, p), (m, p))
        for m, p in nein:
            self.assertFalse(benutzer.erlaubt(b, m, p), (m, p))
        self.assertFalse(benutzer.erlaubt({"name": "x", "verbindung": "", "projekte": []},
                                          "GET", "/api/remote//files"))

    def test_sids(self):
        b = {"name": "erika", "verbindung": GAST, "projekte": ["fotobuch"]}
        self.assertTrue(benutzer.darf_sid(b, GAST, "p:fotobuch"))
        for v, sid in ((GAST, "main"), (GAST, "2"), (GAST, "p:geheim"), (GAST, "k:konto2"),
                       (GAST, "c:docker:x"), ("server", "p:fotobuch"), (GAST, "p:")):
            self.assertFalse(benutzer.darf_sid(b, v, sid), (v, sid))

    def test_spiegeln_und_befehl(self):
        benutzer.setze("erika", passwort="lang-genug-1", verbindung=GAST, neu=True,
                       quelle="server", konto="konto2", linux="erika")
        benutzer.setze("erika", projekte=["fotobuch"])
        liste = benutzer.projekte_spiegeln(benutzer.hole("erika"))
        # der Gast sieht den Ordner per Bind-Mount in seinem Home
        self.assertEqual(liste, [{"name": "fotobuch", "pfad": "/home/erika/wd", "befehl": "claude",
                                  "konto": "konto2"}])
        self.assertEqual(projekte.lade(GAST)[0]["pfad"], "/home/erika/wd")
        befehl = benutzer.einrichte_befehl(benutzer.hole("erika"), "ssh-ed25519 AAAA x@y")
        self.assertTrue(befehl.startswith("sudo bash ~/.agent-dashboard/gast_einrichten.sh erika .claude-zweit "))
        self.assertIn("'ssh-ed25519 AAAA x@y' /srv/wd", befehl)
        # zwei Projekte mit gleichem Ordnernamen → beim Gast derselbe Ordner
        projekte.speichere("server", [{"name": "fotobuch", "pfad": "/srv/wd"},
                                      {"name": "zwilling", "pfad": "/alt/wd"}])
        benutzer.setze("erika", projekte=["fotobuch", "zwilling"])
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.projekte_spiegeln(benutzer.hole("erika"))
        self.assertEqual(benutzer.einrichte_befehl(benutzer.hole("erika"), "ssh-ed25519 A"), "")
        benutzer.setze("erika", projekte=["fehlt"])
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.projekte_spiegeln(benutzer.hole("erika"))


class TestEigeneProjekte(unittest.TestCase):
    def setUp(self):
        benutzer.DATEI.unlink(missing_ok=True)
        _grund()
        benutzer.setze("erika", passwort="lang-genug-1", verbindung=GAST, neu=True,
                       quelle="server", konto="konto2", linux="erika")
        benutzer.setze("erika", projekte=["fotobuch"])
        projekte.speichere("server", [{"name": "fotobuch", "pfad": "/srv/fotobuch", "befehl": "claude"},
                                      {"name": "geheim", "pfad": "/srv/geheim"}])
        benutzer.projekte_spiegeln(benutzer.hole("erika"))

    def test_anlegen_spiegeln_entfernen(self):
        b = benutzer.hole("erika")
        self.assertEqual(benutzer.pruefe_eigenes(b, " rezepte "), "rezepte")
        benutzer.eigenes_merken("erika", "rezepte")
        namen = {p["name"]: p for p in projekte.lade(GAST)}
        self.assertEqual(namen["rezepte"], {"name": "rezepte", "pfad": "/home/erika/rezepte",
                                            "befehl": "claude", "konto": "konto2"})
        self.assertEqual(namen["fotobuch"]["pfad"], "/home/erika/fotobuch")
        b = benutzer.hole("erika")
        self.assertTrue(benutzer.darf_sid(b, GAST, "p:rezepte"))
        self.assertIn("/home/erika/rezepte", benutzer.projekt_wurzeln(b))
        # Admin ändert Freigaben → eigene Projekte bleiben
        benutzer.setze("erika", projekte=[])
        benutzer.projekte_spiegeln(benutzer.hole("erika"))
        self.assertEqual([p["name"] for p in projekte.lade(GAST)], ["rezepte"])
        benutzer.eigenes_merken("erika", "rezepte", weg=True)
        self.assertEqual(projekte.lade(GAST), [])
        self.assertFalse(benutzer.darf_sid(benutzer.hole("erika"), GAST, "p:rezepte"))
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.eigenes_merken("erika", "fotobuch", weg=True)   # freigegeben, nicht eigen

    def test_namen(self):
        b = benutzer.hole("erika")
        for name in ("", ".ssh", "../x", "a/b", "fotobuch", "FOTOBUCH", "-x", "a" * 33, "mit leer"):
            with self.assertRaises(benutzer.BenutzerFehler, msg=name):
                benutzer.pruefe_eigenes(b, name)
        benutzer.eigenes_merken("erika", "rezepte")
        with self.assertRaises(benutzer.BenutzerFehler):
            benutzer.pruefe_eigenes(benutzer.hole("erika"), "Rezepte")

    def test_routen_nur_fuer_gaeste(self):
        b = benutzer.hole("erika")
        self.assertTrue(benutzer.erlaubt(b, "POST", "/api/ich/projekte"))
        self.assertTrue(benutzer.erlaubt(b, "DELETE", "/api/ich/projekte/rezepte"))
        self.assertFalse(benutzer.erlaubt(b, "DELETE", "/api/ich/projekte"))
        self.assertFalse(benutzer.erlaubt(b, "POST", "/api/ich/projekte/x"))
        self.assertFalse(benutzer.erlaubt(b, "GET", "/api/ich/projekte/x/y"))


class TestVerbindungen(unittest.TestCase):
    def setUp(self):
        _grund()

    def test_gast_ist_kein_agent(self):
        namen = [a["name"] for a in config.load_agents_full()]
        self.assertIn("server", namen)
        self.assertNotIn(GAST, namen)
        self.assertEqual(config.agent_connection(GAST)["user"], "erika")
        liste = {c["name"]: c for c in config.load_connections()}
        self.assertTrue(liste[GAST]["gast"])
        self.assertFalse(liste["server"]["gast"])

    def test_kanaele_und_tunnel_ohne_gast(self):
        from app import mcp_scope
        self.assertNotIn(GAST, [a.get("name") for a in mcp_scope.agenten_fuer_kanaele()])


class _Platte:
    """Ein SFTP-Doppel, das wie sftp-server echt auflöst (Symlinks!)."""

    def __init__(self, wurzel: Path):
        self.w = wurzel

    def _p(self, pfad):
        return self.w / str(pfad).lstrip("/")

    async def realpath(self, pfad):
        echt = os.path.realpath(self._p(pfad), strict=True)
        return "/" + os.path.relpath(echt, self.w)

    async def lstat(self, pfad):
        return os.lstat(self._p(pfad))


class TestPfade(unittest.TestCase):
    def setUp(self):
        self.w = Path(tempfile.mkdtemp(prefix="platte-", dir=_TMP))
        (self.w / "srv/wd/sub").mkdir(parents=True)
        (self.w / "srv/wd/a.txt").write_text("a")
        (self.w / "srv/geheim").mkdir(parents=True)
        (self.w / "srv/geheim/x").write_text("x")
        (self.w / "srv/wd-zwilling").mkdir()
        os.symlink(self.w / "srv/geheim", self.w / "srv/wd/raus")
        os.symlink(self.w / "srv/geheim/neu", self.w / "srv/wd/leer")
        os.symlink(self.w / "srv/wd/sub", self.w / "srv/wd/drin")
        _grund()
        projekte.speichere(GAST, [{"name": "fotobuch", "pfad": "/srv/wd"}])
        self.b = {"name": "erika", "verbindung": GAST, "projekte": ["fotobuch"]}
        self.sftp = _Platte(self.w)

    def ok(self, pfad, **kw):
        return asyncio.run(benutzer.pfad_ok(self.b, pfad, self.sftp, **kw))

    def test_drinnen(self):
        for p in ("/srv/wd", "/srv/wd/a.txt", "/srv/wd/sub", "/srv/wd/neu.txt",
                  "/srv/wd/neu/tief/datei", "/srv/wd/drin/x", "/srv/wd/sub/../a.txt"):
            self.assertTrue(self.ok(p), p)

    def test_draussen(self):
        for p in ("", "srv/wd/a.txt", "/srv/geheim/x", "/srv/wd/../geheim/x", "/srv/wd-zwilling",
                  "/srv/wd/raus/x", "/srv/wd/raus", "/srv/wd/raus/neu", "/srv/wd/leer", "/", "/etc/passwd"):
            self.assertFalse(self.ok(p), p)

    def test_projektordner_selbst_nicht_loeschen(self):
        self.assertFalse(self.ok("/srv/wd", wurzel_ok=False))
        self.assertFalse(self.ok("/srv/wd/", wurzel_ok=False))
        self.assertTrue(self.ok("/srv/wd/a.txt", wurzel_ok=False))

    def test_nicht_freigegebenes_projekt(self):
        self.b["projekte"] = []
        self.assertFalse(self.ok("/srv/wd/a.txt"))


try:
    import fastapi  # noqa: F401
    import httpx  # noqa: F401
    _MIT_FASTAPI = True
except ImportError:
    _MIT_FASTAPI = False


@unittest.skipUnless(_MIT_FASTAPI, "FastAPI fehlt (läuft im Container)")
class TestApp(unittest.TestCase):
    # Routen, die ein Gast rufen darf — jede weitere freigegebene Route ist
    # ein Fehler, bis sie hier bewusst eingetragen ist.
    ERWARTET = {
        ("GET", "/api/auth/check"), ("POST", "/api/auth/login"), ("POST", "/api/auth/logout"),
        ("GET", "/api/ich"), ("GET", "/api/ssh/sessions"), ("GET", "/api/projekte"),
        ("GET", "/api/health"), ("POST", "/api/ich/projekte"), ("DELETE", "/api/ich/projekte/{name}"),
        ("GET", "/api/remote/{name}/files"), ("DELETE", "/api/remote/{name}/files"),
        ("GET", "/api/remote/{name}/suche"), ("GET", "/api/remote/{name}/file"),
        ("PUT", "/api/remote/{name}/file"), ("GET", "/api/remote/{name}/download"),
        ("GET", "/api/remote/{name}/download-ordner"), ("GET", "/api/remote/{name}/raw"),
        ("POST", "/api/remote/{name}/mkdir"), ("POST", "/api/remote/{name}/rename"),
        ("POST", "/api/remote/{name}/upload"), ("POST", "/api/remote/{name}/vorhanden"),
        ("POST", "/api/remote/{name}/eingang"), ("POST", "/api/remote/{name}/eingang-ordner"),
        ("GET", "/api/ssh/{name}/buffer"), ("DELETE", "/api/ssh/{name}/session"),
        # Wissensspeicher (27.12.2026): nur lesen, die Route filtert auf seine Projekte
        ("GET", "/api/wissen"), ("GET", "/api/wissen/{eid}"),
    }

    @classmethod
    def setUpClass(cls):
        import main
        cls.main = main

    def _konkret(self, pfad):
        pfad = pfad.replace("{verbindung}", GAST)
        if pfad.startswith("/api/projekte/"):
            pfad = pfad.replace("{name}", "fotobuch")
        pfad = pfad.replace("{eid}", "20261227-probe-ab12")
        return re.sub(r"\{[^}]+\}", lambda m: GAST if m.group(0) == "{name}" else "x", pfad)

    def test_alle_routen_gegen_die_allowlist(self):
        b = {"name": "erika", "verbindung": GAST, "projekte": ["fotobuch"]}
        gesehen = set()
        for r in self.main.app.routes:
            pfad = getattr(r, "path", "")
            if not pfad.startswith("/api"):
                continue
            for m in getattr(r, "methods", None) or ():
                if m == "HEAD":
                    continue
                gesehen.add((m, pfad))
                darf = benutzer.erlaubt(b, m, self._konkret(pfad))
                self.assertEqual(darf, (m, pfad) in self.ERWARTET, (m, pfad))
        self.assertGreater(len(gesehen), 150)
        self.assertLessEqual(self.ERWARTET, gesehen | {("GET", "/api/health")})

    def test_freigegebene_routen_pruefen_selbst(self):
        for r in self.main.app.routes:
            pfad = getattr(r, "path", "")
            quelle = inspect.getsource(r.endpoint) if hasattr(r, "endpoint") else ""
            if pfad.startswith("/api/remote/{name}/eingang"):
                continue   # Home des Gastes selbst, s. benutzer._REMOTE_RE
            if pfad.startswith("/api/remote/{name}/") and any(
                    (m, pfad) in self.ERWARTET for m in r.methods):
                self.assertIn("_gast_pfad(request", quelle, pfad)
            if pfad.startswith("/api/ssh/{name}/"):
                self.assertIn("_gast_sid(request", quelle, pfad)
            if pfad.startswith("/api/wissen") and any((m, pfad) in self.ERWARTET for m in r.methods):
                self.assertIn("_wissen_sicht(request)", quelle, pfad)
            if pfad in ("/api/ssh/sessions", "/api/projekte"):
                self.assertIn("_gast(request)", quelle, pfad)

    def test_middleware_echt(self):
        from fastapi.testclient import TestClient
        benutzer.DATEI.unlink(missing_ok=True)
        _grund()
        benutzer.setze("erika", passwort="lang-genug-1", verbindung=GAST, neu=True,
                       projekte=["fotobuch"], quelle="server", linux="erika")
        projekte.speichere(GAST, [{"name": "fotobuch", "pfad": "/srv/wd"}])
        c = TestClient(self.main.app, base_url="https://testserver")
        self.assertEqual(c.post("/api/auth/login", json={"name": "erika", "password": "x"}).status_code, 401)
        r = c.post("/api/auth/login", json={"name": "Erika", "password": "lang-genug-1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.get("/api/auth/check").json()["rolle"], "gast")
        ich = c.get("/api/ich").json()
        self.assertEqual(ich["projekte"], [{"name": "fotobuch", "pfad": "/srv/wd", "eigen": False}])
        self.assertEqual(c.get("/api/projekte").json()["projekte"], {GAST: projekte.lade(GAST)})
        for pfad in ("/api/settings", "/api/connections", "/api/benutzer", "/api/agents",
                     "/api/auth/verify", "/api/files"):
            self.assertEqual(c.get(pfad).status_code, 403, pfad)
        self.assertEqual(c.get(f"/api/ssh/{GAST}/buffer", params={"sid": "main"}).status_code, 403)
        # WebSocket: freie Shell → 4403, Projekt der fremden Verbindung → 4403
        from starlette.websockets import WebSocketDisconnect
        for name, sid in ((GAST, "main"), ("server", "p:fotobuch"), (GAST, "k:konto2")):
            with c.websocket_connect(f"/ws/ssh/{name}?sid={sid}",
                                     headers={"cookie": f"{auth.COOKIE_NAME}={c.cookies.get(auth.COOKIE_NAME)}"}) as ws:
                with self.assertRaises(WebSocketDisconnect) as fang:
                    ws.receive_text()
                self.assertEqual(fang.exception.code, 4403, (name, sid))
        # eigenes Projekt über SEINE Verbindung anlegen (SFTP nachgebaut)
        angelegt = []

        class Sftp:
            async def mkdir(self, pfad):
                if pfad in angelegt:
                    raise OSError("exists")
                angelegt.append(pfad)

        class Ctx:
            def __init__(self, name):
                self.name = name

            async def __aenter__(self):
                angelegt.append("verbindung:" + self.name)
                return Sftp()

            async def __aexit__(self, *a):
                return False

        alt = self.main.remote_files.sftp_client
        self.main.remote_files.sftp_client = Ctx
        try:
            r = c.post("/api/ich/projekte", json={"name": "rezepte"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(angelegt, [f"verbindung:{GAST}", "/home/erika/rezepte"])
            self.assertEqual(c.post("/api/ich/projekte", json={"name": "rezepte"}).status_code, 400)
            self.assertEqual(c.post("/api/ich/projekte", json={"name": "../x"}).status_code, 400)
            ich = c.get("/api/ich").json()["projekte"]
            self.assertIn({"name": "rezepte", "pfad": "/home/erika/rezepte", "eigen": True}, ich)
            self.assertEqual(c.delete("/api/ich/projekte/rezepte").status_code, 200)
            self.assertEqual(c.delete("/api/ich/projekte/fotobuch").status_code, 400)
        finally:
            self.main.remote_files.sftp_client = alt
        # gelöscht → sofort draußen
        benutzer.entferne("erika")
        self.assertEqual(c.get("/api/ich").status_code, 401)
        # Admin wie vorher
        a = TestClient(self.main.app, base_url="https://testserver")
        self.assertEqual(a.post("/api/auth/login", json={"password": "admin-geheim"}).status_code, 200)
        self.assertEqual(a.get("/api/auth/check").json()["rolle"], "admin")
        self.assertEqual(a.get("/api/benutzer").status_code, 200)


if __name__ == "__main__":
    unittest.main()
