"""Meldungen in Runden (app/runden.py, 27.12.2026, Stufe B).

Was sofort kommt (Freigabe, dringende Frage, „wartet“, Fehler-Ereignis) und
was gesammelt wird, Takt mit Sammelfenster nach Stille, Nachtruhe (auch über
Mitternacht) mit Morgenmeldung, „aus“ = alles sofort und Liegengebliebenes
wird nachgeschickt, Neustart (Datei), Text der Runden-Meldung, Abhaken.
Dazu: das ask-Tool trägt `dringend` bis in die Push-Meldung (events).

    cd backend && python -m tests.test_runden
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="runden-test-")
os.environ["DATA_CONFIG_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, runden  # noqa: E402

GESENDET: list[dict] = []
EINST: dict = {}


async def _sende(m):
    GESENDET.append(m)

runden._sende = _sende  # type: ignore[assignment]
config.load_settings = lambda: {"meldungen": dict(EINST)}  # type: ignore[assignment]

# 27.12.2026 12:00 Ortszeit als Uhr
MITTAG = datetime(2026, 12, 27, 12, 0).astimezone().timestamp()


def lauf(c):
    return asyncio.run(c)


def frage(n, **kw):
    return {"titel": f"Rückfrage von agent{n}", "text": "Was nun?", "tag": f"q{n}", "art": "frage", **kw}


class Basis(unittest.TestCase):
    def setUp(self):
        GESENDET.clear()
        EINST.clear()
        p = config.DATA_CONFIG_DIR / "runde.json"
        if p.exists():
            p.unlink()


class TestRegeln(Basis):
    def test_sofort(self):
        for m in ({"art": "freigabe"}, {"art": "wartet"}, {"art": "erinnerung"},
                  {"art": "frage", "dringend": True}, {"art": "ereignis", "titel": "⛔ agent"}):
            self.assertTrue(runden.ist_sofort(m), m)
        for m in ({"art": "frage"}, {"art": "nachricht"}, {"art": "antwort"}, {"art": "fertig"},
                  {"art": "ereignis", "titel": "⚠ agent"}, {"art": "liegt"}):
            self.assertFalse(runden.ist_sofort(m), m)

    def test_ruhe(self):
        e = runden.einstellung({})
        self.assertEqual(e, {"runde_min": 30, "ruhe_von": "22:00", "ruhe_bis": "07:00"})
        nacht = lambda h, mi=0: runden.in_ruhe(e, datetime(2026, 12, 27, h, mi))  # noqa: E731
        self.assertTrue(nacht(23) and nacht(0) and nacht(6, 59) and nacht(22))
        self.assertFalse(nacht(7) or nacht(12) or nacht(21, 59))
        tag = runden.einstellung({"meldungen": {"ruhe_von": "13:00", "ruhe_bis": "14:00"}})
        self.assertTrue(runden.in_ruhe(tag, datetime(2026, 12, 27, 13, 30)))
        self.assertFalse(runden.in_ruhe(runden.einstellung({"meldungen": {"ruhe_von": ""}}),
                                        datetime(2026, 12, 27, 23, 0)))
        # Unsinn fällt auf den Standard zurück
        self.assertEqual(runden.einstellung({"meldungen": {"runde_min": "x", "ruhe_von": "25:00"}}), e)

    def test_meldungstext(self):
        m = runden.runden_meldung([
            runden._kurz(frage(1), 0), runden._kurz(frage(2), 0),
            runden._kurz({"titel": "✓ fallakte ist fertig (5 min)", "art": "fertig", "projekt": "fallakte",
                          "tag": "projekt-fallakte"}, 0),
        ])
        self.assertEqual(m["titel"], "🔔 2 warten auf dich, 1 fertig")
        self.assertEqual(m["text"], "agent1, agent2, fallakte")
        self.assertEqual(m["url"], "/?zeige=sammelstelle")


class TestAblauf(Basis):
    def test_sofort_geht_durch(self):
        self.assertTrue(lauf(runden.melde({"titel": "🔐", "art": "freigabe", "tag": "f1"}, MITTAG)))
        self.assertEqual(len(GESENDET), 1)

    def test_runde_mit_sammelfenster(self):
        self.assertFalse(lauf(runden.melde(frage(1), MITTAG)))
        self.assertFalse(lauf(runden.melde(frage(2), MITTAG + 60)))
        self.assertFalse(lauf(runden.melde(frage(2), MITTAG + 61)))  # gleiche id ersetzt
        self.assertEqual(GESENDET, [])
        self.assertIsNone(lauf(runden.pruefe(MITTAG + 200)))  # Sammelfenster (5 min) läuft noch
        m = lauf(runden.pruefe(MITTAG + runden.SAMMELFENSTER))
        self.assertEqual(m["titel"], "🔔 2 warten auf dich")
        self.assertEqual(len(GESENDET), 1)
        # nächste Meldung kurz danach wartet eine volle Runde
        lauf(runden.melde(frage(3), MITTAG + 400))
        self.assertIsNone(lauf(runden.pruefe(MITTAG + 400 + 25 * 60)))
        self.assertIsNotNone(lauf(runden.pruefe(MITTAG + runden.SAMMELFENSTER + 30 * 60)))
        # leere Runde: nichts
        self.assertIsNone(lauf(runden.pruefe(MITTAG + 5 * 3600)))
        d = runden.lade()
        self.assertEqual([x["id"] for x in d["verlauf"]], ["q1", "q2", "q3"])

    def test_nachtruhe_und_morgen(self):
        nacht = datetime(2026, 12, 27, 23, 0).astimezone().timestamp()
        lauf(runden.melde(frage(1), nacht))
        for h in range(1, 8):  # 0–6 Uhr: still
            self.assertIsNone(lauf(runden.pruefe(nacht + h * 3600 - 60)))
        morgen = datetime(2026, 12, 28, 7, 0).astimezone().timestamp()
        self.assertIsNotNone(lauf(runden.pruefe(morgen)))
        self.assertEqual(len(GESENDET), 1)

    def test_aus_heisst_sofort_und_nachschicken(self):
        lauf(runden.melde(frage(1), MITTAG))
        EINST["runde_min"] = 0
        self.assertTrue(lauf(runden.melde(frage(2), MITTAG + 1)))
        self.assertEqual(len(GESENDET), 1)
        m = lauf(runden.pruefe(MITTAG + 2))  # Liegengebliebenes kommt jetzt
        self.assertEqual(m["titel"], "🔔 1 wartet auf dich")

    def test_neustart_und_abhaken(self):
        lauf(runden.melde(frage(1), MITTAG))
        lauf(runden.melde({"titel": "Task fertig: a", "art": "antwort", "tag": "r1"}, MITTAG))
        d = runden.lade()  # = nach Neustart aus der Datei
        self.assertEqual([x["id"] for x in d["gesammelt"]], ["q1", "r1"])
        runden.abhaken(d, ["q1"])
        self.assertEqual([x["id"] for x in d["gesammelt"]], ["r1"])
        runden.abhaken(d, None)
        self.assertEqual((d["gesammelt"], d["verlauf"]), ([], []))


class TestDringendDurchEvents(Basis):
    def test_frage_traegt_dringend(self):
        from app import events
        alt = {"fragen": {}, "antworten": {}, "nachrichten": {}}
        neu = {"fragen": {"q1": {"sender": "a", "text": "x", "options": [], "dringend": True},
                          "q2": {"sender": "b", "text": "y", "options": [], "dringend": False}},
               "antworten": {}, "nachrichten": {}}
        ms = {m["qid"]: m for m in events.neue_meldungen(alt, neu)}
        self.assertTrue(runden.ist_sofort(ms["q1"]))
        self.assertFalse(runden.ist_sofort(ms["q2"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
