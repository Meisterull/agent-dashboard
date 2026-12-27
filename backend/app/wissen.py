"""Wissensspeicher (27.12.2026, per /ausfragen abgenommen).

Dauerhafte Fakten und Entscheidungen, die über ein Projekt hinaus gelten —
gemeinsam für alle Projekte, Agenten und den Menschen. Kein Tagesstand (das
ist das Lagebild), keine Anleitungen (Skills), keine Geheimnisse.

Ablage: je Eintrag eine Markdown-Datei `WURZEL/<id>.md` (Kopf als JSON-Zeile
zwischen `---`, darunter der Text). WURZEL liegt im Workspace, damit API und
MCP-Prozess (getrennte Prozesse) beide schnell lesen und unter einem flock
schreiben. `~/wissen/` auf der Leitstand-Maschine ist ein SPIEGEL mit eigenem
Git (Verlauf, lesbar ohne Dashboard, läuft im Backup mit) — dort von Hand
ändern bringt nichts, der nächste Abgleich schreibt drüber (README dort).

Sichtbarkeit:
  * `projekt` = "<verbindung>/<name>" oder "" (global). Jeder Eintrag hat
    einen `bereich` (privat | firma); der Bereich eines Projekts steht in
    DATA_CONFIG_DIR/wissen.json (Vorgabe privat).
  * Ein Projekt liest Einträge seines Bereichs (eigene, fremde Projekte,
    global). Firma sieht nie Privat und umgekehrt.
  * Gäste lesen nur Einträge ihrer freigegebenen Projekte, nie globale.

Suche: Wörter + Bedeutung (Embedding über das lokale Ollama, Modell
WISSEN_EMBED_MODELL). Ohne Ollama bleibt die Wortsuche. Vektoren liegen in
WURZEL/.index.json (jederzeit neu berechenbar).

Neue Einträge von Agenten meldet der API-Prozess (`pflege`) über
`runden.melde` — die Sammelstelle zeigt sie unter „Neu“.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import secrets
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app import config

WURZEL = Path(os.environ.get("WISSEN_WURZEL")
              or Path(os.environ.get("WORKSPACE_DIR", "/workspace")) / "wissen")
EINSTELLUNG = config.DATA_CONFIG_DIR / "wissen.json"
EMBED_URL = os.environ.get("WISSEN_EMBED_URL", "http://host.docker.internal:11434")
EMBED_MODELL = os.environ.get(
    "WISSEN_EMBED_MODELL", "hf.co/MAY-A/jina-embeddings-v2-base-de-Q5_K_M-GGUF:Q5_K_M")
EMBED_FRIST = 8          # s je Aufruf — die Suche darf nicht hängen
ARTEN = ("fakt", "entscheidung")
BEREICHE = ("privat", "firma")
VERALTET_TAGE = 182
MAX_TITEL = 120
MAX_TEXT = 4000
MAX_SCHLAGWORTE = 8
AEHNLICH_AB = 0.86        # Kosinus: „gibt es schon“
MAX_EINTRAEGE = 5000
_ID_RE = re.compile(r"^[0-9]{8}-[a-z0-9-]{1,40}-[0-9a-f]{4}$")
_PROJEKT_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,31}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$")
_WORT_RE = re.compile(r"[0-9A-Za-zÄÖÜäöüß]{2,}")
_STEUER = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class WissenFehler(ValueError):
    """Klartext für Mensch und Agent."""


# --- Geheimnis-Filter ----------------------------------------------------------

_GEHEIM = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "privater Schlüssel"),
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}"), "Anthropic-Schlüssel"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "API-Schlüssel"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"), "GitHub-Token"),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"), "GitLab-Token"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "Slack-Token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS-Schlüssel"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "Google-Schlüssel"),
    (re.compile(r"\b[0-9]{8,10}:AA[0-9A-Za-z_-]{30,}\b"), "Telegram-Bot-Token"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "JWT"),
    (re.compile(r"(?i)\b(?:passwor[dt]|kennwort|passphrase|pwd|secret|token|api[_-]?key)\b"
                r"\s*[:=]\s*[\"']?(?!<|\$\{|\*{3})[^\s\"']{6,}"), "Passwort/Token"),
    (re.compile(r"(?i)://[^/\s:@]+:[^/\s@]{3,}@"), "Zugangsdaten in einer URL"),
]


def geheimnis(text: str) -> str | None:
    """Art des ersten gefundenen Geheimnisses oder None."""
    for muster, art in _GEHEIM:
        if muster.search(text or ""):
            return art
    return None


# --- Einstellung (Bereich je Projekt) ------------------------------------------

def einstellung() -> dict[str, Any]:
    try:
        d = json.loads(EINSTELLUNG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    bereiche: dict[str, Any] = d["bereiche"] if isinstance(d.get("bereiche"), dict) else {}
    konten: dict[str, Any] = d["konten"] if isinstance(d.get("konten"), dict) else {}
    return {
        "bereiche": {k: v for k, v in bereiche.items() if _PROJEKT_RE.match(str(k)) and v in BEREICHE},
        "konten": {b: konten.get(b) for b in BEREICHE if isinstance(konten.get(b), str)},
        "unterwegs": d.get("unterwegs") is not False,
    }


def speichere_einstellung(roh: Any) -> dict[str, Any]:
    if not isinstance(roh, dict):
        raise WissenFehler("Einstellung muss ein Objekt sein")
    alt = einstellung()
    neu = dict(alt)
    if "bereiche" in roh:
        b = roh["bereiche"]
        if not isinstance(b, dict):
            raise WissenFehler("bereiche muss ein Objekt sein")
        for k, v in b.items():
            if not _PROJEKT_RE.match(str(k)) or v not in BEREICHE:
                raise WissenFehler(f"Bereich für „{k}“ ungültig")
        neu["bereiche"] = dict(b)
    if "konten" in roh:
        from app import konten
        k = roh["konten"]
        if not isinstance(k, dict):
            raise WissenFehler("konten muss ein Objekt sein")
        for b, kid in k.items():
            if b not in BEREICHE or (kid and not konten.hole(kid)):
                raise WissenFehler(f"Konto für „{b}“ ungültig")
        neu["konten"] = {b: k.get(b) for b in BEREICHE if k.get(b)}
    if "unterwegs" in roh:
        neu["unterwegs"] = bool(roh["unterwegs"])
    config._atomic_write_text(EINSTELLUNG, json.dumps(neu, ensure_ascii=False, indent=1))
    # Einträge eines Projekts folgen dem Bereich ihres Projekts
    with _sperre():
        for e in alle():
            if e.get("projekt") and e.get("bereich") != neu["bereiche"].get(e["projekt"], "privat"):
                e["bereich"] = neu["bereiche"].get(e["projekt"], "privat")
                _schreibe(e)
    return einstellung()


def bereich_von(projekt: str, einst: dict[str, Any] | None = None) -> str:
    return (einst or einstellung())["bereiche"].get(projekt, "privat")


def konto_von(bereich: str, einst: dict[str, Any] | None = None) -> str | None:
    """Konto, über das ein Bereich unterwegs liest. Vorgabe: Konto, dessen Name
    zum Bereich passt (Firma/Privat)."""
    from app import konten
    k = (einst or einstellung())["konten"].get(bereich)
    if k and konten.hole(k):
        return k
    for kk in konten.lade():
        if kk["name"].strip().lower() == bereich:
            return kk["id"]
    return None


# --- Dateien -------------------------------------------------------------------

@contextmanager
def _sperre() -> Iterator[None]:
    WURZEL.mkdir(parents=True, exist_ok=True)
    with open(WURZEL / ".lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _jetzt() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _slug(text: str) -> str:
    t = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return (t[:40].rstrip("-")) or "eintrag"


def _pfad(eid: str) -> Path:
    if not _ID_RE.match(str(eid)):
        raise WissenFehler(f"Eintrag „{eid}“ gibt es nicht")
    return WURZEL / f"{eid}.md"


def zu_text(e: dict[str, Any]) -> str:
    kopf = {k: e[k] for k in ("id", "titel", "art", "projekt", "bereich", "schlagworte",
                              "quelle", "erstellt", "bestaetigt", "geaendert", "widerspricht")
            if e.get(k) not in (None, "", [])}
    return f"---\n{json.dumps(kopf, ensure_ascii=False)}\n---\n\n# {e['titel']}\n\n{e['text'].strip()}\n"


def aus_text(roh: str) -> dict[str, Any] | None:
    if not roh.startswith("---\n"):
        return None
    try:
        kopf_roh, rest = roh[4:].split("\n---\n", 1)
        kopf = json.loads(kopf_roh)
    except ValueError:
        return None
    if not isinstance(kopf, dict) or not kopf.get("id"):
        return None
    rest = rest.lstrip("\n")
    if rest.startswith("# "):
        rest = rest.split("\n", 1)[1] if "\n" in rest else ""
    kopf.setdefault("schlagworte", [])
    kopf.setdefault("projekt", "")
    kopf["text"] = rest.strip()
    return kopf


def alle() -> list[dict[str, Any]]:
    aus = []
    if not WURZEL.is_dir():
        return aus
    for p in sorted(WURZEL.glob("*.md")):
        try:
            e = aus_text(p.read_text(encoding="utf-8"))
        except OSError:
            continue
        if e and e["id"] == p.stem:
            aus.append(e)
    return aus


def hole(eid: str) -> dict[str, Any]:
    try:
        e = aus_text(_pfad(eid).read_text(encoding="utf-8"))
    except OSError:
        e = None
    if not e:
        raise WissenFehler(f"Eintrag „{eid}“ gibt es nicht")
    return e


def _schreibe(e: dict[str, Any]) -> None:
    p = _pfad(e["id"])
    tmp = p.with_name(f".{p.name}.{secrets.token_hex(3)}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(zu_text(e))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


# --- Prüfen --------------------------------------------------------------------

def _text(wert: Any, feld: str, grenze: int, leer_ok: bool = False) -> str:
    t = _STEUER.sub("", str(wert or "")).strip()
    if not t and not leer_ok:
        raise WissenFehler(f"{feld} fehlt")
    if len(t) > grenze:
        raise WissenFehler(f"{feld} ist zu lang (höchstens {grenze} Zeichen)")
    return t


def _schlagworte(roh: Any) -> list[str]:
    if roh in (None, ""):
        return []
    if isinstance(roh, str):
        roh = re.split(r"[,;]", roh)
    if not isinstance(roh, list):
        raise WissenFehler("schlagworte muss eine Liste sein")
    aus = []
    for s in roh:
        s = _STEUER.sub("", str(s)).strip().lower()[:30]
        if s and s not in aus:
            aus.append(s)
    return aus[:MAX_SCHLAGWORTE]


def pruefe_projekt(projekt: str) -> str:
    projekt = str(projekt or "").strip()
    if projekt and not _PROJEKT_RE.match(projekt):
        raise WissenFehler(f"Projekt „{projekt}“ ungültig")
    return projekt


def pruefe_geheim(*texte: str) -> None:
    for t in texte:
        art = geheimnis(t)
        if art:
            raise WissenFehler(
                f"Sieht nach einem Geheimnis aus ({art}) — das gehört nicht ins Wissen, sondern "
                "nach secrets/ bzw. in die .env. Schreib stattdessen, WO es liegt.")


# --- Sichtbarkeit --------------------------------------------------------------

def sicht_fuer_projekt(projekt: str, einst: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"bereich": bereich_von(projekt, einst)}


def sicht_fuer_gast(b: dict[str, Any]) -> dict[str, Any]:
    erlaubt = {f"{b.get('quelle')}/{n}" for n in b.get("projekte") or []}
    erlaubt |= {f"{b.get('verbindung')}/{n}" for n in b.get("eigene") or []}
    return {"projekte": erlaubt}


def sichtbar(e: dict[str, Any], sicht: dict[str, Any] | None) -> bool:
    """sicht None = Admin (alles); {"bereich"} = ein Projekt; {"projekte"} = Gast."""
    if sicht is None:
        return True
    if "projekte" in sicht:
        return bool(e.get("projekt")) and e["projekt"] in sicht["projekte"]
    return e.get("bereich", "privat") == sicht["bereich"]


def veraltet(e: dict[str, Any], jetzt: float | None = None) -> bool:
    try:
        t = time.mktime(time.strptime(str(e.get("bestaetigt") or e.get("erstellt"))[:19],
                                      "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return False
    return (jetzt or time.time()) - t > VERALTET_TAGE * 86400


# --- Bedeutung (Embedding) -----------------------------------------------------

def _embed(texte: list[str]) -> list[list[float]] | None:
    if not texte or os.environ.get("WISSEN_EMBED") == "aus":
        return None
    try:
        req = urllib.request.Request(
            EMBED_URL.rstrip("/") + "/api/embed",
            data=json.dumps({"model": EMBED_MODELL, "input": texte}).encode(),
            headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=EMBED_FRIST) as r:
            d = json.load(r)
        v = d.get("embeddings")
        return v if isinstance(v, list) and len(v) == len(texte) else None
    except Exception:  # noqa: BLE001 — ohne Ollama bleibt die Wortsuche
        return None


def _index_lade() -> dict[str, Any]:
    try:
        d = json.loads((WURZEL / ".index.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("modell") == EMBED_MODELL else {"modell": EMBED_MODELL, "v": {}}
    except (OSError, ValueError):
        return {"modell": EMBED_MODELL, "v": {}}


def _index_schreibe(ix: dict[str, Any]) -> None:
    WURZEL.mkdir(parents=True, exist_ok=True)
    config._atomic_write_text(WURZEL / ".index.json", json.dumps(ix))


def _fingerabdruck(e: dict[str, Any]) -> str:
    return hashlib.sha1(f"{e['titel']}\n{e['text']}".encode()).hexdigest()[:16]


def _vektoren(eintraege: list[dict[str, Any]], frage: str | None = None,
              max_neu: int = 64) -> tuple[dict[str, list[float]], list[float] | None]:
    """Vektoren der Einträge (fehlende werden nachgerechnet, höchstens max_neu
    je Aufruf) und der Frage."""
    ix = _index_lade()
    fehlt = [e for e in eintraege
             if (ix["v"].get(e["id"]) or {}).get("h") != _fingerabdruck(e)][:max_neu]
    texte = [f"{e['titel']}\n{e['text'][:1500]}" for e in fehlt]
    if frage:
        texte.append(frage[:1500])
    neu = _embed(texte) if texte else []
    fv = None
    if neu:
        if frage:
            fv = neu.pop()
        for e, v in zip(fehlt, neu):
            ix["v"][e["id"]] = {"h": _fingerabdruck(e), "v": [round(x, 5) for x in v]}
        if fehlt:
            bekannt = {e["id"] for e in alle()}
            ix["v"] = {k: w for k, w in ix["v"].items() if k in bekannt}
            try:
                _index_schreibe(ix)
            except OSError:
                pass
    vs = {e["id"]: ix["v"][e["id"]]["v"] for e in eintraege
          if (ix["v"].get(e["id"]) or {}).get("h") == _fingerabdruck(e)}
    return vs, fv


def _kosinus(a: list[float], b: list[float]) -> float:
    s = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return s / (na * nb) if na and nb else 0.0


def _woerter(text: str) -> set[str]:
    return {w.lower() for w in _WORT_RE.findall(text or "")}


def _wortwert(frage: set[str], e: dict[str, Any]) -> float:
    if not frage:
        return 0.0
    titel = _woerter(e["titel"]) | set(e.get("schlagworte") or [])
    text = _woerter(e["text"])
    treffer = 0.0
    for w in frage:
        if w in titel:
            treffer += 1.0
        elif w in text:
            treffer += 0.6
        elif any(t.startswith(w) or w.startswith(t) for t in titel | text if len(t) > 3 and len(w) > 3):
            treffer += 0.3
    return treffer / len(frage)


def suche(frage: str, sicht: dict[str, Any] | None, anzahl: int = 8,
          filter_: str = "", projekt_filter: str = "") -> list[dict[str, Any]]:
    """Gemischte Suche: Wortwert und Bedeutung (wenn Ollama da ist).
    Ohne Frage: neueste zuerst."""
    jetzt = time.time()
    kandidaten = [e for e in alle() if sichtbar(e, sicht)]
    if projekt_filter == "global":
        kandidaten = [e for e in kandidaten if not e.get("projekt")]
    elif projekt_filter:
        kandidaten = [e for e in kandidaten if e.get("projekt") == projekt_filter]
    if filter_ == "veraltet":
        kandidaten = [e for e in kandidaten if veraltet(e, jetzt)]
    frage = (frage or "").strip()
    if not frage:
        kandidaten.sort(key=lambda e: e.get("geaendert") or e.get("erstellt") or "", reverse=True)
        return [_kurz(e, jetzt) for e in kandidaten[:anzahl]]
    fw = _woerter(frage)
    vs, fv = _vektoren(kandidaten, frage)
    bewertet = []
    for e in kandidaten:
        wert = _wortwert(fw, e)
        if fv and e["id"] in vs:
            sim = _kosinus(fv, vs[e["id"]])
            wert = 0.45 * wert + 0.55 * max(0.0, (sim - 0.45) / 0.55)
        if wert > 0.12:
            bewertet.append((wert, e))
    bewertet.sort(key=lambda x: -x[0])
    return [dict(_kurz(e, jetzt), wert=round(w, 3)) for w, e in bewertet[:anzahl]]


def _kurz(e: dict[str, Any], jetzt: float) -> dict[str, Any]:
    aus = {k: e.get(k) for k in ("id", "titel", "art", "projekt", "bereich", "schlagworte",
                                 "quelle", "erstellt", "bestaetigt", "geaendert", "widerspricht")
           if e.get(k) not in (None, "", [])}
    aus["text"] = e["text"]
    aus.setdefault("projekt", "")
    if veraltet(e, jetzt):
        aus["veraltet"] = True
    return aus


def aehnliche(titel: str, text: str, sicht: dict[str, Any] | None,
              ohne: str | None = None) -> list[dict[str, Any]]:
    """Einträge, die dasselbe sagen könnten (Doppelt-Warnung)."""
    kandidaten = [e for e in alle() if sichtbar(e, sicht) and e["id"] != ohne]
    if not kandidaten:
        return []
    vs, fv = _vektoren(kandidaten, f"{titel}\n{text}")
    aus = []
    fw = _woerter(titel)
    for e in kandidaten:
        if fv and e["id"] in vs:
            ok = _kosinus(fv, vs[e["id"]]) >= AEHNLICH_AB
        else:   # ohne Ollama: fast gleicher Titel
            tw = _woerter(e["titel"])
            ok = bool(fw and tw) and len(fw & tw) / len(fw | tw) >= 0.7
        if ok:
            aus.append({"id": e["id"], "titel": e["titel"], "text": e["text"][:300],
                        "projekt": e.get("projekt", "")})
    return aus[:5]


# --- Schreiben -----------------------------------------------------------------

def neu(titel: Any, text: Any, *, projekt: str = "", art: str = "fakt",
        bereich: str | None = None, schlagworte: Any = None, quelle: str = "mensch",
        widerspricht: str | None = None, trotzdem: bool = True,
        sicht: dict[str, Any] | None = None) -> dict[str, Any]:
    """Eintrag anlegen. trotzdem=False: bei ähnlichen Einträgen NICHT anlegen,
    sondern {"aehnlich": [...]} zurückgeben."""
    titel = _text(titel, "Titel", MAX_TITEL)
    text = _text(text, "Text", MAX_TEXT)
    if art not in ARTEN:
        raise WissenFehler(f"art muss {' oder '.join(ARTEN)} sein")
    projekt = pruefe_projekt(projekt)
    einst = einstellung()
    bereich = bereich or (bereich_von(projekt, einst) if projekt else "privat")
    if bereich not in BEREICHE:
        raise WissenFehler("bereich muss privat oder firma sein")
    pruefe_geheim(titel, text)
    worte = _schlagworte(schlagworte)
    if widerspricht:
        hole(widerspricht)
    if not trotzdem:
        aehn = aehnliche(titel, text, sicht if sicht is not None else {"bereich": bereich})
        if aehn:
            return {"angelegt": False, "aehnlich": aehn}
    with _sperre():
        if len(list(WURZEL.glob("*.md"))) >= MAX_EINTRAEGE:
            raise WissenFehler("Der Wissensspeicher ist voll")
        jetzt = _jetzt()
        eid = f"{time.strftime('%Y%m%d')}-{_slug(titel)}-{secrets.token_hex(2)}"
        e = {"id": eid, "titel": titel, "text": text, "art": art, "projekt": projekt,
             "bereich": bereich, "schlagworte": worte, "quelle": quelle[:80],
             "erstellt": jetzt, "bestaetigt": jetzt, "geaendert": jetzt}
        if widerspricht:
            e["widerspricht"] = widerspricht
        _schreibe(e)
    return {"angelegt": True, "eintrag": e}


def aendere(eid: str, *, titel: Any = None, text: Any = None, art: str | None = None,
            projekt: str | None = None, bereich: str | None = None, schlagworte: Any = None,
            quelle: str | None = None, sicht: dict[str, Any] | None = None) -> dict[str, Any]:
    with _sperre():
        e = hole(eid)
        if not sichtbar(e, sicht):
            raise WissenFehler(f"Eintrag „{eid}“ gibt es nicht")
        if titel is not None:
            e["titel"] = _text(titel, "Titel", MAX_TITEL)
        if text is not None:
            e["text"] = _text(text, "Text", MAX_TEXT)
        if art is not None:
            if art not in ARTEN:
                raise WissenFehler(f"art muss {' oder '.join(ARTEN)} sein")
            e["art"] = art
        if projekt is not None:
            e["projekt"] = pruefe_projekt(projekt)
            if e["projekt"]:        # Projekt-Einträge haben den Bereich ihres Projekts
                e["bereich"] = bereich_von(e["projekt"])
                bereich = None
        if bereich is not None:
            if bereich not in BEREICHE:
                raise WissenFehler("bereich muss privat oder firma sein")
            e["bereich"] = bereich
        if schlagworte is not None:
            e["schlagworte"] = _schlagworte(schlagworte)
        pruefe_geheim(e["titel"], e["text"])
        jetzt = _jetzt()
        e["geaendert"] = e["bestaetigt"] = jetzt
        if quelle:
            e["quelle"] = quelle[:80]
        _schreibe(e)
    return e


def bestaetige(eid: str, sicht: dict[str, Any] | None = None) -> dict[str, Any]:
    with _sperre():
        e = hole(eid)
        if not sichtbar(e, sicht):
            raise WissenFehler(f"Eintrag „{eid}“ gibt es nicht")
        e["bestaetigt"] = _jetzt()
        _schreibe(e)
    return e


def loesche(eid: str) -> None:
    with _sperre():
        p = _pfad(eid)
        if not p.exists():
            raise WissenFehler(f"Eintrag „{eid}“ gibt es nicht")
        p.unlink()


# --- Für das Lagebild (unterwegs) ----------------------------------------------

def unterwegs_abschnitt(bereich: str, grenze: int = 200) -> str:
    """Abschnitt „Wissen“ fürs Lagebild-Doc eines Kontos (vorlesbar)."""
    es = [e for e in alle() if e.get("bereich", "privat") == bereich]
    if not es:
        return ""
    es.sort(key=lambda e: (e.get("projekt") or "~", e["titel"].lower()))
    z = ["## Wissen", "",
         "Hier mit „Merk dir: …“ einen Eintrag diktieren; der Server sortiert ihn nachts ein.", ""]
    for e in es[:grenze]:
        wo = (e.get("projekt") or "").split("/")[-1] or "alle Projekte"
        text = " ".join(e["text"].split())
        z.append(f"- **{e['titel']}** ({wo}): {text[:300]}{'…' if len(text) > 300 else ''}")
    return "\n".join(z) + "\n"


MERK_RE = re.compile(r"^\s*(?:merk(?:e)?\s+dir|wissen)\s*[:,–-]\s*(.+)$", re.I | re.S)


def aus_unterwegs(text: str) -> str | None:
    """Text nach „Merk dir: …“ oder None."""
    m = MERK_RE.match(text or "")
    return m.group(1).strip() if m else None


# --- Pflege (API-Prozess): Meldungen, Spiegel ----------------------------------

GEMELDET = config.DATA_CONFIG_DIR / "wissen_gemeldet.json"


def neue_ungemeldet() -> list[dict[str, Any]]:
    """Einträge, die noch nicht über runden.melde gingen (Startwert: alles
    Vorhandene gilt als gemeldet)."""
    try:
        gemeldet = set(json.loads(GEMELDET.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        gemeldet = None
    es = alle()
    if gemeldet is None:
        config._atomic_write_text(GEMELDET, json.dumps([e["id"] for e in es]))
        return []
    return [e for e in es if e["id"] not in gemeldet]


def als_gemeldet(ids: list[str]) -> None:
    try:
        gemeldet = set(json.loads(GEMELDET.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        gemeldet = set()
    bekannt = {e["id"] for e in alle()}
    config._atomic_write_text(GEMELDET, json.dumps(sorted((gemeldet | set(ids)) & bekannt)))


def meldung(e: dict[str, Any]) -> dict[str, Any]:
    wo = (e.get("projekt") or "").split("/")[-1] or "global"
    titel = f"🧠 {e['titel']}"
    if e.get("widerspricht"):
        try:
            alt = hole(e["widerspricht"])["titel"]
        except WissenFehler:
            alt = e["widerspricht"]
        titel = f"🧠⚠ Widerspruch: {e['titel']} ↔ {alt}"
    return {"art": "wissen", "tag": f"wissen-{e['id']}", "titel": titel[:120],
            "text": f"{wo} · {e.get('quelle') or ''}: {e['text'][:200]}",
            "url": f"/?zeige=wissen&eintrag={e['id']}"}


_spiegel_stand: dict[str, Any] = {"hash": None, "zeit": None, "fehler": None}

README = """# Wissen (Spiegel)

Vom agent-dashboard gepflegter Spiegel des Wissensspeichers — je Eintrag eine Datei.
Änderungen HIER gehen beim nächsten Abgleich verloren: im Dashboard bearbeiten
(Fenster „Wissen“) oder per MCP-Tool wissen_merken/wissen_korrigieren.
Der Git-Verlauf hier ist die Geschichte jeder Änderung.
"""


def _stand_hash() -> str:
    h = hashlib.sha1()
    if WURZEL.is_dir():
        for p in sorted(WURZEL.glob("*.md")):
            try:
                h.update(p.name.encode() + b"\0" + p.read_bytes())
            except OSError:
                pass
    return h.hexdigest()


async def spiegeln(verbindung: str) -> dict[str, Any]:
    """~/wissen/ auf der Maschine an WURZEL angleichen und committen."""
    from app import remote_files
    h = _stand_hash()
    if h == _spiegel_stand["hash"]:
        return _spiegel_stand
    dateien = {p.name: p.read_bytes() for p in sorted(WURZEL.glob("*.md"))} if WURZEL.is_dir() else {}
    dateien["README.md"] = README.encode()
    try:
        async with remote_files._nutze(verbindung) as v:
            try:
                await v.sftp.mkdir("wissen")
            except Exception:  # noqa: BLE001 — gibt es schon
                pass
            da = {n for n in await v.sftp.listdir("wissen") if n.endswith(".md")}
            for name, roh in dateien.items():
                ziel = f"wissen/{name}"
                try:
                    async with v.sftp.open(ziel, "rb") as f:
                        if await f.read() == roh:
                            continue
                except Exception:  # noqa: BLE001
                    pass
                async with v.sftp.open(ziel + ".tmp", "wb") as f:
                    await f.write(roh)
                await v.sftp.posix_rename(ziel + ".tmp", ziel)
            for name in da - set(dateien):
                await v.sftp.remove(f"wissen/{name}")
            await v.conn.run(
                'cd "$HOME/wissen" && { [ -d .git ] || git init -q; } && git add -A && '
                '{ git diff --cached --quiet || git -c user.name=Wissen -c user.email=wissen@localhost '
                'commit -q -m "Wissen $(date +%F\\ %T)"; }', check=False, timeout=30)
        _spiegel_stand.update(hash=h, zeit=_jetzt(), fehler=None)
    except Exception as exc:  # noqa: BLE001 — nächster Versuch beim nächsten Takt
        _spiegel_stand.update(fehler=f"{verbindung}: {exc}"[:300])
    return _spiegel_stand


async def pflege() -> None:
    """Einmal: neue Einträge melden, Spiegel angleichen. Aus main.py je Minute."""
    from app import lagebild, runden
    neu_e = neue_ungemeldet()
    for e in neu_e:
        if e.get("quelle") != "mensch":
            await runden.melde(meldung(e))
    if neu_e:
        als_gemeldet([e["id"] for e in neu_e])
    verbindung = lagebild.lade().get("verbindung")
    if verbindung:
        await spiegeln(verbindung)


def spiegel_stand() -> dict[str, Any]:
    return dict(_spiegel_stand)


# --- Startvorschläge aus den Claude-Gedächtnissen ------------------------------

REMOTE_VORSCHLAG = ".agent-dashboard/wissen"
REMOTE_VORSCHLAG_SKRIPT = ".agent-dashboard/wissen_vorschlaege.py"
ERLEDIGT = config.DATA_CONFIG_DIR / "wissen_vorschlaege_erledigt.json"


def projekt_liste() -> list[dict[str, Any]]:
    """Alle Projekt-Terminals als Wissens-Projekte mit Bereich."""
    from app import projekte
    einst = einstellung()
    aus = []
    for verbindung, liste in sorted(projekte.lade_alle().items()):
        for p in liste:
            k = f"{verbindung}/{p['name']}"
            if _PROJEKT_RE.match(k):
                aus.append({"schluessel": k, "name": p["name"], "verbindung": verbindung,
                            "pfad": p.get("pfad") or "", "bereich": bereich_von(k, einst)})
    return aus


def vorschlag_auftrag(verbindung: str, modell: str = "haiku") -> dict[str, Any]:
    from app import konten
    einst = einstellung()
    alle_k = konten.lade()
    konto_fuer = {b: konto_von(b, einst) for b in BEREICHE}
    return {
        "modell": modell,
        "konten": {k["id"]: {"name": k["name"], "ordner": konten.ordner(k) or ".claude"} for k in alle_k},
        "projekte": [{"schluessel": p["schluessel"], "pfad": p["pfad"], "bereich": p["bereich"]}
                     for p in projekt_liste() if p["verbindung"] == verbindung and p["pfad"]],
        "konto_fuer": {b: k for b, k in konto_fuer.items() if k},
        "firma_konten": [k for b, k in konto_fuer.items() if b == "firma" and k],
    }


def _vorschlag_skript() -> Path:
    for w in (Path(__file__).resolve().parents[2], Path("/app")):
        p = w / "scripts" / "wissen_vorschlaege.py"
        if p.is_file():
            return p
    raise WissenFehler("scripts/wissen_vorschlaege.py fehlt im Dashboard")


async def vorschlaege_starten(verbindung: str) -> dict[str, Any]:
    from app import remote_files
    a = vorschlag_auftrag(verbindung)
    if not a["konto_fuer"]:
        raise WissenFehler("Kein Konto für Privat oder Firma gefunden (Einstellung „Konten“).")
    skript = _vorschlag_skript().read_bytes()
    try:
        async with remote_files._nutze(verbindung) as v:
            for d in (".agent-dashboard", REMOTE_VORSCHLAG):
                try:
                    await v.sftp.mkdir(d)
                except Exception:  # noqa: BLE001
                    pass
            st = await _lies_remote(v.sftp, f"{REMOTE_VORSCHLAG}/.status.json") or {}
            if st.get("laeuft") and time.time() - _iso_zeit(st.get("start")) < 4 * 3600:
                raise WissenFehler("Der Vorschlags-Lauf läuft schon.")
            for pfad, roh in ((REMOTE_VORSCHLAG_SKRIPT, skript),
                              (f"{REMOTE_VORSCHLAG}/.auftrag.json", json.dumps(a, ensure_ascii=False).encode())):
                async with v.sftp.open(pfad + ".tmp", "wb") as f:
                    await f.write(roh)
                await v.sftp.posix_rename(pfad + ".tmp", pfad)
            await v.conn.run(
                f'nohup setsid python3 "$HOME/{REMOTE_VORSCHLAG_SKRIPT}" lauf '
                f'> "$HOME/{REMOTE_VORSCHLAG}/.lauf.log" 2>&1 < /dev/null &', check=False, timeout=20)
    except WissenFehler:
        raise
    except Exception as exc:  # noqa: BLE001
        raise WissenFehler(f"„{verbindung}“ ist nicht erreichbar: {exc}") from exc
    return {"gestartet": True}


def _iso_zeit(wert: Any) -> float:
    try:
        return time.mktime(time.strptime(str(wert)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


async def _lies_remote(sftp, pfad: str) -> Any:
    try:
        async with sftp.open(pfad, "rb") as f:
            return json.loads((await f.read()).decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return None


def _erledigt() -> set[str]:
    try:
        return set(json.loads(ERLEDIGT.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


async def vorschlaege_stand(verbindung: str) -> dict[str, Any]:
    from app import remote_files
    async with remote_files._nutze(verbindung) as v:
        st = await _lies_remote(v.sftp, f"{REMOTE_VORSCHLAG}/.status.json") or {}
        vs = await _lies_remote(v.sftp, f"{REMOTE_VORSCHLAG}/.vorschlaege.json") or []
    fertig = _erledigt()
    offen = [x for x in vs if isinstance(x, dict) and x.get("id") not in fertig]
    return {"status": st, "vorschlaege": offen}


async def vorschlaege_erledigen(verbindung: str, uebernehmen: list[str],
                                verwerfen: list[str]) -> dict[str, Any]:
    stand = await vorschlaege_stand(verbindung)
    nach_id = {v["id"]: v for v in stand["vorschlaege"]}
    angelegt, fehler = [], []
    for vid in uebernehmen:
        v = nach_id.get(vid)
        if not v:
            continue
        try:
            r = neu(v["titel"], v["text"], projekt=v.get("projekt") or "", art=v.get("art") or "fakt",
                    bereich=v.get("bereich") if v.get("bereich") in BEREICHE else None,
                    schlagworte=v.get("schlagworte"), quelle=f"gedächtnis:{v.get('herkunft') or ''}")
            angelegt.append(r["eintrag"]["id"])
        except WissenFehler as exc:
            fehler.append({"id": vid, "fehler": str(exc)})
            continue
    erledigt = _erledigt() | {i for i in uebernehmen if i in nach_id and i not in {f["id"] for f in fehler}}
    erledigt |= {i for i in verwerfen if i in nach_id}
    config._atomic_write_text(ERLEDIGT, json.dumps(sorted(erledigt)))
    if angelegt:
        als_gemeldet(angelegt)      # selbst ausgewählt — keine Meldung an dich
    return {"angelegt": angelegt, "fehler": fehler}
