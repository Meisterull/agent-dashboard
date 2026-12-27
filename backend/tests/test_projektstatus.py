"""Status der Projekt-Terminals (app/projektstatus.py, 27.12.2026).

Bildschirm-Erkennung gegen echte Aufnahmen aus Claude Code 2.1.358 (tmux 3.4,
`capture-pane -p -e`, Pfade/Namen ersetzt): tests/daten_status/*.txt und die
Aufnahmen von Issue #67 (tests/daten_67). Dazu die Meldungs-Regeln des
Wächters (wartet zweimal gesehen, fertig nach langer Arbeit, sichtbar = still,
eine Maschine unter zwei Verbindungsnamen meldet nur einmal) und die
Shell-Zeile gegen ein echtes tmux, wenn es auf dem Rechner eines gibt.

    cd backend && python -m tests.test_projektstatus
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import projektstatus as ps  # noqa: E402

HIER = Path(__file__).parent
DATEN = HIER / "daten_status"
DATEN_67 = HIER / "daten_67"


def bild(pfad: Path) -> dict:
    return ps.lies_bildschirm(pfad.read_text(encoding="utf-8"))


class TestBildschirm(unittest.TestCase):
    def test_echte_aufnahmen(self):
        self.assertEqual(bild(DATEN / "vertrauen.txt")["zustand"], "wartet")
        f = bild(DATEN / "frage.txt")
        self.assertEqual(f["zustand"], "wartet")
        self.assertIn("Tee oder Kaffee", f["text"])
        self.assertIn("2. Kaffee", f["text"])
        self.assertEqual(bild(DATEN / "start_frei.txt")["zustand"], "frei")
        n = bild(DATEN / "nach_antwort.txt")
        self.assertEqual(n["zustand"], "frei")
        self.assertIn("Tee gewählt", n["text"])
        self.assertEqual(bild(DATEN_67 / "arbeitet.txt")["zustand"], "arbeitet")
        self.assertEqual(bild(DATEN_67 / "fertig.txt")["zustand"], "frei")
        self.assertEqual(bild(DATEN_67 / "getippt.txt")["zustand"], "frei")
        # Auto-Modus-Freigabe über der Eingabebox (nachgebaut aus einem
        # Handy-Screenshot vom 27.12.2026, Claude Code mit Opus 5.5)
        f = bild(DATEN / "freigabe_ctrlx.txt")
        self.assertEqual(f["zustand"], "wartet")
        self.assertEqual(f.get("freigabe"), "ctrlx")
        self.assertIn("Run anyway?", f["text"])
        self.assertIn("ctrl+x y", f["text"])
        # dieselbe Frage weiter oben im Verlauf (schon beantwortet) zählt nicht
        alt = (DATEN / "freigabe_ctrlx.txt").read_text().replace(
            "╰ ctrl+x y this session · ctrl+x o once\n", "╰ ctrl+x y this session · ctrl+x o once\n\n⏺ Weiter geht's.\n\n✻ Worked\n")
        self.assertEqual(ps.lies_bildschirm(alt)["zustand"], "frei")

    def test_beschriftete_linie_und_schale(self):
        linie = "─" * 40
        b = f"● Antwort\n{linie} Zweig (Branch) ─\n❯ mach weiter\n{linie}\n  ⏵⏵ auto mode on\n"
        self.assertEqual(ps.lies_bildschirm(b)["zustand"], "frei")
        b2 = b.replace("auto mode on", "auto mode on · esc to interrupt")
        self.assertEqual(ps.lies_bildschirm(b2)["zustand"], "arbeitet")
        self.assertEqual(ps.lies_bildschirm(b, "bash")["zustand"], "aus")
        # Verlauf mit ❯ und Linien weit oben, unten ein Dialog → wartet
        dialog = b + "\n" * 3 + f"{linie}\n Do you want to proceed?\n ❯ 1. Yes\n   2. No\n esc to cancel\n"
        w = ps.lies_bildschirm(dialog)
        self.assertEqual(w["zustand"], "wartet")
        self.assertIn("proceed", w["text"])

    def test_zerlegen(self):
        aus = ("@@S alpha claude\n" + (DATEN / "frage.txt").read_text(encoding="utf-8") +
               "\n@@S beta bash\n$ \n@@ENDE\n")
        z = ps.zerlege(aus)
        self.assertEqual(z["alpha"]["zustand"], "wartet")
        self.assertEqual(z["beta"]["zustand"], "aus")
        self.assertIsNone(ps.zerlege("@@KEINTMUX\n"))
        self.assertEqual(ps.zerlege("@@ENDE\n"), {})


class TestWaechter(unittest.TestCase):
    def setUp(self):
        self.w = ps.Waechter()
        self.t = 1000.0

    def blick(self, zustand, gruppe=("server",), text="x"):
        self.t += ps.TAKT
        return self.w.aktualisiere(list(gruppe), {"proj": {"zustand": zustand, "text": text}}, self.t)

    def test_erster_blick_ist_bestand(self):
        self.assertEqual(self.blick("wartet"), [])
        self.assertEqual(self.blick("wartet"), [], "Bestand beim Start meldet nie")

    def test_wartet_zweimal_gesehen_einmal_gemeldet(self):
        self.blick("arbeitet")
        self.assertEqual(self.blick("wartet"), [], "einmal = vielleicht nur ein Zwischenbild")
        m = self.blick("wartet", text="Frage?")
        self.assertEqual([(x["art"], x["text"]) for x in m], [("wartet", "Frage?")])
        self.assertEqual(self.blick("wartet"), [], "nur einmal je Warten")

    def test_fertig_nur_nach_langer_arbeit(self):
        self.blick("frei")
        self.blick("arbeitet")
        self.assertEqual(self.blick("frei"), [], "kurz gearbeitet → keine Meldung")
        self.blick("arbeitet")
        for _ in range(int(ps.FERTIG_AB // ps.TAKT)):
            self.blick("arbeitet")
        m = self.blick("frei")
        self.assertEqual([x["art"] for x in m], ["fertig"])
        self.assertGreaterEqual(m[0]["dauer"], ps.FERTIG_AB)

    def test_freigabe_mittendrin_unterbricht_die_arbeit_nicht(self):
        self.blick("frei")
        self.blick("arbeitet")
        for _ in range(8):
            self.blick("arbeitet")
        self.blick("wartet")
        for _ in range(6):
            self.blick("arbeitet")
        self.assertEqual([x["art"] for x in self.blick("frei")], ["fertig"])

    def test_sichtbar_bleibt_still(self):
        self.blick("arbeitet")
        self.w.melde_sichtbar("server", "proj", self.t)
        self.blick("wartet")
        self.assertEqual(self.blick("wartet"), [])

    def test_zwei_namen_eine_maschine_eine_meldung(self):
        g = ("server", "werkstatt")
        self.blick("arbeitet", g)
        self.blick("wartet", g)
        m = self.blick("wartet", g)
        self.assertEqual(len(m), 1)
        self.assertEqual(set(self.w.ausgabe()), {"server", "werkstatt"})
        # sichtbar unter dem ANDEREN Namen zählt auch
        self.blick("arbeitet", g)
        self.w.melde_sichtbar("werkstatt", "proj", self.t)
        self.blick("wartet", g)
        self.assertEqual(self.blick("wartet", g), [])

    def test_geschlossene_sitzung_verschwindet(self):
        self.blick("frei")
        self.t += ps.TAKT
        self.w.aktualisiere(["server"], {}, self.t)
        self.assertEqual(self.w.ausgabe(), {})


@unittest.skipUnless(shutil.which("tmux"), "kein tmux")
class TestEchtesTmux(unittest.TestCase):
    """Die Shell-Zeile gegen ein eigenes tmux (eigener Socket, stört nichts)."""

    def setUp(self):
        self.sock = f"ps-test-{int(time.time() * 1000) % 100000}"
        self.tmux = ["tmux", "-L", self.sock]
        subprocess.run(self.tmux + ["new-session", "-d", "-s", "probe", "-x", "80", "-y", "20"], check=True)

    def tearDown(self):
        subprocess.run(self.tmux + ["kill-server"], capture_output=True)

    def test_befehl(self):
        befehl = ps.befehl_fuer(["probe", "gibtsnicht"]).replace("tmux ", f"tmux -L {self.sock} ")
        aus = subprocess.run(["bash", "-c", befehl], capture_output=True, text=True, timeout=10).stdout
        z = ps.zerlege(aus)
        self.assertEqual(list(z), ["probe"], aus)
        self.assertEqual(z["probe"]["zustand"], "aus")      # dort läuft nur die Shell
        self.assertTrue(z["probe"]["befehl"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
