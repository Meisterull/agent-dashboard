"""Tests für app/ssh_bridge.py (Terminal-Puffer + Reattach-Replay).

    cd backend && python -m tests.test_ssh_bridge

Reine Standardlib: asyncssh wird nicht gebraucht — die Session wird mit
Attrappen für conn/proc gebaut. Abgedeckt (T8): strip_ansi, _buffer_append
inklusive BUFFER_LIMIT, und die Replay-Logik beim Reattach (N10: Snapshot
statt laufendem Index, keine unsterbliche Session nach fehlgeschlagenem
Replay). Dazu der Kontrollkanal (Ping → binäres Pong) und der Wächter gegen
Zwergen-Maße beim resize (10.09.2026).
"""
from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import ssh_bridge  # noqa: E402
from app.ssh_bridge import _buffer_append, _Session, strip_ansi  # noqa: E402


class TestStripAnsi(unittest.TestCase):
    def test_farben_und_cursor_raus(self):
        self.assertEqual(strip_ansi("\x1b[31mrot\x1b[0m fertig"), "rot fertig")
        self.assertEqual(strip_ansi("\x1b[2J\x1b[HStart"), "Start")

    def test_osc_titel_raus(self):
        self.assertEqual(strip_ansi("\x1b]0;mein titel\x07text"), "text")

    def test_carriage_return_letzter_stand_gewinnt(self):
        self.assertEqual(strip_ansi("10%\r50%\r100%"), "100%")
        self.assertEqual(strip_ansi("zeile1\r\nzeile2"), "zeile1\nzeile2")

    def test_tabs_bleiben_steuerzeichen_nicht(self):
        self.assertEqual(strip_ansi("a\tb\x07c"), "a\tbc")

    def test_zeichensatzwahl_raus(self):
        self.assertEqual(strip_ansi("\x1b(Bnormal"), "normal")


class _FakeStdin:
    def __init__(self) -> None:
        self.geschrieben: list[str] = []

    def write(self, data: str) -> None:
        self.geschrieben.append(data)


class _FakeProc:
    def __init__(self) -> None:
        self.terminated = False
        self.groessen: list[tuple[int, int]] = []
        self.stdin = _FakeStdin()

    def terminate(self) -> None:
        self.terminated = True

    def change_terminal_size(self, cols: int, rows: int) -> None:
        self.groessen.append((cols, rows))


class _FakeConn:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _FakeWs:
    """WebSocket-Attrappe: sammelt Ausgaben, kann beim Senden scheitern."""

    def __init__(self, sid: str = "main", fehler_ab: int | None = None,
                 beim_senden=None, eingehend: tuple[str, ...] = ()) -> None:
        self.query_params = {"sid": sid}
        self.gesendet: list[str] = []
        self.gesendet_bytes: list[bytes] = []
        self.fehler_ab = fehler_ab
        self.beim_senden = beim_senden
        self.geschlossen: list[int | None] = []
        # Nachrichten vom Client, der Reihe nach; danach "Client weg"
        self.eingehend = list(eingehend)

    async def accept(self) -> None:
        pass

    async def send_text(self, text: str) -> None:
        if self.fehler_ab is not None and len(self.gesendet) >= self.fehler_ab:
            raise ConnectionResetError("Client weg")
        self.gesendet.append(text)
        if self.beim_senden:
            self.beim_senden(len(self.gesendet))

    async def send_bytes(self, data: bytes) -> None:
        self.gesendet_bytes.append(data)

    async def receive_text(self) -> str:
        if self.eingehend:
            return self.eingehend.pop(0)
        raise ConnectionResetError("Client weg")

    async def close(self, code: int | None = None) -> None:
        self.geschlossen.append(code)


def _session(key: str = "erp:main", chunks: tuple[str, ...] = ()) -> _Session:
    sess = _Session(key, "erp", "main", _FakeConn(), _FakeProc())
    for c in chunks:
        _buffer_append(sess, c)
    ssh_bridge._sessions[key] = sess
    return sess


class TestPuffer(unittest.TestCase):
    def tearDown(self) -> None:
        ssh_bridge._sessions.clear()

    def test_laenge_stimmt(self):
        sess = _session(chunks=("abc", "de"))
        self.assertEqual(sess.buf_len, 5)
        self.assertEqual("".join(sess.buffer), "abcde")

    def test_limit_wirft_von_links_weg(self):
        alt = ssh_bridge.BUFFER_LIMIT
        ssh_bridge.BUFFER_LIMIT = 10
        try:
            sess = _session()
            for teil in ("aaaa", "bbbb", "cccc", "dddd"):
                _buffer_append(sess, teil)
            self.assertLessEqual(sess.buf_len, 10)
            self.assertEqual(sess.buf_len, len("".join(sess.buffer)))
            self.assertEqual("".join(sess.buffer), "ccccdddd")  # ältestes weg
        finally:
            ssh_bridge.BUFFER_LIMIT = alt


class TestReattachReplay(unittest.TestCase):
    def setUp(self) -> None:
        self.grace = ssh_bridge.GRACE_SECONDS
        ssh_bridge._sessions.clear()

    def tearDown(self) -> None:
        ssh_bridge.GRACE_SECONDS = self.grace
        ssh_bridge._sessions.clear()

    def test_replay_nutzt_snapshot(self):
        """N10: _pump darf nebenher anhängen/verwerfen, ohne dass der Replay
        Stücke überspringt oder doppelt sendet."""
        sess = _session(chunks=("eins", "zwei", "drei", "vier"))
        sess.detached_at = 1.0

        def nebenlauf(_n: int) -> None:  # simuliert _pump während des Replays
            sess.buffer.append("neu")
            sess.buffer.popleft()

        ws = _FakeWs(beim_senden=nebenlauf)
        asyncio.run(ssh_bridge.bridge(ws, "erp"))
        self.assertEqual(ws.gesendet, ["eins", "zwei", "drei", "vier"])

    def test_session_nach_gescheitertem_replay_nicht_unsterblich(self):
        """N10: bricht der Replay ab, muss die Verfallsuhr wieder laufen —
        sonst bleibt die Session ohne Client für immer stehen."""
        ssh_bridge.GRACE_SECONDS = 0.05

        async def szenario() -> None:
            sess = _session(chunks=("alt1", "alt2"))
            sess.detached_at = 1.0
            ws = _FakeWs(fehler_ab=0)          # schon der erste Send scheitert
            await ssh_bridge.bridge(ws, "erp")
            self.assertIsNotNone(sess.expire_task, "keine Verfallsuhr gestartet")
            self.assertIsNotNone(sess.detached_at)
            await asyncio.sleep(0.2)           # Verfall abwarten
            self.assertNotIn("erp:main", ssh_bridge._sessions)
            self.assertTrue(sess.closed)
            self.assertTrue(sess.conn.closed and sess.proc.terminated)

        asyncio.run(szenario())

    def test_alter_client_wird_uebernommen(self):
        """Reattach wirft den alten Client mit 4000 raus (kein Doppel-Client)."""
        async def szenario() -> None:
            sess = _session(chunks=("x",))
            alt = _FakeWs()
            sess.ws = alt
            neu = _FakeWs()
            await ssh_bridge.bridge(neu, "erp")
            self.assertEqual(alt.geschlossen[:1], [4000])
            self.assertEqual(neu.gesendet, ["x"])

        asyncio.run(szenario())


class TestBugHuntRunde2(unittest.TestCase):
    """Bug-Hunt 22.10.2026, M12 (Replay-Lücke) und M13 (Doppel-Connect)."""

    def setUp(self) -> None:
        ssh_bridge._sessions.clear()
        ssh_bridge._aufbau.clear()

    def tearDown(self) -> None:
        ssh_bridge._sessions.clear()
        ssh_bridge._aufbau.clear()

    def test_ausgabe_waehrend_replay_kommt_an(self):
        sess = _session(chunks=("eins", "zwei"))
        sess.detached_at = 1.0

        def pumpt(n: int) -> None:  # _pump liest weiter, während nachgespielt wird
            if n <= 2:
                _buffer_append(sess, f"neu{n}")

        ws = _FakeWs(beim_senden=pumpt)
        asyncio.run(ssh_bridge.bridge(ws, "erp"))
        self.assertEqual(ws.gesendet, ["eins", "zwei", "neu1", "neu2"])

    def test_dauerausgabe_haelt_den_reattach_nicht_auf(self):
        # Shell schreibt ohne Pause: jedes Senden bringt ein neues Stück mit.
        # Ohne Deckel lief der Nachtrag endlos (Bug-Hunt 14.12.).
        sess = _session(chunks=("alt",))
        sess.detached_at = 1.0
        ws = _FakeWs(beim_senden=lambda n: _buffer_append(sess, f"y{n}"))

        async def lauf():
            await asyncio.wait_for(ssh_bridge.bridge(ws, "erp"), timeout=5)

        asyncio.run(lauf())
        self.assertLess(len(ws.gesendet), 100)

    def test_zwei_gleichzeitige_verbindungen_eine_shell(self):
        verbindungen = []

        class _Conn(_FakeConn):
            async def create_process(self, *a, **k):
                return _FakeProc()

        async def connect(_cfg):
            await asyncio.sleep(0.05)  # SSH-Aufbau dauert
            c = _Conn()
            verbindungen.append(c)
            return c

        alt_connect, alt_cfg, alt_pump = (ssh_bridge.connect_ssh, ssh_bridge._agent_connection,
                                          ssh_bridge._pump)
        ssh_bridge.connect_ssh = connect
        ssh_bridge._agent_connection = lambda _n: {"host": "h"}

        async def pump(_sess):
            await asyncio.sleep(10)

        ssh_bridge._pump = pump
        try:
            async def szenario():
                a, b = _FakeWs(), _FakeWs()
                await asyncio.gather(ssh_bridge.bridge(a, "erp"), ssh_bridge.bridge(b, "erp"))
                for s_ in list(ssh_bridge._sessions.values()):
                    s_.pump_task.cancel()
                    if s_.expire_task:
                        s_.expire_task.cancel()

            asyncio.run(szenario())
        finally:
            ssh_bridge.connect_ssh, ssh_bridge._agent_connection, ssh_bridge._pump = (
                alt_connect, alt_cfg, alt_pump)
        self.assertEqual(len(verbindungen), 1, "zweite SSH-Verbindung aufgebaut")
        self.assertFalse(verbindungen[0].closed)

    def test_kill_traegt_nachfolgerin_nicht_aus(self):
        alt = _session(chunks=("a",))
        neu = _Session("erp:main", "erp", "main", _FakeConn(), _FakeProc())
        ssh_bridge._sessions["erp:main"] = neu
        asyncio.run(ssh_bridge._kill(alt, notify=False))
        self.assertIs(ssh_bridge._sessions.get("erp:main"), neu)


class TestKontrollkanal(unittest.TestCase):
    """Ping/Pong und der Wächter gegen Zwergen-Maße (10.09.2026)."""

    def tearDown(self) -> None:
        ssh_bridge._sessions.clear()

    def _lauf(self, *nachrichten: dict) -> tuple[_FakeWs, _Session]:
        sess = _session()
        ws = _FakeWs(eingehend=tuple(json.dumps(n) for n in nachrichten))
        asyncio.run(ssh_bridge.bridge(ws, "erp"))
        return ws, sess

    def test_ping_bekommt_binaeres_pong(self):
        """Pong als Binär-Frame: Text-Frames sind Terminal-Ausgabe, das
        Frontend schreibt sie ungesehen ins xterm."""
        ws, _ = self._lauf({"type": "ping"})
        self.assertEqual(ws.gesendet_bytes, [ssh_bridge.PONG])
        self.assertEqual(ws.gesendet, [])

    def test_zwergen_masse_werden_ignoriert(self):
        """7×4 kommt vom FitAddon eines ausgeblendeten Panels, nie von einem
        Bildschirm — an die Shell geht nur, was ein Mensch sehen könnte."""
        _, sess = self._lauf(
            {"type": "resize", "cols": 7, "rows": 4},
            {"type": "resize", "cols": 45, "rows": 2},
            {"type": "resize", "cols": 45, "rows": 30},
        )
        # _lauf hängt an eine BESTEHENDE Session ohne bekannte Größe an → die
        # erste brauchbare Größe ist eine Änderung und geht einmal durch; den
        # Wackler gibt es nur noch für tmux bei gleicher Größe (test_projekte.py).
        self.assertEqual(sess.proc.groessen, [(45, 30)])

    def test_daten_gehen_weiter_an_stdin(self):
        _, sess = self._lauf({"type": "data", "data": "ls\r"})
        self.assertEqual(sess.proc.stdin.geschrieben, ["ls\r"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
