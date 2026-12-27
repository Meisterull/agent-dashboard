"""Status der Projekt-Terminals (27.12.2026, per /ausfragen abgenommen).

Wo arbeitet Claude Code gerade, wo wartet es auf den Menschen, wo ist es
fertig? Bei vielen Projekten musste man bisher durch alle Tabs klicken — das
Umschalten schlaucht am meisten.

Ablauf: alle TAKT Sekunden je Maschine EIN SSH-Befehl, der die Bildschirme
aller laufenden Projekt-Sitzungen (tmux) liest. Maschinen mit gleichem
host/port/user (z. B. zwei Verbindungsnamen auf denselben Rechner) teilen
sich einen Lauf. Aus dem Bildschirm (`lies_bildschirm`):

  arbeitet  „esc to interrupt“ in der Fußzeile
  wartet    Claude läuft, aber keine Eingabebox: Dialog (Rückfrage mit
            Auswahl, Freigabe, Vertrauen) — der Mensch muss ran
  frei      Eingabebox da, Claude wartet auf den nächsten Auftrag
  aus       in der Sitzung läuft kein Claude (Shell)

Push (Schalter settings `projektstatus.push`, Default an): „wartet“ (zweimal
hintereinander gesehen — gegen kurze Zwischenbilder) und „fertig“ (frei nach
mindestens FERTIG_AB Sekunden Arbeit). Nicht, wenn das Terminal gerade in
einem Browser sichtbar ist (`sichtbar` meldet das Frontend alle ~20 s).

Bewusst über den Bildschirm und nicht über Hooks: geht ohne Einrichtung in
jedem Projekt. Ändert Claude Code sein Bild, muss `lies_bildschirm` nach —
die Tests in tests/test_projektstatus.py arbeiten mit echten Aufnahmen.
"""

from __future__ import annotations

import asyncio
import re
import shlex
import time
from typing import Any

TAKT = 10.0                 # s zwischen zwei Blicken je Maschine
FERTIG_AB = 120.0           # s Arbeit, ab der „fertig“ eine Meldung wert ist
SICHTBAR_FRIST = 45.0       # s, die eine Sichtbar-Meldung des Browsers gilt
FEHLER_PAUSE = 60.0         # s Pause nach einem Fehler (Maschine weg)
OHNE_TMUX_PAUSE = 300.0     # s Pause, wenn es dort kein tmux gibt (Windows)
ZEILEN = 60                 # so viele Zeilen je Sitzung vom Ende lesen

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_LINIE = "─" * 10


def _ohne_farbe(z: str) -> str:
    return _ANSI_RE.sub("", z)


def _ist_linie(z: str) -> bool:
    # Claude Code schreibt manchmal eine Beschriftung in die obere Linie
    # („──── Zweig (Branch) ─“) — es reicht, dass sie mit einer Linie beginnt.
    return z.strip().startswith(_LINIE)


def _letzte_zeilen(zeilen: list[str], n: int, max_zeichen: int = 400) -> str:
    gut = [z.rstrip() for z in zeilen if z.strip()]
    text = "\n".join(gut[-n:])
    return text[-max_zeichen:]


def lies_bildschirm(bild: str, befehl: str = "claude") -> dict[str, str]:
    """→ {zustand, text}. `text` = was der Mensch auf einen Blick braucht:
    beim Warten der Dialog (Frage + Auswahl), sonst das Ende der letzten
    Antwort über der Eingabebox."""
    if "claude" not in (befehl or "").lower() and (befehl or "") != "node":
        return {"zustand": "aus", "text": ""}
    zeilen = bild.splitlines()
    roh = [_ohne_farbe(z) for z in zeilen]
    linien = [i for i, z in enumerate(roh) if _ist_linie(z)]
    # Freigabe-Frage des Auto-Modus („Run anyway? … ctrl+x y this session ·
    # ctrl+x o once“, 27.12.2026): steht ÜBER der Eingabebox, die bleibt
    # bedienbar — ohne diese Regel hieße das „frei“, und niemand merkt, dass
    # der Lauf steht. Nur wenn die ctrl+x-Zeile direkt über der Box steht
    # (sonst ist es eine alte Frage im Verlauf).
    if len(linien) >= 2:
        oben = linien[-2]
        for i in range(oben - 1, max(-1, oben - 4), -1):
            if "ctrl+x y" in roh[i].lower():
                anfang = next((j for j in range(i, max(-1, i - 20), -1)
                               if "run anyway" in roh[j].lower()), max(0, i - 6))
                return {"zustand": "wartet", "text": _letzte_zeilen(roh[anfang:i + 1], 12),
                        "freigabe": "ctrlx"}
    if len(linien) >= 2:
        oben, unten = linien[-2], linien[-1]
        box = roh[oben + 1:unten]
        if any("❯" in z or z.lstrip().startswith(">") for z in box) and unten - oben <= 12:
            fuss = " ".join(roh[unten + 1:]).lower()
            text = _letzte_zeilen(roh[:oben], 4)
            if "esc to interrupt" in fuss or "esc zum unterbrechen" in fuss:
                return {"zustand": "arbeitet", "text": text}
            return {"zustand": "frei", "text": text}
    # keine Eingabebox: Dialog — die Zeilen ab der letzten Linie sind die Frage
    start = linien[-1] + 1 if linien else 0
    return {"zustand": "wartet", "text": _letzte_zeilen(roh[start:], 8)}


def befehl_fuer(namen: list[str]) -> str:
    """Eine Shell-Zeile für alle Sitzungen einer Maschine. Namen sind
    Projektnamen ([a-zA-Z0-9_-], projekte._NAME_RE) und werden trotzdem
    gequotet. has-session mit '=' (exakt), capture-pane ohne (tmux 3.4)."""
    liste = " ".join(shlex.quote(n) for n in namen)
    return (
        "command -v tmux >/dev/null 2>&1 || { echo @@KEINTMUX; exit 0; }; "
        f"for s in {liste}; do "
        'tmux has-session -t "=$s" 2>/dev/null || continue; '
        "printf '@@S %s %s\\n' \"$s\" \"$(tmux display-message -p -t \"$s\" '#{pane_current_command}')\"; "
        f'tmux capture-pane -p -e -t "$s" 2>/dev/null | tail -n {ZEILEN}; '
        "done; echo @@ENDE"
    )


def zerlege(ausgabe: str) -> dict[str, dict[str, str]] | None:
    """Ausgabe von `befehl_fuer` → {sitzung: {zustand, text, befehl}}.
    None = kein tmux auf der Maschine."""
    if "@@KEINTMUX" in ausgabe:
        return None
    out: dict[str, dict[str, str]] = {}
    name, befehl, puffer = None, "", []

    def fertig() -> None:
        if name is not None:
            out[name] = {**lies_bildschirm("\n".join(puffer), befehl), "befehl": befehl}

    for zeile in ausgabe.splitlines():
        if zeile.startswith("@@S "):
            fertig()
            teile = zeile[4:].split(" ", 1)
            name, befehl, puffer = teile[0], (teile[1] if len(teile) > 1 else ""), []
        elif zeile.startswith("@@ENDE"):
            break
        elif name is not None:
            puffer.append(zeile)
    fertig()
    return out


class Waechter:
    """Hält den Stand im Speicher und entscheidet über Meldungen. Rein —
    das Lesen über SSH und der Push kommen von außen (testbar)."""

    def __init__(self) -> None:
        # (verbindung, projekt) → {zustand, text, seit, arbeit_seit, gesehen}
        self.stand: dict[tuple[str, str], dict[str, Any]] = {}
        self.sichtbar: dict[tuple[str, str], float] = {}
        self.maschinen: dict[str, dict[str, Any]] = {}   # verbindung → {fehler, ohne_tmux}

    def melde_sichtbar(self, verbindung: str, projekt: str, jetzt: float | None = None) -> None:
        self.sichtbar[(verbindung, projekt)] = jetzt if jetzt is not None else time.time()

    def ist_sichtbar(self, schluessel: tuple[str, str], jetzt: float) -> bool:
        return jetzt - self.sichtbar.get(schluessel, 0.0) < SICHTBAR_FRIST

    def aktualisiere(self, verbindungen: list[str], gelesen: dict[str, dict[str, str]],
                     jetzt: float | None = None) -> list[dict[str, Any]]:
        """Neuer Blick auf eine Maschine (unter allen ihren Verbindungsnamen).
        → Meldungen [{art: wartet|fertig, verbindung, projekt, text}] — je
        Maschine nur einmal, unter dem ersten Verbindungsnamen."""
        jetzt = jetzt if jetzt is not None else time.time()
        meldungen: list[dict[str, Any]] = []
        for i, v in enumerate(verbindungen):
            weg = [k for k in self.stand if k[0] == v and k[1] not in gelesen]
            for k in weg:
                del self.stand[k]
            for projekt, neu in gelesen.items():
                k = (v, projekt)
                alt = self.stand.get(k)
                z = neu["zustand"]
                eintrag = {"zustand": z, "text": neu.get("text", ""), "freigabe": neu.get("freigabe"),
                           "seit": alt["seit"] if alt and alt["zustand"] == z else jetzt,
                           # erste Sicht (Start) gilt als schon gemeldet: Bestand
                           "arbeit_seit": None, "gesehen": 1, "gemeldet": alt is None}
                if alt and alt["zustand"] == z:
                    eintrag["gesehen"] = alt["gesehen"] + 1
                    eintrag["gemeldet"] = alt["gemeldet"]
                # Arbeitsbeginn merken; ein kurzer Dialog mittendrin (Freigabe)
                # unterbricht die Arbeit nicht
                if z in ("arbeitet", "wartet"):
                    eintrag["arbeit_seit"] = (alt or {}).get("arbeit_seit") or jetzt
                self.stand[k] = eintrag
                if i > 0 or alt is None:
                    continue    # erste Sicht nach dem Start: Bestand, keine Meldung
                if z == "wartet" and eintrag["gesehen"] == 2 and not eintrag["gemeldet"]:
                    eintrag["gemeldet"] = True
                    meldungen.append({"art": "wartet", "verbindung": v, "projekt": projekt,
                                      "text": eintrag["text"]})
                if z == "frei" and alt["zustand"] in ("arbeitet", "wartet") and \
                        alt.get("arbeit_seit") and jetzt - alt["arbeit_seit"] >= FERTIG_AB:
                    meldungen.append({"art": "fertig", "verbindung": v, "projekt": projekt,
                                      "text": eintrag["text"],
                                      "dauer": int(jetzt - alt["arbeit_seit"])})
        return [m for m in meldungen
                if not any(self.ist_sichtbar((v, m["projekt"]), jetzt) for v in verbindungen)]

    def ausgabe(self) -> dict[str, dict[str, dict[str, Any]]]:
        out: dict[str, dict[str, dict[str, Any]]] = {}
        for (v, p), e in self.stand.items():
            out.setdefault(v, {})[p] = {"zustand": e["zustand"], "text": e["text"],
                                        "seit": e["seit"],
                                        **({"freigabe": e["freigabe"]} if e.get("freigabe") else {})}
        return out


waechter = Waechter()


# --- Schleife im API-Prozess -------------------------------------------------

def _gruppen() -> list[list[str]]:
    """Verbindungsnamen mit Projekten, gruppiert nach (host, port, user).
    Gast-Verbindungen bleiben draußen (eigener Linux-Benutzer, eigene Sitzungen)."""
    from app import config, projekte
    gruppen: dict[tuple, list[str]] = {}
    for v, liste in projekte.lade_alle().items():
        if not liste:
            continue
        conn = config.agent_connection(v)
        if not conn or v.startswith("gast-"):
            continue
        k = (conn.get("host"), int(conn.get("port", 22) or 22), conn.get("user"))
        gruppen.setdefault(k, []).append(v)
    return list(gruppen.values())


async def lies_maschine(verbindungen: list[str]) -> dict[str, dict[str, str]] | None:
    from app import projekte, remote_files
    namen = sorted({p["name"] for v in verbindungen for p in projekte.lade(v)})
    async with remote_files._nutze(verbindungen[0]) as conn_v:
        aus, _ab, _err = await remote_files._fuehre_aus(conn_v.conn, befehl_fuer(namen), 15)
    return zerlege(aus)


async def _melden(m: dict[str, Any]) -> None:
    from urllib.parse import quote
    from app import config, runden
    if (config.load_settings().get("projektstatus") or {}).get("push", True) is False:
        return
    text = (m.get("text") or "").strip().splitlines()
    kurz = " · ".join(z.strip() for z in text[-3:])[:180]
    if m["art"] == "wartet":
        titel = f"⏳ {m['projekt']} wartet auf dich"
    else:
        titel = f"✓ {m['projekt']} ist fertig ({m.get('dauer', 0) // 60} min)"
    url = (f"/?tab=terminal&verbindung={quote(m['verbindung'])}"
           f"&projekt={quote(m['projekt'])}")
    # „wartet“ kommt sofort, „fertig“ in die nächste Runde (app/runden.py)
    await runden.melde({"titel": titel, "text": kurz or titel, "tag": f"projekt-{m['projekt']}",
                        "url": url, "art": m["art"], "projekt": m["projekt"],
                        "verbindung": m["verbindung"]})


async def schleife() -> None:
    naechster: dict[tuple, float] = {}
    while True:
        try:
            for gruppe in _gruppen():
                k = tuple(gruppe)
                if time.time() < naechster.get(k, 0):
                    continue
                try:
                    gelesen = await lies_maschine(gruppe)
                except Exception as exc:  # noqa: BLE001 — Maschine weg: später wieder
                    naechster[k] = time.time() + FEHLER_PAUSE
                    for v in gruppe:
                        waechter.maschinen[v] = {"fehler": str(exc)[:200]}
                    continue
                if gelesen is None:
                    naechster[k] = time.time() + OHNE_TMUX_PAUSE
                    for v in gruppe:
                        waechter.maschinen[v] = {"ohne_tmux": True}
                    continue
                for v in gruppe:
                    waechter.maschinen[v] = {}
                for m in waechter.aktualisiere(gruppe, gelesen):
                    try:
                        await _melden(m)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[projektstatus] Push: {exc}", flush=True)
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"[projektstatus] {exc}", flush=True)
        await asyncio.sleep(TAKT)
