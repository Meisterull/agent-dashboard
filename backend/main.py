"""FastAPI-Wrapper um Orchestrator + Mailbox + Dashboard-Daten.

Endpunkte (alle unter /api, nginx proxyt /api -> 127.0.0.1:5000):

  GET  /api/health                 Liveness (Docker-Healthcheck), LLM-frei
  GET  /api/auth/check             Login nötig/vorhanden? (öffentlich)
  POST /api/auth/login             Login (Passwort) → Session-Cookie
  POST /api/auth/logout            Session-Cookie löschen
  GET  /api/auth/verify            nginx-auth_request fürs /ext/-Proxy (intern)
       alles Weitere unter /api    nur mit gültigem Session-Cookie (auth.py)
  GET  /api/agents                 Agenten = Mailbox-Ordner
  GET  /api/agents/{name}/tasks    Inbox (+ .processing als running) + Outbox
                                   + messages (Nachrichten/Antworten, #33)
                                   + verbrauch (Zähler heute/5 h/7 Tage, St.3)
  POST /api/agents/{name}/inbox/read-all  alles Erledigte ins Archiv (#21)
  POST /api/agents/{name}/inbox/{id}/read  eine Nachricht ins Archiv (#33)
  GET  /api/agents/{name}/inbox    alle Eingänge normalisiert (?kind=)
  GET  /api/questions              offene Rückfragen (needs_confirm, ?to= filtert)
  POST /api/questions/{agent}/{qid}/answer  Rückfrage beantworten
  POST /api/questions/{agent}/{qid}/close   Rückfrage ohne Antwort schließen (#23)
  POST /api/tasks/{agent}/{id}/close  hängengebliebenen Task manuell abschließen
  POST /api/chat                   Eine Chat-Runde (Orchestrator + Tool-Calls)
  POST /api/chat/stream            dito als SSE-Strom: tool-Events live + Abbruch (F3)
  POST /api/chat/stream/{id}/cancel  laufenden Stream-Turn anhalten
  GET  /api/chat/sessions          gespeicherte Sessions (SQLite, chat_store)
  GET  /api/chat/{id}              History einer Session (Anzeige-Format)
  DEL  /api/chat/{id}              Session löschen
  GET  /api/files?path=            Dateibaum im Workspace
  GET  /api/files/content?path=    Dateiinhalt
  PUT  /api/files/content          Dateiinhalt speichern (Editor)
  GET  /api/files/download?path=   Datei herunterladen
  GET  /api/files/download-ordner?path=  Ordner als ZIP, gestreamt (app/zipstrom.py)
  GET  /api/files/raw?path=        Datei anzeigen/abspielen (inline, echter Typ)
  POST /api/files/upload?path=&name=  Datei hochladen: Rumpf = Bytes, gestreamt
                                   (#48; multipart mit `files` geht weiter;
                                   &relpath=a/b/c.txt&vorhanden=behalten = Ordner, #84)
  POST /api/files/vorhanden        welche relativen Pfade es schon gibt (#84)
  GET  /api/upload/grenze          Grenze je Datei in MB (UPLOAD_MAX_MB, 0 = keine)
  POST /api/files/mkdir · /rename  Verzeichnis anlegen / umbenennen
  DEL  /api/files?path=            Datei/Ordner löschen
  GET  /api/remote/{name}/files    dasselbe für Agenten-PCs via SFTP
  GET  /api/remote/{name}/file     (…/file lesen, PUT speichern,
  GET  /api/remote/{name}/download  …/download, …/raw, …/upload,
                                    …/mkdir, …/rename, DELETE …/files,
                                    …/vorhanden, …/eingang-ordner,
                                    …/download-ordner = Ordner als ZIP)
  GET  /api/austausch              Austausch-Ordner je Maschine (an? wo?)
  PUT  /api/austausch/{name}       Ordner anlegen + Empfang einschalten
  DEL  /api/austausch/{name}       Empfang ausschalten (löscht nichts)
  POST /api/austausch/senden       Dateien Maschine → Austausch-Ordner einer anderen
  GET  /api/container              Container-Schalter je Rechner (Issue #49)
  PUT  /api/container/{name}/schalter  Docker/Proxmox für einen Rechner an/aus
  GET  /api/container/{name}       Container des Rechners (docker ps, pct list, qm list)
  GET  /api/container/{name}/{quelle}/{ziel}/dateien|lesen|download|logs  (nur lesend)
  POST /mcp/{agent}               MCP-Kanal über HTTPS (Bearer-Token je Agent)
  GET  /api/connections            SSH-Verbindungen (ohne Credentials)
  POST /api/connections            neue SSH-Verbindung (+ Key-Erzeugung)
  GET  /api/connections/{name}/pubkey  Public Key + Setup-Kommando
  DEL  /api/connections/{name}     UI-verwaltete Verbindung entfernen
  GET  /api/integrations           konfigurierte Integrationen (ohne Secrets)
  GET  /api/rollen                 Rollen für Task-Läufe (config/rollen/*.md)
  GET  /api/rollen/{name}          eine Rolle: Rohtext + geparste Felder
  PUT  /api/rollen/{name}          Rolle speichern · DELETE /api/rollen/{name} löschen
  GET  /api/zeitplaene             geplante Tasks (config/zeitplaene.yaml)
  PUT  /api/zeitplaene             Pläne speichern (ersetzt die Liste, validiert)
  POST /api/zeitplaene/{name}/jetzt  einen Plan sofort laufen lassen (Test)
  GET  /api/models                 Modell-Liste des aktiven Providers
  GET  /api/settings               Editierbare UI-Settings
  PUT  /api/settings               Settings speichern
  GET  /api/automatik              Automatikmodus: Not-Aus + Status je Agent
  POST /api/automatik/{name}       Automatik für einen Agenten an/aus
  POST /api/automatik/notaus       globaler Not-Aus (an = alle hart stoppen)
  GET  /api/events                 Mailbox-Änderungen als SSE (F4, Polling bleibt Fallback)
  GET  /api/push/key               Web-Push: VAPID-Key + Status (F10)
  POST /api/push/subscribe         Gerät für Push registrieren (Browser-Subscription)
  POST /api/push/unsubscribe       Gerät abmelden
  POST /api/push/test              Testbenachrichtigung an alle Geräte
  GET  /api/ssh/sessions           laufende Terminal-Sessions (Badge/Auto-Reopen)
  DEL  /api/ssh/{name}/session     Terminal-Session explizit beenden (?sid=…)
  GET  /api/ssh/{name}/buffer      Klartext-Replay-Puffer einer Session (?sid=…)
  GET  /api/projekte               Projekt-Terminals je Verbindung ({verbindung: [...]})
  PUT  /api/projekte/{verbindung}  Projektliste einer Verbindung ersetzen
  GET  /api/projekte/{v}/{p}/konto  Konto soll/ist eines Projekt-Terminals (F14)
  POST /api/projekte/{v}/{p}/neustart  Claude dort mit dem eingestellten Konto neu starten
  GET/PUT /api/konten              Claude-Konten (Name, Verzeichnis, Farbe; F14)
  GET  /api/einrichtung/{n}/konten  Konten auf der Maschine; POST …/konten/{k} einrichten
  WS   /ws/ssh/{name}              SSH-Terminal-Bridge (xterm.js)

Start (lokal):  cd backend && uvicorn main:app --host 127.0.0.1 --port 5000
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import posixpath
import re
import stat
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import mimetypes
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from app import auth, auto_watcher, chat_store, ereignisse, events, llm, push, remote_files
from app import mcp_scope, mcp_token, rollen, verbrauch, zeitplaene
from app.config import (
    KEYS_DIR,
    add_ui_connection,
    agent_connection,
    ist_erlaubtes_ext_ziel,
    load_agents_full,
    load_connections,
    load_settings,
    remove_ui_connection,
    save_settings,
)
from app import files as ws_files
from app.files import (
    FilesError,
    file_path,
    list_dir,
    read_file,
    write_file,
)
from app.remote_files import RemoteFilesError
from app import austausch, erinnerungen, freigaben, geheimnisse, liegezeit, zustellung, zwischenspeicher
from app import pakete, tagesbericht, vorgaenge
from app import konten, projektstatus, runden, skills, wissen
from app import config as _config
from app import container
from app import agent_einstellungen
from app import profil
from app import gesundheit
from app import telemetrie
from app import einrichtung
from app import leitstand
from app import lagebild
from app import benutzer
from app import upload
from app.austausch import AustauschError
from app.integrations import list_integrations
from app.mailbox import AGENT_NAME_RE, ORCHESTRATOR, Mailbox, normalize_envelope
from app.mailbox import pflege as mailbox_pflege
from app.orchestrator_core import mcp_session, run_turn
from app import projekte
from app.ssh_bridge import bridge as ssh_bridge, hole_verlauf, kill_session, list_sessions, trenne_clients

WORKSPACE = Path(os.environ.get("WORKSPACE_DIR", "/workspace"))
MAILBOXES = WORKSPACE / "mailboxes"

app = FastAPI(title="agent-dashboard", version="0.1.0")


@app.exception_handler(_config.ConfigFehler)
async def _config_fehler(_request: Request, exc: Exception) -> JSONResponse:
    """Bug-Hunt M22: kaputte agents_ui.yaml — ablehnen statt überschreiben."""
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.on_event("startup")
async def _automatik_start() -> None:
    """Automatikmodus-Manager (Issue #12): stellt den gewünschten Zustand aus
    settings.json wieder her und hält die Remote-Watcher per SSH."""
    auto_watcher.manager.start()


# Mailbox-Pflege: wie lange darf ein Task in .processing/ liegen, bevor er als
# verwaist gilt (Watcher gestorben), und wie lange bleiben Archiv/Outbox liegen.
# WICHTIG: STALE_TASK_ALTER muss über dem Wanduhr-Deckel des Watchers liegen
# (seit Issue #38 Default 7200 s, je Agent `automatik_timeout`), sonst würde
# ein noch laufender Task ein zweites Mal eingereiht. Zusätzlich zählt seit
# Issue #42 nicht mehr die reine Claim-Zeit, sondern das letzte LEBENSZEICHEN:
# der Watcher meldet sich alle 10 min per claim_task(erneut=True), jede echte
# MCP-Aktivität einer interaktiven Sitzung frischt die Agenten-Marke auf.
def _log_zeit() -> str:
    """Zeitstempel für Hintergrund-Logzeilen (Issue #40)."""
    from datetime import datetime as _dt
    return _dt.now().astimezone().isoformat(timespec="seconds")


PFLEGE_INTERVALL = float(os.environ.get("MAILBOX_PFLEGE_INTERVALL", "900"))
STALE_TASK_ALTER = float(os.environ.get("MAILBOX_STALE_ALTER", "10800"))  # 3 h
# Issue #46: Tasks, die eine INTERAKTIVE Sitzung beansprucht hat, gelten erst
# nach dieser längeren Frist als verwaist (eine Sitzung beansprucht den Stapel
# und baut dann stundenlang ohne Dashboard-Kontakt, nachts arbeitet niemand) —
# und werden nie aufgegeben. Die 3 h oben gelten für Watcher-Ansprüche.
STALE_SITZUNG_ALTER = float(os.environ.get("MAILBOX_STALE_ALTER_SITZUNG", "86400"))  # 24 h
# Issue #69: hält der Manager für einen Agenten gar keinen Watcher mehr
# (Automatik aus), gehen dessen Watcher-Ansprüche schon nach dieser Frist
# zurück in die Inbox. Drei Herzschläge des Watchers (alle 10 min) — ein von
# Hand gestarteter Watcher darf einen davon verpassen, ohne dass sein Task
# doppelt läuft. 0 schaltet die Regel ab.
STALE_WATCHER_WEG = float(os.environ.get("MAILBOX_STALE_WATCHER_WEG", "1800"))  # 30 min
# Aufbewahrungsfrist des aktiven Bereichs (Issue #60): Älteres wandert ins
# Monatsarchiv <mailbox>/.archiv/<JJJJ-MM>.jsonl.gz statt gelöscht zu werden.
# MAILBOX_ARCHIV_TAGE ist der ältere Name derselben Einstellung.
ARCHIV_TAGE = float(os.environ.get("MAILBOX_AUFBEWAHRUNG_TAGE")
                    or os.environ.get("MAILBOX_ARCHIV_TAGE", "30"))
FAILED_TAGE = float(os.environ.get("MAILBOX_FAILED_TAGE", "90"))
# Issue #21: alte response/answer wandern auch aus der INBOX ins Archiv — sonst
# wächst sie bei einem Agenten, der nie mark_read ruft, unbegrenzt weiter (und
# das Agenten-Panel zieht den ganzen Stapel alle 8 s mit). Tasks/Fragen bleiben
# unangetastet. 0 schaltet die Inbox-Rotation ab.
INBOX_TAGE = float(os.environ.get("MAILBOX_INBOX_TAGE", "14"))

_pflege_task: asyncio.Task | None = None


async def _mailbox_pflege_schleife() -> None:
    """Verwaiste Tasks zurück in die Warteschlange, alte Ablagen rotieren.

    Bewusst im API-Prozess und nicht im Watcher: der Watcher ist genau der
    Prozess, der bei Absturz/Not-Aus/Stromausfall stirbt und seinen Task als
    ewiges "running" hinterlässt.
    """
    while True:
        await asyncio.sleep(PFLEGE_INTERVALL)
        try:
            # IST-Zustand der Automatik HIER im Event-Loop lesen (Issue #69),
            # nicht im Pflege-Thread — der Manager gehört dem Loop.
            laufend = auto_watcher.manager.laufende() if STALE_WATCHER_WEG > 0 else None
            bericht = await asyncio.to_thread(
                mailbox_pflege, MAILBOXES, STALE_TASK_ALTER, ARCHIV_TAGE,
                INBOX_TAGE, STALE_SITZUNG_ALTER, FAILED_TAGE,
                STALE_WATCHER_WEG if laufend is not None else None, laufend,
            )
        except Exception as exc:  # noqa: BLE001 — Pflege darf die API nie killen
            print(f"{_log_zeit()} [pflege] Fehler: {exc}", flush=True)
            continue
        try:
            # Nicht abgeholte Dateien verfallen (Issue #57)
            await asyncio.to_thread(freigaben.aufraeumen, MAILBOXES)
            verfallen = await asyncio.to_thread(zwischenspeicher.aufraeumen)
            if verfallen:
                print(f"{_log_zeit()} [pflege] Zwischenspeicher: {verfallen} abgelaufene "
                      f"Datei(en) gelöscht", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{_log_zeit()} [pflege] Zwischenspeicher: {exc}", flush=True)
        try:
            rotiert = await asyncio.to_thread(ereignisse.rotiere_alle, MAILBOXES, ARCHIV_TAGE)
            if rotiert:
                print(f"{_log_zeit()} [pflege] Ereignis-Log rotiert: {rotiert} Einträge", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{_log_zeit()} [pflege] Ereignis-Rotation: {exc}", flush=True)
        if bericht["requeued"] or bericht["aufgegeben"] or bericht["geloescht"]:
            print(
                f"{_log_zeit()} [pflege] wieder eingereiht: {bericht['requeued'] or '-'}; "
                f"aufgegeben: {bericht['aufgegeben'] or '-'}; "
                f"alte Ablagen archiviert: {bericht['geloescht']}",
                flush=True,
            )


@app.on_event("startup")
async def _pflege_start() -> None:
    global _pflege_task
    _pflege_task = asyncio.create_task(_mailbox_pflege_schleife())


@app.on_event("startup")
async def _events_start() -> None:
    """Mailbox-Wächter (F4/F10): SSE-Events an die Frontends + Push-Auslöser."""
    events.start()


ERINNERUNG_TAKT = float(os.environ.get("ERINNERUNG_TAKT", "30"))
# Issue #70: „dort ist niemand" = Automatik aus UND seit so vielen Minuten hat
# keine Sitzung über den MCP-Kanal das Postfach abgefragt (Marke .aktiv).
ERINNERUNG_NIEMAND_MIN = float(os.environ.get("ERINNERUNG_NIEMAND_MIN", "15"))


def _niemand_da(name: str, laufend: set[str]) -> bool:
    if name in laufend:
        return False
    try:
        seit = Mailbox(MAILBOXES, name).sekunden_seit_lebenszeichen()
    except (ValueError, OSError):
        return False
    return seit is None or seit > ERINNERUNG_NIEMAND_MIN * 60
_erinnerung_task: asyncio.Task | None = None


async def _erinnerungen_schleife() -> None:
    """Fällige Erinnerungen (Issue #52) in die Inbox ihres Agenten legen —
    auch verspätete: nach einem Neustart wird nachgeholt."""
    while True:
        try:
            settings = load_settings()
            an = settings.get("automatik") or {}
            laufend = auto_watcher.manager.laufende()   # IST-Zustand, im Loop gelesen
            zugestellt = await asyncio.to_thread(
                erinnerungen.stelle_faellige_zu, MAILBOXES, lambda name: bool(an.get(name)),
                None, lambda name: _niemand_da(name, laufend))
            for e in zugestellt:
                print(f"{_log_zeit()} [erinnerung] {e['agent']}: {e['id']} zugestellt "
                      f"als {e['art']}"
                      + (" (beim Menschen fällig)" if e.get("mensch") == "faellig" else ""),
                      flush=True)
                # Issue #70: was beim Menschen fällig ist, kommt aufs Handy —
                # mit Knöpfen. Abgeschaltet bleibt die Anzeige im Banner.
                if (e.get("mensch") == erinnerungen.M_FAELLIG
                        and erinnerungen.push_erlaubt(settings, e["agent"])):
                    m = erinnerungen.push_meldung(e)
                    await push.sende_an_alle(m["titel"], m["text"], tag=m["tag"],
                                             url=m["url"], extra=m["extra"])
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"{_log_zeit()} [erinnerung] Fehler: {exc}", flush=True)
        # Tagesbericht (Issue #63): derselbe Takt, eine Meldung am Tag
        try:
            settings = load_settings()
            if tagesbericht.faellig(settings, MAILBOXES):
                text = await asyncio.to_thread(tagesbericht.push_text, MAILBOXES, settings)
                tagesbericht.merke_gesendet(MAILBOXES)
                if text:
                    await push.sende_an_alle(
                        "📋 Tagesbericht", text, tag="tagesbericht",
                        url="/?tab=agenten&zeige=bericht",
                        extra={"art": "bericht", "optionen": ["pause7", "abbestellen"]})
                    print(f"{_log_zeit()} [bericht] Tagesbericht gesendet", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{_log_zeit()} [bericht] Fehler: {exc}", flush=True)
        await asyncio.sleep(ERINNERUNG_TAKT)


# --- Leitstand: neue Post von selbst zustellen (Issue #80 B) -----------------
LEITSTAND_POST_TAKT = float(os.environ.get("LEITSTAND_POST_TAKT", "30"))
_leitstand_post_task: asyncio.Task | None = None


async def leitstand_post_runde() -> str:
    """Eine Runde: Rückgabe, was geschah (für Log und Tests)."""
    ls = await asyncio.to_thread(leitstand.einstellung)
    if not (ls["an"] and ls["post"]):
        return "aus"
    sid = await asyncio.to_thread(chat_store.letzte_leitstand_session)
    neu = await asyncio.to_thread(leitstand.neue_post, MAILBOXES)
    if not sid or not neu:
        return "nichts"
    lock = _lock_for(sid)
    if lock.locked():
        return "laeuft"            # nie in einen laufenden Lauf hinein
    if not await asyncio.to_thread(leitstand.darf_zustellen, MAILBOXES):
        return "deckel"
    # erst merken, dann zustellen: ein Absturz mittendrin darf nicht doppelt zustellen
    await asyncio.to_thread(leitstand.zugestellt, MAILBOXES, neu)
    text = leitstand.post_text(neu)
    async with lock:
        messages = await asyncio.to_thread(chat_store.load, sid)
        messages.append({"role": "user", "content": text, "zustellung": True})
        gemerkt = await asyncio.to_thread(chat_store.einstellung, sid)
        await _leitstand_turn(sid, messages, ChatIn(message=text, session_id=sid),
                              gemerkt["model"], gemerkt["reasoning"])
    return f"zugestellt:{len(neu)}"


async def _leitstand_post_schleife() -> None:
    gemeldet = ""
    while True:
        try:
            ergebnis = await leitstand_post_runde()
            if ergebnis.startswith("zugestellt") or (ergebnis == "deckel" and gemeldet != "deckel"):
                print(f"{_log_zeit()} [leitstand] Post: {ergebnis}", flush=True)
            gemeldet = ergebnis
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"{_log_zeit()} [leitstand] Post-Zustellung: {exc}", flush=True)
        await asyncio.sleep(LEITSTAND_POST_TAKT)


@app.on_event("startup")
async def _leitstand_post_start() -> None:
    global _leitstand_post_task
    _leitstand_post_task = asyncio.create_task(_leitstand_post_schleife())


# --- Lagebild (20.12.2026): Planer jede Minute -------------------------------
LAGEBILD_TAKT = float(os.environ.get("LAGEBILD_TAKT", "60"))
_lagebild_task: asyncio.Task | None = None


async def _lagebild_schleife() -> None:
    while True:
        try:
            ergebnis = await lagebild.runde(MAILBOXES)
            if ergebnis not in ("nichts", "laeuft"):
                print(f"{_log_zeit()} [lagebild] {ergebnis}", flush=True)
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"{_log_zeit()} [lagebild] {exc}", flush=True)
        await asyncio.sleep(LAGEBILD_TAKT)


@app.on_event("startup")
async def _lagebild_start() -> None:
    global _lagebild_task
    _lagebild_task = asyncio.create_task(_lagebild_schleife())


@app.on_event("startup")
async def _projektstatus_start() -> None:
    global _projektstatus_task
    _projektstatus_task = asyncio.create_task(projektstatus.schleife())


_projektstatus_task = None


@app.get("/api/projektstatus")
async def projektstatus_lesen() -> dict:
    """Status aller Projekt-Terminals (arbeitet/wartet/frei/aus) aus dem
    Speicher des Wächters — billig, das Frontend fragt alle paar Sekunden."""
    return {"status": projektstatus.waechter.ausgabe(),
            "maschinen": projektstatus.waechter.maschinen, "jetzt": time.time()}


class SichtbarIn(BaseModel):
    verbindung: str
    projekt: str


@app.post("/api/projektstatus/sichtbar")
async def projektstatus_sichtbar(body: SichtbarIn) -> dict:
    """Browser zeigt dieses Terminal gerade → keine Push-Meldung dafür."""
    projektstatus.waechter.melde_sichtbar(body.verbindung[:64], body.projekt[:64])
    return {"ok": True}


# --- Globale Skills (27.12.2026, Stufe B, app/skills.py) --------------------

def _skill_fehler(exc: Exception) -> HTTPException:
    return HTTPException(400, str(exc))


@app.on_event("startup")
async def _skills_start() -> None:
    global _skills_task, _runden_task
    _skills_task = asyncio.create_task(skills.schleife())
    _runden_task = asyncio.create_task(runden.schleife())


_skills_task = None
_runden_task = None


@app.get("/api/skills")
async def skills_liste() -> dict:
    return {"skills": skills.liste(), "stand": skills.stand,
            "maschinen": skills.maschinen(), "block": bool(skills.block_text())}


class SkillNeuIn(BaseModel):
    name: str
    beschreibung: str


@app.post("/api/skills")
async def skill_neu(body: SkillNeuIn) -> dict:
    try:
        e = skills.neu(body.name, body.beschreibung)
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    skills.anstossen()
    return e


@app.get("/api/skills/fremde/{maschine}")
async def skills_fremde(maschine: str) -> dict:
    try:
        return {"skills": await skills.fremde(maschine)}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Maschine nicht erreichbar: {exc}") from exc


class SkillUebernahmeIn(BaseModel):
    maschine: str
    namen: list[str]


@app.post("/api/skills/uebernehmen")
async def skills_uebernehmen(body: SkillUebernahmeIn) -> dict:
    try:
        return {"skills": await skills.uebernehmen(body.maschine, body.namen[:50])}
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc


@app.post("/api/skills/import")
async def skills_import(request: Request, ersetzen: bool = False) -> dict:
    roh = await request.body()
    try:
        e = skills.import_zip(roh, ersetzen=ersetzen)
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    skills.anstossen()
    return {"skills": e}


@app.get("/api/skills/export")
async def skills_export_alle() -> Response:
    return Response(skills.export_zip(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="skills.zip"'})


@app.post("/api/skills/abgleich")
async def skills_abgleich() -> dict:
    return {"stand": await skills.abgleich_alle()}


@app.get("/api/skills/{name}/export")
async def skill_export(name: str) -> Response:
    try:
        roh = skills.export_zip([skills.pruefe_name(name)])
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    return Response(roh, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


@app.get("/api/skills/{name}/datei")
async def skill_datei_lesen(name: str, pfad: str) -> dict:
    try:
        return {"pfad": pfad, "text": skills.lies_datei(name, pfad)}
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc


class SkillDateiIn(BaseModel):
    pfad: str
    text: str


@app.put("/api/skills/{name}/datei")
async def skill_datei_schreiben(name: str, body: SkillDateiIn) -> dict:
    try:
        e = skills.schreibe_datei(name, body.pfad, body.text)
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    skills.anstossen()
    return e


@app.delete("/api/skills/{name}/datei")
async def skill_datei_loeschen(name: str, pfad: str) -> dict:
    try:
        e = skills.loesche_datei(name, pfad)
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    skills.anstossen()
    return e


@app.delete("/api/skills/{name}")
async def skill_loeschen(name: str) -> dict:
    try:
        skills.loesche(name)
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    skills.anstossen()
    return {"ok": True}


class SkillProjektIn(BaseModel):
    verbindung: str
    projekt: str


@app.post("/api/skills/{name}/in-projekt")
async def skill_in_projekt(name: str, body: SkillProjektIn) -> dict:
    try:
        return await skills.in_projekt(body.verbindung, body.projekt, name)
    except skills.SkillFehler as exc:
        raise _skill_fehler(exc) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Maschine nicht erreichbar: {exc}") from exc


# --- Wissensspeicher (27.12.2026, app/wissen.py) ----------------------------

WISSEN_TAKT = float(os.environ.get("WISSEN_TAKT", "60"))
_wissen_task: asyncio.Task | None = None


async def _wissen_schleife() -> None:
    await asyncio.sleep(15)
    while True:
        try:
            await wissen.pflege()
        except Exception as exc:  # noqa: BLE001 — die Schleife darf nie sterben
            print(f"{_log_zeit()} [wissen] {exc}", flush=True)
        await asyncio.sleep(WISSEN_TAKT)


@app.on_event("startup")
async def _wissen_start() -> None:
    global _wissen_task
    _wissen_task = asyncio.create_task(_wissen_schleife())


def _wissen_sicht(request: Request) -> dict | None:
    b = _gast(request)
    return None if b is None else wissen.sicht_fuer_gast(b)


def _wissen_fehler(exc: Exception) -> HTTPException:
    return HTTPException(404 if "gibt es nicht" in str(exc) else 400, str(exc))


@app.get("/api/wissen")
async def wissen_liste(request: Request, q: str = "", filter: str = "", projekt: str = "",
                       anzahl: int = 200) -> dict:
    sicht = _wissen_sicht(request)
    eintraege = await asyncio.to_thread(wissen.suche, q[:300], sicht, max(1, min(anzahl, 500)),
                                        filter[:20], projekt[:100])
    projekte_ = await asyncio.to_thread(wissen.projekt_liste)
    if sicht is not None:
        projekte_ = [p for p in projekte_ if p["schluessel"] in sicht["projekte"]]
        return {"eintraege": eintraege, "projekte": projekte_, "gast": True}
    from app import lagebild
    return {"eintraege": eintraege, "projekte": projekte_, "einstellung": wissen.einstellung(),
            "spiegel": wissen.spiegel_stand(), "maschine": lagebild.lade().get("verbindung") or "",
            "gesamt": len(await asyncio.to_thread(wissen.alle))}


class WissenIn(BaseModel):
    titel: str | None = None
    text: str | None = None
    art: str | None = None
    projekt: str | None = None
    bereich: str | None = None
    schlagworte: list[str] | str | None = None


@app.post("/api/wissen")
async def wissen_neu(body: WissenIn) -> dict:
    try:
        r = await asyncio.to_thread(
            wissen.neu, body.titel, body.text, projekt=body.projekt or "", art=body.art or "fakt",
            bereich=body.bereich or None, schlagworte=body.schlagworte, quelle="mensch")
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc
    return r["eintrag"]


@app.get("/api/wissen/einstellung")
async def wissen_einstellung_lesen() -> dict:
    return wissen.einstellung()


@app.put("/api/wissen/einstellung")
async def wissen_einstellung_setzen(body: dict = Body(...)) -> dict:
    try:
        return await asyncio.to_thread(wissen.speichere_einstellung, body)
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc


def _wissen_maschine() -> str:
    from app import lagebild
    v = lagebild.lade().get("verbindung")
    if not v:
        raise HTTPException(400, "Keine Leitstand-Maschine gewählt (Lagebild-Einstellung).")
    return v


@app.post("/api/wissen/vorschlaege/start")
async def wissen_vorschlaege_start() -> dict:
    try:
        return await wissen.vorschlaege_starten(_wissen_maschine())
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc


@app.get("/api/wissen/vorschlaege")
async def wissen_vorschlaege() -> dict:
    try:
        return await wissen.vorschlaege_stand(_wissen_maschine())
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Maschine nicht erreichbar: {exc}") from exc


class VorschlaegeIn(BaseModel):
    uebernehmen: list[str] = []
    verwerfen: list[str] = []


@app.post("/api/wissen/vorschlaege/erledigen")
async def wissen_vorschlaege_erledigen(body: VorschlaegeIn) -> dict:
    return await wissen.vorschlaege_erledigen(_wissen_maschine(), body.uebernehmen[:500],
                                              body.verwerfen[:500])


@app.get("/api/wissen/{eid}")
async def wissen_eintrag(eid: str, request: Request) -> dict:
    try:
        e = await asyncio.to_thread(wissen.hole, eid)
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc
    if not wissen.sichtbar(e, _wissen_sicht(request)):
        raise HTTPException(404, f"Eintrag „{eid}“ gibt es nicht")
    return dict(e, veraltet=wissen.veraltet(e))


@app.put("/api/wissen/{eid}")
async def wissen_aendern(eid: str, body: WissenIn) -> dict:
    try:
        return await asyncio.to_thread(
            wissen.aendere, eid, titel=body.titel, text=body.text, art=body.art,
            projekt=body.projekt, bereich=body.bereich, schlagworte=body.schlagworte)
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc


@app.post("/api/wissen/{eid}/bestaetigen")
async def wissen_bestaetigen(eid: str) -> dict:
    try:
        return await asyncio.to_thread(wissen.bestaetige, eid)
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc


@app.delete("/api/wissen/{eid}")
async def wissen_loeschen(eid: str) -> dict:
    try:
        await asyncio.to_thread(wissen.loesche, eid)
    except wissen.WissenFehler as exc:
        raise _wissen_fehler(exc) from exc
    return {"ok": True}


# --- Meldungen in Runden + Sammelstelle (app/runden.py) ---------------------

@app.get("/api/runde")
async def runde_lesen() -> dict:
    d = runden.lade()
    einst = runden.einstellung(load_settings())
    naechste = None
    if d["gesammelt"] and einst["runde_min"]:
        naechste = float(d.get("letzte") or 0) + einst["runde_min"] * 60
    return {"gesammelt": d["gesammelt"], "verlauf": d["verlauf"], "letzte": d.get("letzte") or 0,
            "naechste": naechste, "einstellung": einst}


class AbhakenIn(BaseModel):
    ids: list[str] | None = None


@app.post("/api/runde/abhaken")
async def runde_abhaken(body: AbhakenIn) -> dict:
    d = runden.lade()
    runden.abhaken(d, body.ids)
    runden.speichere(d)
    return {"ok": True}


@app.on_event("startup")
async def _erinnerungen_start() -> None:
    global _erinnerung_task
    _erinnerung_task = asyncio.create_task(_erinnerungen_schleife())


@app.on_event("startup")
async def _planer_start() -> None:
    """Zeitpläne (Paket St.2): fällige Pläne als ganz normale Tasks posten —
    Automatik, Rückfragen und Push greifen dann von selbst."""
    zeitplaene.start()


@app.on_event("shutdown")
async def _automatik_stop() -> None:
    # Container fährt herunter — hart schließen, die Reconcile-Logik startet
    # die Watcher nach dem Neustart aus settings.json neu.
    if _pflege_task is not None:
        _pflege_task.cancel()
    if _erinnerung_task is not None:
        _erinnerung_task.cancel()
    events.stop()
    zeitplaene.stop()
    # Reconcile ZUERST beenden (Review P1-9) — sonst startet er die gerade
    # hart gestoppten Watcher ≤15 s später wieder, mitten im Herunterfahren.
    auto_watcher.manager.stop()
    await auto_watcher.manager.stopp_alle_hart(rueckreihen=False)

# --- Auth ---------------------------------------------------------------
# Alles unter /api ist geschützt außer Health (Docker-Healthcheck) und den
# Auth-Endpunkten selbst. WebSockets werden separat in ws_ssh geprüft
# (HTTP-Middleware greift dort nicht).

_PUBLIC_PATHS = {"/api/health", "/api/auth/login", "/api/auth/check"}


@app.middleware("http")
async def _require_session(request: Request, call_next):
    path = request.url.path
    request.state.sitzung = None
    if path.startswith("/api") and path not in _PUBLIC_PATHS:
        sitz = await asyncio.to_thread(auth.sitzung, request.cookies.get(auth.COOKIE_NAME))
        if sitz is None:
            return JSONResponse({"detail": "nicht angemeldet"}, status_code=401)
        # Gäste (app/benutzer.py): alles verboten außer der Allowlist —
        # die Routen prüfen dazu Verbindung, Projekt-sid und Pfad.
        if sitz["rolle"] == "gast" and not benutzer.erlaubt(sitz["benutzer"], request.method, path):
            return JSONResponse({"detail": "für Gäste nicht freigegeben"}, status_code=403)
        request.state.sitzung = sitz
    return await call_next(request)


def _gast(request: Request) -> dict | None:
    """Der angemeldete Gast oder None (Admin)."""
    sitz = getattr(request.state, "sitzung", None)
    return sitz["benutzer"] if sitz and sitz.get("rolle") == "gast" else None


async def _gast_pfad(request: Request, name: str, *pfade: str, wurzel_ok: bool = True) -> None:
    """Datei-Routen: für Gäste muss jeder Pfad unterhalb eines freigegebenen
    Projektordners liegen (aufgelöst auf der Maschine)."""
    b = _gast(request)
    if b is None:
        return
    try:
        async with remote_files.sftp_client(name) as sftp:
            for p in pfade:
                if not await benutzer.pfad_ok(b, p, sftp, wurzel_ok=wurzel_ok):
                    raise HTTPException(403, "Pfad liegt außerhalb des freigegebenen Projekts")
    except HTTPException:
        raise
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


class LoginIn(BaseModel):
    password: str
    name: str = ""


@app.get("/api/auth/verify")
async def auth_verify(request: Request) -> Response:
    """nginx auth_request für /ext/ (externe Fenster, z. B. noVNC).

    Die Session-Middleware hat den Cookie schon geprüft — das allein genügt
    aber nicht: der /ext/-Proxy erlaubt nginx-seitig JEDE private IPv4, und
    was er ausliefert, läuft unter der Origin des Dashboards. Eine beliebige
    LAN-Seite könnte damit per JavaScript die gesamte API mit dem
    Session-Cookie bedienen (Dateien, SSH-Keys, Terminals). Deshalb hier die
    zweite Hälfte der Prüfung: nur ausdrücklich eingetragene Ziele.

    Maßgeblich ist X-Ext-Ziel (nginx-Captures = echtes Proxy-Ziel), NICHT die
    Original-URI — siehe ist_erlaubtes_ext_ziel.
    """
    if not ist_erlaubtes_ext_ziel(request.headers.get("X-Ext-Ziel")):
        return Response(status_code=403)
    return Response(status_code=204)


@app.get("/api/auth/check")
async def auth_check(request: Request) -> dict:
    sitz = await asyncio.to_thread(auth.sitzung, request.cookies.get(auth.COOKIE_NAME))
    return {
        "required": auth.enabled(),
        "authed": sitz is not None,
        "rolle": sitz["rolle"] if sitz else None,
    }


@app.get("/api/ich")
async def ich(request: Request) -> dict:
    """Wer bin ich — die Gast-Ansicht baut sich daraus."""
    b = _gast(request)
    if b is None:
        return {"rolle": "admin"}
    return {"rolle": "gast", "name": b["name"], "verbindung": b.get("verbindung") or "",
            "projekte": [{"name": p["name"], "pfad": p["pfad"],
                          "eigen": p["name"] in (b.get("eigene") or [])
                          and p["name"] not in (b.get("projekte") or [])}
                         for p in projekte.lade(b.get("verbindung") or "")
                         if p["name"] in benutzer.alle_projekte(b)]}


class EigenesIn(BaseModel):
    name: str


@app.post("/api/ich/projekte")
async def eigenes_projekt_neu(request: Request, body: EigenesIn) -> dict:
    """Gast legt ein eigenes Projekt an: Ordner in SEINEM Home (über seine
    Verbindung, mkdir legt exklusiv an) + Projekt-Terminal."""
    b = _gast(request)
    if b is None:
        raise HTTPException(400, "nur für Gäste — Projekte des Admins: + → Projekte")
    try:
        name = benutzer.pruefe_eigenes(b, body.name)
    except benutzer.BenutzerFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    pfad = benutzer.eigener_pfad(b, name)
    try:
        async with remote_files.sftp_client(b["verbindung"]) as sftp:
            await sftp.mkdir(pfad)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — gibt es schon o. ä.
        raise HTTPException(409, f"Ordner {pfad} lässt sich nicht anlegen ({exc})") from exc
    try:
        await asyncio.to_thread(benutzer.eigenes_merken, b["name"], name)
    except (benutzer.BenutzerFehler, projekte.ProjektFehler) as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"name": name, "pfad": pfad}


@app.delete("/api/ich/projekte/{name}")
async def eigenes_projekt_weg(request: Request, name: str) -> dict:
    """Eigenes Projekt aus der Liste nehmen — der Ordner bleibt."""
    b = _gast(request)
    if b is None:
        raise HTTPException(400, "nur für Gäste")
    try:
        await asyncio.to_thread(benutzer.eigenes_merken, b["name"], name, True)
    except (benutzer.BenutzerFehler, projekte.ProjektFehler) as exc:
        raise HTTPException(400, str(exc)) from exc
    await kill_session(b["verbindung"], f"p:{name}")
    return {"entfernt": name, "ordner_bleibt": benutzer.eigener_pfad(b, name)}


@app.post("/api/auth/login")
async def auth_login(body: LoginIn, response: Response) -> dict:
    if not auth.enabled():
        return {"ok": True}
    name = body.name.strip().lower()
    if name and name != "admin":
        gast = await asyncio.to_thread(benutzer.pruefe_passwort, name, body.password)
        if gast is None:
            await asyncio.sleep(0.8)
            raise HTTPException(401, "falscher Name oder falsches Passwort")
        token = auth.make_gast_token(gast)
    elif auth.verify_password(body.password):
        token = auth.make_token()
    else:
        await asyncio.sleep(0.8)  # simple Brute-Force-Bremse
        raise HTTPException(401, "falsches Passwort")
    response.set_cookie(
        auth.COOKIE_NAME,
        token,
        max_age=auth.SESSION_TTL,
        httponly=True,
        samesite="lax",
        secure=True,  # https in Prod; localhost gilt im Browser als secure
    )
    return {"ok": True}


@app.post("/api/auth/logout")
async def auth_logout(response: Response) -> dict:
    response.delete_cookie(auth.COOKIE_NAME)
    return {"ok": True}

# Chat-History liegt in SQLite (/workspace/chat.db, app/chat_store.py);
# hier nur noch die pro-Session-Locks gegen parallele Turns.
_locks: dict[str, asyncio.Lock] = {}


def _lock_for(session_id: str) -> asyncio.Lock:
    lock = _locks.setdefault(session_id, asyncio.Lock())
    if len(_locks) > 200:
        # Ohne Aufräumen wächst der Dict mit jeder je gesehenen Session-ID.
        # Ungenutzte Locks (niemand wartet, keiner hält) dürfen weg.
        # Review N: zwischen release() und Aufwachen des Wartenden ist ein
        # Lock kurz "unlocked", obwohl jemand ansteht — der bekäme sonst ein
        # verwaistes Lock, und ein neuer Request liefe parallel in den Turn.
        for sid, l in [(s, x) for s, x in _locks.items() if s != session_id]:
            if not l.locked() and not getattr(l, "_waiters", None):
                _locks.pop(sid, None)
    return lock




# --- Modelle ---------------------------------------------------------------

class ChatIn(BaseModel):
    message: str
    session_id: str | None = None
    # Anhänge als Daten statt als Textzeile (Issue #53): Workspace-Pfade der
    # Uploads (uploads/chat/…). Der Server hängt sie strukturiert an.
    files: list[str] | None = None
    # Modell + Reasoning-Stufe dieser Unterhaltung (Issue #80): None = was an
    # der Unterhaltung gemerkt ist, "" = Standard aus den Einstellungen.
    model: str | None = None
    reasoning: str | None = None
    # Wer antwortet (Issue #80 B): "leitstand" | "" (eingebauter Orchestrator).
    # Gilt nur für eine NEUE Unterhaltung; None = Vorgabe (Leitstand, wenn
    # eingerichtet). Danach steht es an der Unterhaltung fest.
    art: str | None = None


def _mb(groesse: int) -> str:
    return (f"{groesse / 1048576:.1f} MB" if groesse >= 1048576
            else f"{max(1, groesse // 1024)} KB")


def _ist_anhang_ordner(p) -> bool:
    """Ordner unterhalb von uploads/ (nie uploads/ oder uploads/chat selbst)."""
    teile = p.relative_to(ws_files.WORKSPACE).parts
    return p.is_dir() and not p.is_symlink() and len(teile) >= 4 and teile[0] == "uploads"


def _ordner_umfang(p) -> tuple[int, int]:
    anzahl = groesse = 0
    for ordner, _unter, dateien in os.walk(p, followlinks=False):
        for d in dateien:
            f = os.path.join(ordner, d)
            if os.path.isfile(f) and not os.path.islink(f):
                anzahl += 1
                groesse += os.path.getsize(f)
    return anzahl, groesse


async def _chat_text(body: "ChatIn") -> str:
    """Nachricht samt Anhang-Liste (Name, Typ, Größe) für den Orchestrator."""
    zeilen = []
    for rel in (body.files or [])[:20]:
        try:
            p = ws_files._safe(str(rel))
            if p.relative_to(ws_files.WORKSPACE).parts[0] != "uploads":
                continue
            if _ist_anhang_ordner(p):
                # Ordner-Anhang (#84): eine Zeile mit Umfang statt jeder Datei
                anzahl, groesse = await asyncio.to_thread(_ordner_umfang, p)
                zeilen.append(f"- {p.relative_to(ws_files.WORKSPACE)}/ (Ordner, {anzahl} Dateien, "
                              f"{_mb(groesse)})")
                continue
            if not p.is_file():
                continue
            groesse = p.stat().st_size
        except Exception:  # noqa: BLE001 — ein kaputter Pfad kippt den Chat nicht
            continue
        zeilen.append(f"- {p.relative_to(ws_files.WORKSPACE)} ({_medientyp(p.name)}, {_mb(groesse)})")
    if not zeilen:
        return body.message
    return (body.message + ("\n\n" if body.message else "") + "Anhänge:\n"
            + "\n".join(zeilen))


class ChatOut(BaseModel):
    session_id: str
    reply: str
    tool_calls: list[dict]
    # womit die Antwort entstand (Issue #80)
    modell: str = ""
    stufe: str = ""
    stufe_ignoriert: bool = False


def _pruefe_chat_wahl(model: str | None, reasoning: str | None) -> None:
    if model and not llm.modell_ok(model):
        raise HTTPException(400, "Modell: nur Buchstaben, Ziffern und . _ : / @ - (höchstens 200 Zeichen).")
    if reasoning and not llm.reasoning_ok(reasoning):
        raise HTTPException(400, f"Reasoning-Stufe: {', '.join(llm.REASONING_STUFEN)} — oder leer für den Standard.")


async def _chat_art(body: "ChatIn") -> str:
    """Wer antwortet: an einer bestehenden Unterhaltung fest, bei einer neuen
    die Wahl bzw. die Vorgabe (Leitstand, sobald einer eingerichtet ist)."""
    stand = await asyncio.to_thread(chat_store.leitstand_stand, body.session_id)
    ls = await asyncio.to_thread(leitstand.einstellung)
    if stand["neu"]:
        art = body.art if body.art is not None else ("leitstand" if ls["an"] else "")
    else:
        art = stand["art"]
    if art not in ("", "leitstand"):
        raise HTTPException(400, 'art: "leitstand" oder leer.')
    if art == "leitstand":
        if not ls["an"]:
            raise HTTPException(400, "Es ist kein Leitstand eingerichtet (Einstellungen → Leitstand).")
        if body.model and body.model not in leitstand.MODELLE:
            raise HTTPException(400, f"Modell für den Leitstand: {', '.join(leitstand.MODELLE)} — oder leer.")
        if body.reasoning and body.reasoning not in leitstand.STUFEN:
            raise HTTPException(400, f"Stufe für den Leitstand: {', '.join(leitstand.STUFEN)} — oder leer.")
    return art


class _Lesequelle:
    """Lokale Datei als asynchrone Quelle für remote_files.eingang_upload."""

    def __init__(self, f) -> None:
        self.f = f

    async def read(self, n: int) -> bytes:
        return await asyncio.to_thread(self.f.read, n)


async def _ordner_in_eingang(maschine: str, ordner) -> str:
    """Ordner-Anhang (#84) samt Unterordnern in den Eingang der Leitstand-
    Maschine; liefert den Anzeigepfad des (frei benannten) Ordners dort."""
    try:
        ziel = await remote_files.eingang_ordner(maschine, ordner.name)
        dateien = await asyncio.to_thread(austausch.ordner_dateien, ordner)
        for pfad, teile in dateien:
            rel = "/".join([*teile, os.path.basename(pfad)])
            with open(pfad, "rb") as f:
                await remote_files.upload_file(maschine, ziel["path"], os.path.basename(pfad),
                                               _Lesequelle(f), rel, "behalten")
    except (RemoteFilesError, austausch.AustauschError, FilesError) as exc:
        raise leitstand.LeitstandFehler(str(exc)) from exc
    return ziel["anzeige"]


async def _leitstand_text(body: "ChatIn", maschine: str) -> str:
    """Nachricht für den Leitstand; Anhänge kommen vorher in den Eingang der
    Leitstand-Maschine (~/.agent-dashboard/eingang/…) — dort liest die Sitzung."""
    pfade = []
    for rel in (body.files or [])[:20]:
        try:
            p = ws_files._safe(str(rel))
            if p.relative_to(ws_files.WORKSPACE).parts[0] != "uploads":
                continue
            if _ist_anhang_ordner(p):
                pfade.append(f"- {await _ordner_in_eingang(maschine, p)}/ (Ordner)")
                continue
            if not p.is_file():
                continue
        except leitstand.LeitstandFehler:
            raise
        except Exception:  # noqa: BLE001
            continue
        with open(p, "rb") as f:
            try:
                erg = await remote_files.eingang_upload(maschine, p.name, _Lesequelle(f))
            except RemoteFilesError as exc:
                raise leitstand.LeitstandFehler(str(exc)) from exc
        pfade.append(f"- {erg['path']} ({_medientyp(p.name)})")
    if not pfade:
        return body.message
    return (body.message + ("\n\n" if body.message else "")
            + "Anhänge (liegen auf dieser Maschine):\n" + "\n".join(pfade))


async def _leitstand_turn(session_id: str, messages: list[dict], body: "ChatIn",
                          wahl_modell: str, wahl_stufe: str, on_tool=None,
                          ist_abgebrochen=None, lauf_id: str | None = None) -> dict:
    """Eine Nachricht an die Leitstand-Sitzung (Issue #80 B). `messages` ist
    der gespeicherte Verlauf samt der neuen user-Nachricht; er wird hier
    fortgeschrieben und gespeichert. Rückgabe wie run_turn plus Extras."""
    ls = await asyncio.to_thread(leitstand.einstellung)
    stand = await asyncio.to_thread(chat_store.leitstand_stand, session_id)
    try:
        text = await _leitstand_text(body, ls["maschine"])
        messages[-1]["content"] = text
        erg = await leitstand.lauf(text, stand["sid"] or None, wahl_modell, wahl_stufe,
                                   on_tool, ist_abgebrochen, lauf_id)
    except leitstand.LeitstandFehler:
        await asyncio.to_thread(chat_store.save, session_id, messages)
        await asyncio.to_thread(chat_store.setze_leitstand, session_id, "leitstand")
        await asyncio.to_thread(chat_store.setze_einstellung, session_id, wahl_modell, wahl_stufe)
        raise
    inhalt = erg.get("text") or ""
    if erg.get("abgebrochen"):
        inhalt = (inhalt + "\n\n" if inhalt else "") + "_(abgebrochen)_"
    elif erg.get("fehler"):
        inhalt = (inhalt + "\n\n" if inhalt else "") + f"⚠ {erg['fehler']}"
    if erg.get("neu_begonnen"):
        inhalt = "_(Die bisherige Sitzung gab es auf der Maschine nicht mehr — neu begonnen.)_\n\n" + inhalt
    eintrag = {"role": "assistant", "content": inhalt,
               "tool_calls": erg.get("tool_calls") or [],
               "modell": erg.get("modell") or wahl_modell or "", "reasoning": wahl_stufe,
               "maschine": ls["maschine"], "kosten": erg.get("kosten"),
               "sitzung": erg.get("session_id") or stand["sid"],
               "verweigert": erg.get("verweigert") or []}
    messages.append(eintrag)
    await asyncio.to_thread(chat_store.save, session_id, messages)
    await asyncio.to_thread(chat_store.setze_leitstand, session_id, "leitstand",
                            erg.get("session_id") or stand["sid"] or "")
    await asyncio.to_thread(chat_store.setze_einstellung, session_id, wahl_modell, wahl_stufe)
    return {"text": inhalt, "tool_calls": [{"name": c["name"], "input": c["input"]}
                                           for c in eintrag["tool_calls"]],
            "modell": eintrag["modell"], "reasoning": wahl_stufe,
            "abgebrochen": bool(erg.get("abgebrochen")), "leitstand": True,
            "maschine": ls["maschine"], "kosten": erg.get("kosten"), "sitzung": eintrag["sitzung"],
            "workdir": ls["workdir"]}


async def _chat_cfg(session_id: str | None, model: str | None,
                    reasoning: str | None) -> tuple[dict, str, str]:
    """Wirksame Provider-Konfiguration einer Unterhaltung: Env → Einstellungen
    (`orch_model`) → an der Unterhaltung gemerkt → mit der Nachricht gewählt.
    Rückgabe: (cfg, gewähltes Modell, gewählte Stufe) — "" = Standard."""
    _pruefe_chat_wahl(model, reasoning)
    cfg = llm.apply_settings(llm.provider_from_env(), load_settings())
    gemerkt = await asyncio.to_thread(chat_store.einstellung, session_id)
    wahl_modell = gemerkt["model"] if model is None else model
    wahl_stufe = gemerkt["reasoning"] if reasoning is None else reasoning
    if wahl_modell:
        cfg = {**cfg, "model": wahl_modell}
    if wahl_stufe:
        cfg = {**cfg, "reasoning": wahl_stufe}
    return cfg, wahl_modell, wahl_stufe


class ExternalWindowIn(BaseModel):
    name: str
    url: str


class SettingsIn(BaseModel):
    # Achtung: neue Felder müssen AUCH in config.ALLOWED_KEYS stehen, sonst
    # verwirft save_settings sie still.
    language: str | None = None
    orch_model: str | None = None
    external_windows: list[ExternalWindowIn] | None = None
    verbrauch_schwelle_5h: int | None = None
    # Hinweis auf liegende Tasks (Issue #59) — Felder siehe liegezeit.STANDARD
    liegezeit: dict | None = None
    # Tagesbericht (Issue #63) — Felder siehe tagesbericht.STANDARD
    tagesbericht: dict | None = None
    # Push für Erinnerungen an den Menschen (Issue #70): {an, ohne, pause_bis}
    erinnerung_push: dict | None = None
    # Hinweis „niemand liest" (Issue #77): {an, stunden, ohne, pause_bis}
    niemand_liest: dict | None = None
    # Ampel der Claude-Sitzungen (Issue #82): {gelb_kontext, gelb_h, rot_kontext, rot_h, push}
    sitzung_ampel: dict | None = None


# --- Health / Agenten / Tasks ---------------------------------------------

@app.get("/api/health")
async def health() -> dict:
    """Liveness — hängt bewusst NICHT von MCP/Anthropic ab (Docker-Healthcheck)."""
    return {"status": "ok"}


@app.get("/api/agents")
async def agents() -> dict:
    names = sorted(p.name for p in MAILBOXES.iterdir() if p.is_dir()) if MAILBOXES.exists() else []
    return {"agents": names}


# Envelope-/Task-IDs kommen als Pfadsegment aus der URL. Ohne Prüfung wäre
# `%2e%2e` ein Weg aus mailboxes/ heraus — und answer_question SCHREIBT auf
# den zusammengebauten Pfad. Konvention des Projekts: nie roh joinen.
_ENV_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _agent_base(name: str) -> Path:
    """Geprüftes Mailbox-Verzeichnis eines Agenten."""
    if not AGENT_NAME_RE.fullmatch(name):
        raise HTTPException(400, f"ungültiger Agentenname: {name!r}")
    base = MAILBOXES / name
    if not base.is_dir():
        raise HTTPException(404, f"Agent '{name}' unbekannt.")
    return base


def _geprüfte_id(wert: str, feld: str) -> str:
    if not _ENV_ID_RE.fullmatch(wert or ""):
        raise HTTPException(400, f"ungültige {feld}: {wert!r}")
    return wert


def _read_jsons(folder: Path) -> list[dict[str, Any]]:
    out = []
    if folder.exists():
        for p in sorted(folder.glob("*.json")):
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                # Review N: EINE nicht-UTF-8-Datei ließ sonst /api/agents/*,
                # /api/questions … mit 500 antworten — Panel tot für alle.
                continue
            if isinstance(obj, dict):  # Bug-Hunt M8: `[]`/`null` ebenso
                out.append(obj)
    return out


def _lese_outbox(ordner: Path, tage: float = 8.0) -> list[dict[str, Any]]:
    """Outbox mit mtime-Vorfilter (Review P2): das Panel pollt alle 8 s je
    Agent, und 30 Tage ungekürzte Task-Ergebnisse zu parsen ruckelte spürbar.
    8 Tage decken die Anzeige und das 7-Tage-Verbrauchsfenster; das ältere
    Archiv bleibt auf der Platte (Rotation: MAILBOX_ARCHIV_TAGE)."""
    import time as _zeit

    grenze = _zeit.time() - tage * 86400
    out: list[dict[str, Any]] = []
    if ordner.exists():
        for p in sorted(ordner.glob("*.json")):
            try:
                if p.stat().st_mtime < grenze:
                    continue
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                continue
    return out


# Polling-Last (Issue #41): das Panel fragt alle 8 s je Agent. Gemessen lieferte
# EIN Agent dabei jedes Mal 171 KB — unverändert, Poll für Poll, ~100 MB/h je
# offenem Tab (am Handy über VPN: Datenvolumen und Akku). Zwei Hebel:
#   1. Die Liste trägt lange Texte nur noch gekürzt (`gekuerzt: true`); den
#      vollen Eintrag holt das Panel beim Aufklappen (/outbox/{task_id}).
#   2. ETag: unveränderter Stand → 304 ohne Körper. Der Browser-Cache gibt dem
#      fetch() dann transparent die letzte Antwort.
TASKS_TEXT_DECKEL = int(os.environ.get("TASKS_TEXT_DECKEL", "600"))
_LANGE_FELDER = ("result", "log", "instruction")


def _kuerze_eintrag(eintrag: dict[str, Any]) -> dict[str, Any]:
    gekuerzt = False
    out = dict(eintrag)
    for feld in _LANGE_FELDER:
        wert = out.get(feld)
        if isinstance(wert, str) and len(wert) > TASKS_TEXT_DECKEL:
            out[feld] = wert[:TASKS_TEXT_DECKEL] + "…"
            gekuerzt = True
    if gekuerzt:
        out["gekuerzt"] = True
    return out


def _etag_antwort(request: Request, daten: Any) -> Response:
    roh = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    etag = '"' + hashlib.sha256(roh).hexdigest()[:32] + '"'
    kopf = {"ETag": etag, "Cache-Control": "no-cache"}
    # nginx macht beim Komprimieren aus starken schwache ETags (W/"…") — beim
    # Vergleich zählt nur der Wert; mehrere Kandidaten kommen kommagetrennt.
    bekannt = {teil.strip().removeprefix("W/")
               for teil in (request.headers.get("if-none-match") or "").split(",")}
    if etag in bekannt:
        return Response(status_code=304, headers=kopf)
    return Response(roh, media_type="application/json", headers=kopf)


@app.get("/api/agents/{name}/tasks")
async def agent_tasks(name: str, request: Request) -> Response:
    base = _agent_base(name)
    # to_thread (Review P2): der 8-s-Poll je Agent parste Inbox + komplette
    # Outbox synchron im Event-Loop — Terminals ruckelten mit.
    daten = await asyncio.to_thread(_agent_tasks_sync, name, base)
    return _etag_antwort(request, daten)


@app.get("/api/agents/{name}/ereignisse")
async def agent_ereignisse(name: str, request: Request, limit: int = 50,
                           vor: str | None = None, seit: str | None = None,
                           art: str | None = None, probleme: bool = False,
                           ohne_routine: bool = False) -> Response:
    """Ereignis-Log eines Agenten (Beobachtbarkeit): neueste zuerst; `vor` =
    „mehr laden", `art` = kommagetrennte Arten, `probleme` = nur warnung/fehler,
    `ohne_routine` = ohne Pflege-Zeilen (Issue #71)."""
    _agent_base(name)
    arten = [a.strip() for a in (art or "").split(",") if a.strip()] or None
    daten = await asyncio.to_thread(
        ereignisse.lies, MAILBOXES, name, max(1, min(int(limit), 500)), vor, seit, arten,
        probleme, ohne_routine)
    return _etag_antwort(request, daten)


@app.get("/api/agents/{name}/inbox-task/{task_id}")
async def agent_inbox_task(name: str, task_id: str) -> dict:
    """Ein offener Task UNGEKÜRZT (Bug-Hunt N9): die Liste trägt die
    Anweisung nur angeschnitten, die Inbox-Karte zeigte sie aber, als wäre sie
    vollständig. Gesucht in inbox/ und .processing/."""
    base = _agent_base(name)
    task_id = _geprüfte_id(task_id, "Task-ID")

    def suche() -> dict | None:
        for ordner in (base / "inbox", base / "inbox" / ".processing"):
            direkt = ordner / f"{task_id}.json"
            kandidaten = [direkt] if direkt.exists() else sorted(ordner.glob("*.json"))
            for p in kandidaten:
                try:
                    env = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(env, dict) and env.get("task_id") == task_id:
                    return env
        return None

    gefunden = await asyncio.to_thread(suche)
    if gefunden is None:
        raise HTTPException(404, f"Task {task_id} liegt nicht (mehr) in der Inbox.")
    return gefunden


@app.get("/api/agents/{name}/outbox/{task_id}")
async def agent_outbox_eintrag(name: str, task_id: str) -> dict:
    """Eine Antwort UNGEKÜRZT — das Panel lädt sie beim Aufklappen nach
    (Issue #41), statt alle Ergebnistexte mit jedem Poll zu übertragen."""
    base = _agent_base(name)
    task_id = _geprüfte_id(task_id, "Task-ID")
    pfad = base / "outbox" / f"{task_id}-response.json"
    try:
        return await asyncio.to_thread(
            lambda: json.loads(pfad.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        pass
    # Issue #60: ältere Antworten liegen im Monatsarchiv
    def im_archiv() -> dict | None:
        if not base.is_dir():
            return None
        for e in Mailbox(MAILBOXES, name).archiv_lesen("outbox"):
            if e.get("_datei") == pfad.name:
                return e
        return None
    gefunden = await asyncio.to_thread(im_archiv)
    if gefunden is None:
        raise HTTPException(404, f"Antwort zu {task_id} nicht gefunden.")
    return gefunden


def _agent_tasks_sync(name: str, base: Path) -> dict:
    roh = _read_jsons(base / "inbox")
    inbox = [e for e in roh if e.get("kind", "task") == "task"]
    # Beanspruchte Tasks (.processing/) sichtbar machen — als "running";
    # geparkte (Rückfrage offen, Issue #17) behalten ihr needs_confirm.
    claimed = [
        {**e, "status": "needs_confirm" if e.get("status") == "needs_confirm" else "running"}
        for e in _read_jsons(base / "inbox" / ".processing")
        if e.get("kind", "task") == "task"
    ]
    # Alles Nicht-Task aus derselben Lesung mitgeben (Issue #33): Nachrichten,
    # Antworten und Task-Ergebnisse lagen zwar in der Inbox, waren am Dashboard
    # aber unsichtbar — wer am Handy nachsah, hielt die Zustellung für kaputt.
    # Bewusst im SELBEN Endpunkt statt als zweiter Poll: das Panel fragt alle
    # 8 s für JEDEN Agenten, ein zweiter Aufruf verdoppelte diese Last.
    messages = sorted(
        (normalize_envelope(e) for e in roh if e.get("kind", "task") != "task"),
        key=lambda m: m.get("created_at") or "",
        reverse=True,  # neueste zuerst — anders als Tasks, die FIFO abgearbeitet werden
    )
    outbox = _lese_outbox(base / "outbox")
    return {
        "agent": name,
        "inbox": [_kuerze_eintrag(e) for e in inbox + claimed],
        # Der Verbrauch unten rechnet auf der UNGEKÜRZTEN Outbox — gekürzt
        # wird nur, was über die Leitung geht.
        "outbox": [_kuerze_eintrag(e) for e in outbox],
        "messages": messages,
        # Dateien, die noch auf Abholung durch diese Maschine warten (#57)
        "abzuholen": zwischenspeicher.liste(name),
        # Was läuft (Issue #75): von der Sitzung selbst gemeldet; leer = unbekannt
        "sitzungen": profil.sitzungen(MAILBOXES, name),
        "profil": {k: v for k, v in profil.profil(name).items() if k in ("model", "effort")},
        # Claude-Konto (F14): eingestellt für diesen Agenten + die Liste, damit
        # das Panel Kennungen an Ergebnissen und im Verbrauch benennen kann
        **_konto_angaben(name),
        # Verbrauch der interaktiven Sitzungen (Issue #74), von Claude Code
        # selbst gemeldet; None = diese Maschine meldet (noch) nichts
        "sitzungsverbrauch": telemetrie.uebersicht(MAILBOXES, name),
        # Schwelle fürs Panel (Issue #59): ab so vielen Minuten ist „wartet
        # seit …" gelb. 0 = Hinweis aus.
        "liegezeit_schwelle": (
            liegezeit.schwelle_min(liegezeit.einstellung(load_settings()), name)
            if liegezeit.einstellung(load_settings()).get("an") else 0),
        # Verbrauchszähler (St.3): aus der OHNEHIN gelesenen Outbox gerechnet —
        # kein zweiter Poll, kein Doppel-I/O. Schwelle aus den Settings.
        "verbrauch": verbrauch.aggregiere(
            outbox,
            schwelle=int(load_settings().get("verbrauch_schwelle_5h") or 0),
        ),
    }


def _konto_angaben(name: str) -> dict[str, Any]:
    liste = [konten.kurz(k) for k in konten.lade()]
    if not any(a.get("name") == name for a in load_agents_full()):
        return {"konto": None, "konten": liste}  # Postfach ohne Maschine (orchestrator …)
    try:
        return {"konto": konten.kurz(konten.fuer_agent(name)), "konten": liste}
    except konten.KontoFehler as exc:
        return {"konto": {"id": "", "name": "?", "farbe": "rot", "fehler": str(exc)},
                "konten": liste}


# --- Erinnerungs-Postfach (Issue #52) ---------------------------------------

class ErinnerungIn(BaseModel):
    when: str
    text: str | None = None
    project: str | None = None
    als: str | None = None


def _erinnerung_agent(name: str) -> str:
    _agent_base(name)  # Namensprüfung
    bekannt = {a.get("name") for a in load_agents_full()}
    if MAILBOXES.is_dir():
        bekannt |= {p.name for p in MAILBOXES.iterdir() if p.is_dir()}
    if name not in bekannt:
        raise HTTPException(404, f"unbekannter Agent '{name}'")
    return name


@app.get("/api/agents/{name}/erinnerungen")
async def erinnerungen_liste(name: str, erledigte: bool = False) -> dict:
    _agent_base(name)
    return {"agent": name, "erinnerungen": await asyncio.to_thread(
        erinnerungen.liste, MAILBOXES, name, erledigte)}


@app.post("/api/agents/{name}/erinnerungen")
async def erinnerung_anlegen(name: str, body: ErinnerungIn) -> dict:
    """Der Mensch legt für einen Agenten eine Erinnerung an."""
    _erinnerung_agent(name)
    try:
        return await asyncio.to_thread(
            lambda: erinnerungen.lege_an(MAILBOXES, name, body.when, body.text or "",
                                         body.project, body.als, von="dashboard"))
    except erinnerungen.ErinnerungFehler as exc:
        raise HTTPException(400, str(exc)) from exc


@app.put("/api/agents/{name}/erinnerungen/{eid}")
async def erinnerung_verschieben(name: str, eid: str, body: ErinnerungIn) -> dict:
    _agent_base(name)
    try:
        return await asyncio.to_thread(erinnerungen.verschiebe, MAILBOXES, name, eid, body.when)
    except erinnerungen.ErinnerungFehler as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/agents/{name}/erinnerungen/{eid}")
async def erinnerung_loeschen(name: str, eid: str) -> dict:
    _agent_base(name)
    try:
        return await asyncio.to_thread(erinnerungen.loesche, MAILBOXES, name, eid)
    except erinnerungen.ErinnerungFehler as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Gesundheit je Maschine (Issue #77) -----------------------------------

class GesundheitHinweisIn(BaseModel):
    aktion: str


def _gesundheit_zeilen() -> list[dict]:
    return gesundheit.zeilen(MAILBOXES, auto_watcher.manager.laufende(),
                             mcp_scope.read_port_map())


@app.get("/api/gesundheit")
async def gesundheit_uebersicht(frisch: bool = False) -> dict:
    """Eine Zeile je Agent mit Ampeln. Der Postfach-Teil ist immer aktuell;
    `frisch=1` fragt zusätzlich die Maschinen per SSH ab (Claude-Code-Version,
    Anmeldung, Tunnel) — nur beim Öffnen der Übersicht und auf Knopfdruck."""
    if frisch:
        port_fuer = {a["name"]: (a.get("connection") or {}).get("mcp_port") or 9000
                     for a in load_agents_full()
                     if a.get("name") and (a.get("connection") or {}).get("type") == "ssh"
                     and (a.get("connection") or {}).get("host")}
        await gesundheit.pruefe_fern(list(port_fuer), port_fuer)
    return {"agents": await asyncio.to_thread(_gesundheit_zeilen),
            "hinweis": gesundheit.hinweis_einstellung(load_settings()),
            "sitzung_ampel": gesundheit.ampel_einstellung(load_settings())}


class FrischeSitzungIn(BaseModel):
    sitzung: str


@app.post("/api/gesundheit/{name}/frisch")
async def gesundheit_frisch(name: str, body: FrischeSitzungIn) -> dict:
    """Knopf „Frische Sitzung" (Issue #82): auf der Maschine den Helfer aus
    #81 starten — er lässt die Sitzung ihren Stand sichern und tippt /clear,
    sobald sie frei ist."""
    _einstellungen_name(name)
    conn = agent_connection(name)
    if not conn or conn.get("type") != "ssh":
        raise HTTPException(400, f"'{name}' ist keine SSH-Maschine.")
    ergebnis = await gesundheit.frisch_starten(name, body.sitzung)
    if ergebnis.get("ok"):
        ereignisse.schreibe(MAILBOXES, name, "frisch",
                            f"Frische Sitzung von Hand angestoßen ({body.sitzung[:8]})",
                            sitzung=body.sitzung, zustand="ausgeloest")
    return ergebnis


@app.post("/api/gesundheit/{name}/claude-update")
async def gesundheit_claude_update(name: str) -> dict:
    """`claude update` auf der Maschine — nur auf Knopfdruck; danach wird die
    Maschine neu geprüft."""
    _einstellungen_name(name)
    conn = agent_connection(name)
    if not conn or conn.get("type") != "ssh":
        raise HTTPException(400, f"'{name}' ist keine SSH-Maschine.")
    ergebnis = await gesundheit.claude_update(name)
    await gesundheit.pruefe_fern([name], {name: conn.get("mcp_port") or 9000})
    return ergebnis


@app.post("/api/gesundheit/{name}/hinweis")
async def gesundheit_hinweis(name: str, body: GesundheitHinweisIn) -> dict:
    """Aus dem Push „niemand liest": `pause7` = eine Woche Ruhe für diesen
    Agenten, `abbestellen` = für ihn nie mehr."""
    _einstellungen_name(name)
    einst = gesundheit.hinweis_einstellung(load_settings())
    if body.aktion == "abbestellen":
        einst["ohne"] = sorted({*(einst.get("ohne") or []), name})
    elif body.aktion == "pause7":
        from datetime import datetime as _dt, timedelta as _td
        pausen = dict(einst.get("pause_bis") or {})
        pausen[name] = (_dt.now().astimezone() + _td(days=7)).isoformat(timespec="minutes")
        einst["pause_bis"] = pausen
    else:
        raise HTTPException(400, "aktion: pause7 | abbestellen")
    save_settings({"niemand_liest": einst})
    return {"agent": name, "aktion": body.aktion}


# --- Agenten-Einstellungen (Issue #73) ------------------------------------

class AgentEinstellungenIn(BaseModel):
    setzen: dict[str, Any] | None = None       # feld → Wert (None = bewusst leeren)
    zuruecksetzen: list[str] | None = None     # zurück auf den Stand der Datei


class ZurueckrollenIn(BaseModel):
    version: int


class WorkdirIn(BaseModel):
    pfad: str


def _einstellungen_antwort(name: str) -> dict:
    daten = agent_einstellungen.stand(name)
    if daten is None:
        raise HTTPException(404, f"Agent '{name}' steht in keiner Konfigurationsdatei.")
    daten["verlauf"] = agent_einstellungen.verlauf(name, 30)
    # Für den Hinweis im Dialog: läuft gerade ein Watcher? Dann greift das
    # meiste erst mit dessen (sanftem) Neustart, also ab dem nächsten Lauf.
    daten["automatik_laeuft"] = name in auto_watcher.manager.laufende()
    return daten


def _einstellungen_name(name: str) -> str:
    if not AGENT_NAME_RE.fullmatch(name):
        raise HTTPException(400, f"ungültiger Agentenname: {name!r}")
    return name


@app.get("/api/agents/{name}/einstellungen")
async def agent_einstellungen_lesen(name: str) -> dict:
    """Einstellbare Felder eines Agenten mit Wert und Herkunft (Dashboard /
    yaml / Standard), dazu der Verlauf der Änderungen."""
    return await asyncio.to_thread(_einstellungen_antwort, _einstellungen_name(name))


_PROFIL_FELDER = {"model", "effort", "profil_auf_maschine", "subagenten", "subagenten_modell"}


async def _profil_auf_maschine(name: str) -> dict:
    """Profil in ~/.claude/settings.json der Maschine schreiben (Issue #75).
    Scheitert es (Maschine aus, Datei kaputt), steht der Grund in `fehler` —
    die gespeicherte Einstellung bleibt davon unberührt."""
    p = await asyncio.to_thread(profil.profil, name)
    if not p["ssh"]:
        return {"fehler": "Diese Maschine erreicht das Dashboard nicht per SSH — "
                          "dort lässt sich nichts schreiben."}
    try:
        async with remote_files.sftp_client(name) as sftp:
            return await profil.schreibe_auf_maschine(sftp, p)
    except profil.ProfilFehler as exc:
        return {"fehler": str(exc)}
    except Exception as exc:  # noqa: BLE001 — Verbindung, Rechte: Klartext statt 500
        return {"fehler": f"Maschine nicht erreichbar: {exc}"}


@app.put("/api/agents/{name}/einstellungen")
async def agent_einstellungen_speichern(name: str, body: AgentEinstellungenIn) -> dict:
    """Schreibt in die Überlagerungsdatei — agents.yaml bleibt unberührt.
    Ungültiges wird mit Klartext abgelehnt, dann wird nichts gespeichert."""
    _einstellungen_name(name)
    try:
        await asyncio.to_thread(agent_einstellungen.aendere, name,
                                body.setzen or {}, body.zuruecksetzen or [])
    except agent_einstellungen.EinstellungFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    auto_watcher.manager.anstossen()   # geänderte Flags gleich bemerken
    antwort = await asyncio.to_thread(_einstellungen_antwort, name)
    # Issue #75: ist „auf die Maschine schreiben" an und hat sich am Profil
    # etwas geändert, gleich nachziehen — und sagen, was dabei herauskam.
    beruehrt = (set(body.setzen or {}) | set(body.zuruecksetzen or [])) & _PROFIL_FELDER
    if beruehrt and antwort["felder"]["profil_auf_maschine"]["wert"] is True:
        antwort["maschine"] = await _profil_auf_maschine(name)
    return antwort


@app.post("/api/agents/{name}/profil/schreiben")
async def agent_profil_schreiben(name: str) -> dict:
    """Knopf „jetzt schreiben": Modell und Reasoning-Stufe des Agenten in
    ~/.claude/settings.json der Maschine setzen — nur diese zwei Schlüssel."""
    _einstellungen_name(name)
    if await asyncio.to_thread(agent_einstellungen.stand, name) is None:
        raise HTTPException(404, f"Agent '{name}' steht in keiner Konfigurationsdatei.")
    return await _profil_auf_maschine(name)


@app.post("/api/agents/{name}/verbrauchsmeldung/einrichten")
async def verbrauchsmeldung_einrichten(name: str, request: Request) -> dict:
    """Knopf „auf der Maschine einrichten" (Issue #74): trägt die
    OpenTelemetry-Variablen in den env-Block von ~/.claude/settings.json ein
    (bzw. schaltet sie ab, wenn die Meldung für den Agenten aus ist). Nur
    diese Einträge, alles andere bleibt byte-gleich, Sicherung daneben.
    Token-Maschinen erreicht das Dashboard nicht — sie bekommen den Block
    zum Einfügen."""
    _einstellungen_name(name)
    conn = agent_connection(name)
    if conn is None:
        raise HTTPException(404, f"Agent '{name}' steht in keiner Konfigurationsdatei.")
    an = await asyncio.to_thread(telemetrie.angenommen, name)
    if conn.get("type") != "ssh":
        basis = f"{request.headers.get('x-forwarded-proto') or request.url.scheme}://" \
                f"{request.headers.get('host') or request.url.netloc}"
        werte = telemetrie.env_werte(f"{basis}/mcp/{name}/otel/v1/metrics", an,
                                     "Authorization=Bearer <Token dieser Maschine>")
        return {"von_hand": True,
                "env": {pfad[-1]: wert for pfad, wert in werte.items()},
                "hinweis": "Diese Maschine erreicht das Dashboard nicht per SSH. Die Einträge in "
                           "den env-Block von ~/.claude/settings.json der Maschine übernehmen."}
    port = int(conn.get("mcp_port") or 9000)
    werte = telemetrie.env_werte(f"http://127.0.0.1:{port}{telemetrie.ROUTE}", an)
    try:
        async with remote_files.sftp_client(name) as sftp:
            ergebnis = await profil.schreibe_werte(sftp, werte)
    except profil.ProfilFehler as exc:
        return {"fehler": str(exc)}
    except Exception as exc:  # noqa: BLE001 — Verbindung, Rechte: Klartext statt 500
        return {"fehler": f"Maschine nicht erreichbar: {exc}"}
    ergebnis["an"] = an
    ergebnis["hinweis"] = ("Gilt für Sitzungen, die ab jetzt gestartet werden — laufende "
                           "Sitzungen melden erst nach einem Neustart.")
    return ergebnis


@app.get("/api/sitzungen")
async def sitzungen_alle() -> dict:
    """Was läuft wo (Issue #75): je Agent die gemeldeten Sitzungen und sein
    eingestelltes Profil — für die Kennung an Terminal-Tab und Agenten-Kopf."""
    def sammeln() -> dict:
        aus = {}
        for agent in load_agents_full():
            name = agent.get("name")
            if not name:
                continue
            p = profil.profil(name)
            aus[name] = {"profil": {"model": p["model"], "effort": p["effort"]},
                         "sitzungen": profil.sitzungen(MAILBOXES, name)}
        return aus
    return {"agents": await asyncio.to_thread(sammeln)}


@app.post("/api/agents/{name}/einstellungen/zurueckrollen")
async def agent_einstellungen_zurueck(name: str, body: ZurueckrollenIn) -> dict:
    _einstellungen_name(name)
    try:
        await asyncio.to_thread(agent_einstellungen.rolle_zurueck, name, body.version)
    except agent_einstellungen.EinstellungFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    auto_watcher.manager.anstossen()
    return await asyncio.to_thread(_einstellungen_antwort, name)


@app.post("/api/agents/{name}/einstellungen/pruefe-workdir")
async def agent_workdir_pruefen(name: str, body: WorkdirIn) -> dict:
    """Gibt es das Arbeitsverzeichnis auf der Maschine? (per SFTP, Knopf
    „prüfen" im Dialog) — ändert nichts."""
    _einstellungen_name(name)
    try:
        pfad = agent_einstellungen.pruefe("workdir", body.pfad)
    except agent_einstellungen.EinstellungFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    if not pfad:
        raise HTTPException(400, "workdir: kein Pfad angegeben")
    try:
        async with remote_files.sftp_client(name) as sftp:
            ist_ordner = await sftp.isdir(pfad)
            gibt_es = ist_ordner or await sftp.exists(pfad)
    except remote_files.RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — Verbindung weg, Rechte: Klartext
        raise HTTPException(502, f"Maschine nicht erreichbar: {exc}") from exc
    return {"pfad": pfad, "vorhanden": bool(ist_ordner),
            "hinweis": ("" if ist_ordner else
                        "Das ist kein Verzeichnis." if gibt_es else
                        "Das Verzeichnis gibt es auf der Maschine nicht.")}


class MenschAktionIn(BaseModel):
    aktion: str
    when: str | None = None


@app.get("/api/erinnerungen/mensch")
async def erinnerungen_mensch(erledigte: bool = False) -> dict:
    """„Meine Erinnerungen" (Issue #70): was Agenten dem Menschen hinterlegt
    haben, über alle Mailboxen — dazu eigene Erinnerungen von Agenten, bei
    denen zum Termin niemand war."""
    liste = await asyncio.to_thread(erinnerungen.fuer_mensch, MAILBOXES, erledigte)
    return {"erinnerungen": liste,
            "faellig": sum(1 for e in liste if e["zustand"] == erinnerungen.M_FAELLIG),
            "push": erinnerungen.push_einstellung(load_settings())}


@app.post("/api/erinnerungen/mensch/{name}/{eid}")
async def erinnerung_mensch_aktion(name: str, eid: str, body: MenschAktionIn) -> dict:
    """erledigt | spaeter (1 h) | morgen | montag | wann (+when) — auch direkt
    aus der Push-Meldung. `stumm` bestellt den Push für diesen Agenten ab
    (die Erinnerung selbst bleibt fällig und steht weiter im Banner)."""
    _agent_base(name)
    if body.aktion == "stumm":
        einst = erinnerungen.push_einstellung(load_settings())
        einst["ohne"] = sorted({*(einst.get("ohne") or []), name})
        save_settings({"erinnerung_push": einst})
        return {"agent": name, "stumm": True}
    try:
        return await asyncio.to_thread(
            erinnerungen.mensch_aktion, MAILBOXES, name, eid, body.aktion, body.when)
    except erinnerungen.ErinnerungFehler as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/agents/{name}/archiv")
async def agent_archiv(name: str, ablage: str = "outbox", limit: int = 50) -> dict:
    """Monatsarchiv einer Mailbox (Issue #60): was die Pflege aus Outbox,
    inbox/.archive und .failed ausgelagert hat — plus der belegte Platz."""
    base = _agent_base(name)
    if not base.is_dir():
        raise HTTPException(404, f"keine Mailbox '{name}'")
    if ablage not in ("outbox", "inbox-archiv", "failed", "alle"):
        raise HTTPException(400, "ablage: outbox | inbox-archiv | failed | alle")

    def lesen() -> dict:
        box = Mailbox(MAILBOXES, name)
        eintraege = box.archiv_lesen(None if ablage == "alle" else ablage,
                                     max(1, min(int(limit), 500)))
        return {"agent": name, "eintraege": [_kuerze_eintrag(e) for e in eintraege],
                "speicher": box.speicher()}

    return await asyncio.to_thread(lesen)


@app.get("/api/agents/{name}/inbox")
async def agent_inbox(name: str, kind: str | None = None) -> dict:
    """Alle Eingänge eines Agenten (Tasks + Nachrichten + Rückfragen), normalisiert."""
    base = _agent_base(name)
    items = [normalize_envelope(e) for e in _read_jsons(base / "inbox")]
    if kind:
        items = [i for i in items if i["kind"] == kind]
    return {"agent": name, "inbox": items}


@app.post("/api/agents/{name}/inbox/read-all")
async def agent_inbox_read_all(name: str) -> dict:
    """Alles Erledigte auf einmal aus der Inbox ins Archiv (Issue #21).

    Gegenstück zum `mark_read` je Envelope: wer nur beauftragt und die
    Ergebnisse hier im Dashboard liest, müsste sonst jede einzelne Response
    von Hand quittieren. Offene Tasks und offene Rückfragen bleiben liegen.
    """
    _agent_base(name)
    # to_thread (Review P1-1): alle_gelesen nimmt den Mailbox-flock PRO
    # Envelope — hält ihn gerade der MCP-Prozess oder die Pflege, stünde
    # sonst der ganze Event-Loop (Terminals, SSE, jede API-Antwort).
    archiviert = await asyncio.to_thread(Mailbox(MAILBOXES, name).alle_gelesen)
    return {"agent": name, "archiviert": archiviert}


@app.post("/api/agents/{name}/inbox/{envelope_id}/read")
async def agent_envelope_read(name: str, envelope_id: str) -> dict:
    """Eine einzelne Nachricht ins Archiv legen (✕ an der Karte, Issue #33).

    Gegenstück zum `mark_read` der MCP-Seite: wer eine Nachricht im Panel
    gelesen hat, soll sie einzeln wegräumen können, ohne mit "alles gelesen"
    auch alles andere zu quittieren. Offene Tasks lassen sich so NICHT
    schließen (dafür /api/tasks/{agent}/{id}/close).
    """
    _agent_base(name)
    _geprüfte_id(envelope_id, "Envelope-ID")
    try:
        # to_thread (Review P1-1): blockierender Mailbox-flock gehört nicht
        # in den Event-Loop.
        moved = await asyncio.to_thread(
            Mailbox(MAILBOXES, name).mark_read, envelope_id)
    except ValueError as exc:  # offener Task
        raise HTTPException(400, str(exc)) from exc
    if not moved:
        raise HTTPException(404, f"Envelope '{envelope_id}' liegt nicht in der Inbox von '{name}'.")
    return {"archived": envelope_id, "agent": name}


@app.get("/api/questions")
async def open_questions(to: str | None = None) -> dict:
    """Offene Rückfragen (needs_confirm) über ALLE Agenten — fürs Dashboard-Banner.

    Am Dashboard sitzt ein MENSCH, und der ist der Orchestrator. Fragen, die
    zwei Agenten untereinander stellen, landen hier zwar auch (sie liegen in
    einer Mailbox und niemand sonst sieht sie), dürfen aber nicht wie eine
    Entscheidung aussehen, die er zu treffen hat — daher `fuer_mensch` je
    Frage und optional `?to=<agent>` als harter Filter (Issue #22).
    """
    out = []
    if MAILBOXES.exists():
        for agent_dir in sorted(MAILBOXES.iterdir()):
            if not agent_dir.is_dir():
                continue
            if to and agent_dir.name != to:
                continue
            for env in _read_jsons(agent_dir / "inbox"):
                if env.get("kind") == "question" and env.get("status") == "needs_confirm":
                    item = normalize_envelope(env)
                    item["agent"] = agent_dir.name  # in wessen Inbox die Frage liegt
                    item["fuer_mensch"] = agent_dir.name == ORCHESTRATOR
                    item["dringend"] = bool(env.get("dringend"))
                    out.append(item)
    return {"questions": out, "orchestrator": ORCHESTRATOR}


class AnswerIn(BaseModel):
    text: str


@app.post("/api/questions/{agent}/{qid}/answer")
async def answer_question(agent: str, qid: str, body: AnswerIn) -> dict:
    """Eine Rückfrage beantworten: Antwort an den Fragesteller, Frage erledigen.

    Dieselbe Primitive wie das MCP-Tool `answer` (mailbox.beantworte_frage) —
    sonst driften die beiden Wege auseinander (Frage bleibt offen bzw. liegt
    für immer in der Inbox).

    `answered_by="dashboard"` geht in den Antwort-Envelope: hier antwortet ein
    Mensch, unter Umständen anstelle des eigentlich gefragten Agenten — für
    den Fragesteller wäre das sonst nicht zu erkennen (Issue #22).
    """
    base = _agent_base(agent)
    _geprüfte_id(qid, "Rückfrage-ID")
    if not (base / "inbox" / f"{qid}.json").exists():
        raise HTTPException(404, "Rückfrage nicht gefunden.")
    try:
        # to_thread (Review P1-1): beantworte_frage nimmt Mailbox-flocks —
        # blockierend und prozessübergreifend, gehört nicht in den Event-Loop.
        ergebnis = await asyncio.to_thread(
            Mailbox(MAILBOXES, agent).beantworte_frage,
            qid, body.text, answered_by="dashboard",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "answered": qid,
        "to": ergebnis["to"],
        "wieder_angestossen": ergebnis["wieder_angestossen"],
    }


class CloseQuestionIn(BaseModel):
    grund: str = ""


@app.post("/api/questions/{agent}/{qid}/close")
async def close_question(agent: str, qid: str, body: CloseQuestionIn) -> dict:
    """Rückfrage ohne Antwort schließen — Gegenstück zum ✕ am Task (Issue #23).

    Eine Frage, die sich erledigt hat oder falsch adressiert war, hatte bisher
    keinen Ausgang außer einer Antwort — und mit ihr blieb der seit Issue #17
    geparkte Task für immer in .processing/ liegen. Hier wird die Frage
    archiviert und der wartende Task scheitert mit Klartext: über Issue #15
    landet er samt instruction in inbox/.failed/ und ist wiederanlauffähig.
    """
    base = _agent_base(agent)
    _geprüfte_id(qid, "Rückfrage-ID")
    if not (base / "inbox" / f"{qid}.json").exists():
        raise HTTPException(404, "Rückfrage nicht gefunden.")
    try:
        # to_thread (Review P1-1) + ValueError-Fang (Review P3: eine Frage mit
        # kaputtem sender wurde archiviert und antwortete danach mit 500).
        ergebnis = await asyncio.to_thread(
            Mailbox(MAILBOXES, agent).schliesse_frage, qid, body.grund)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "closed": qid,
        "to": ergebnis["to"],
        "gescheiterte_tasks": ergebnis["gescheiterte_tasks"],
    }


class CloseTaskIn(BaseModel):
    result: str = ""
    status: str = "done"


@app.post("/api/tasks/{agent}/{task_id}/close")
async def close_task(agent: str, task_id: str, body: CloseTaskIn) -> dict:
    """Hängengebliebenen Task von Hand abschließen (Knopf im Agenten-Panel).

    Für Tasks, deren Agent nicht (mehr) antwortet: schreibt eine Response in
    die Outbox und räumt den Task aus inbox/ bzw. .processing/ ab.
    """
    if body.status not in ("done", "error"):
        raise HTTPException(400, 'status muss "done" oder "error" sein.')
    base = _agent_base(agent)
    _geprüfte_id(task_id, "Task-ID")
    open_task = [base / "inbox" / f"{task_id}.json",
                 base / "inbox" / ".processing" / f"{task_id}.json"]
    if not any(p.exists() for p in open_task):
        raise HTTPException(404, f"Task '{task_id}' liegt nicht (mehr) bei '{agent}'.")
    # to_thread (Review P1-1): write_response läuft unter dem Mailbox-flock.
    await asyncio.to_thread(
        Mailbox(MAILBOXES, agent).write_response,
        task_id,
        body.result or "[von Hand im Dashboard geschlossen, ohne Ergebnis]",
        body.status,
        log="closed via dashboard",
    )
    return {"closed": task_id, "agent": agent, "status": body.status}


@app.post("/api/tasks/{agent}/{task_id}/requeue")
async def requeue_task(agent: str, task_id: str) -> dict:
    """Beanspruchten Task von Hand zurück in die Inbox reihen (Issue #69,
    Knopf „↩" im Agenten-Panel) — für Ansprüche, deren Bearbeiter es nicht
    mehr gibt. Geparkte Tasks (Rückfrage offen) bleiben, wo sie sind."""
    _agent_base(agent)
    _geprüfte_id(task_id, "Task-ID")
    ok = await asyncio.to_thread(Mailbox(MAILBOXES, agent).zurueck_von_hand, task_id)
    if not ok:
        raise HTTPException(
            404, f"Task '{task_id}' ist bei '{agent}' nicht (mehr) beansprucht "
                 f"oder wartet auf eine Rückfrage.")
    return {"requeued": task_id, "agent": agent}


# --- Chat ------------------------------------------------------------------

@app.post("/api/chat", response_model=ChatOut)
async def chat(body: ChatIn) -> ChatOut:
    if await _chat_art(body) == "leitstand":
        session_id = body.session_id or uuid.uuid4().hex
        gemerkt = await asyncio.to_thread(chat_store.einstellung, body.session_id)
        modell = gemerkt["model"] if body.model is None else body.model
        stufe = gemerkt["reasoning"] if body.reasoning is None else body.reasoning
        async with _lock_for(session_id):
            messages = await asyncio.to_thread(chat_store.load, session_id)
            messages.append({"role": "user", "content": body.message})
            try:
                erg = await _leitstand_turn(session_id, messages, body, modell or "", stufe or "")
            except leitstand.LeitstandFehler as exc:
                raise HTTPException(502, f"Leitstand: {exc}") from exc
        return ChatOut(session_id=session_id, reply=erg["text"], tool_calls=erg["tool_calls"],
                       modell=erg["modell"], stufe=erg["reasoning"])
    # Env-Default + Live-Override aus den Settings (Modellwahl im Dashboard),
    # darüber die Wahl dieser Unterhaltung (Issue #80).
    cfg, wahl_modell, wahl_stufe = await _chat_cfg(body.session_id, body.model, body.reasoning)
    if llm.needs_api_key(cfg) and not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(
            503, "ANTHROPIC_API_KEY fehlt — oder ORCH_PROVIDER=ollama setzen."
        )
    session_id = body.session_id or uuid.uuid4().hex
    async with _lock_for(session_id):
        # SQLite-I/O nicht im Event-Loop (Review P2)
        messages = await asyncio.to_thread(chat_store.load, session_id)
        messages.append({"role": "user", "content": await _chat_text(body)})
        try:
            async with mcp_session() as (session, tools):
                result = await run_turn(session, tools, messages, cfg)
        except Exception as exc:  # noqa: BLE001
            # History trotzdem sichern: bis hierher ausgeführte Tool-Calls
            # (send_task!) sind echte Seiteneffekte. Würfe man die Runde weg,
            # wüsste der Orchestrator beim nächsten Turn nichts davon und
            # verschickte womöglich alles ein zweites Mal.
            await asyncio.to_thread(
                chat_store.save, session_id, llm.repariere_history(messages)
            )
            await asyncio.to_thread(chat_store.setze_einstellung, session_id, wahl_modell, wahl_stufe)
            # fehler_kern: die MCP-Session verpackt den eigentlichen Fehler
            raise HTTPException(502, f"Orchestrator-Fehler: {llm.fehler_kern(exc)}") from exc
        await asyncio.to_thread(chat_store.save, session_id, messages)
        await asyncio.to_thread(chat_store.setze_einstellung, session_id, wahl_modell, wahl_stufe)
    return ChatOut(session_id=session_id, reply=result["text"], tool_calls=result["tool_calls"],
                   modell=result.get("modell") or "", stufe=result.get("reasoning") or "",
                   stufe_ignoriert=bool(result.get("reasoning_ignoriert")))


@app.get("/api/chat/sessions")
async def chat_sessions() -> dict:
    return {"sessions": await asyncio.to_thread(chat_store.list_sessions)}


@app.get("/api/chat/einstellung")
async def chat_einstellung(session_id: str | None = None, model: str | None = None,
                           art: str | None = None) -> dict:
    """Alles für den Knopf im Chat-Kopf (Issue #80): Modelle des Providers,
    der Standard, was an der Unterhaltung gemerkt ist — und welche Stufen das
    wirksame Modell annimmt. `model` fragt die Stufen eines anderen Modells
    ab (beim Umschalten im Dialog), ohne etwas zu speichern.
    Steht VOR /api/chat/{session_id}, sonst hielte FastAPI „einstellung" für
    eine Unterhaltung."""
    ls = await asyncio.to_thread(leitstand.einstellung)
    stand = await asyncio.to_thread(chat_store.leitstand_stand, session_id)
    art_jetzt = (art if art is not None else ("leitstand" if ls["an"] else "")) if stand["neu"] else stand["art"]
    leit = {"an": ls["an"], "maschine": ls["maschine"], "workdir": ls["workdir"]}
    if art_jetzt == "leitstand":
        gemerkt = await asyncio.to_thread(chat_store.einstellung, session_id)
        return {"art": "leitstand", "art_fest": not stand["neu"], "leitstand": leit,
                "provider": "claude-code", "standard_modell": "", "modelle": leitstand.MODELLE,
                "model": gemerkt["model"], "reasoning": gemerkt["reasoning"],
                "wirksam": model or gemerkt["model"], "stufen": leitstand.STUFEN,
                "stufen_bekannt": True}
    _pruefe_chat_wahl(model, None)
    cfg = llm.apply_settings(llm.provider_from_env(), load_settings())
    gemerkt = await asyncio.to_thread(chat_store.einstellung, session_id)
    wirksam = model or gemerkt["model"] or cfg.get("model", "")
    modelle, faehig = await asyncio.gather(
        asyncio.to_thread(llm.list_models, cfg),
        asyncio.to_thread(llm.modell_faehigkeiten, cfg, wirksam))
    return {
        "art": "", "art_fest": not stand["neu"], "leitstand": leit,
        "provider": cfg["provider"],
        "standard_modell": cfg.get("model", ""),
        "modelle": modelle,
        "model": gemerkt["model"],
        "reasoning": gemerkt["reasoning"],
        "wirksam": wirksam,
        "stufen": llm.reasoning_optionen(cfg, faehig),
        # None = der Provider hat nichts verraten (Stufen ohne Gewähr)
        "stufen_bekannt": faehig is not None,
    }


class ChatEinstellungIn(BaseModel):
    model: str | None = None
    reasoning: str | None = None


@app.put("/api/chat/{session_id}/einstellung")
async def chat_einstellung_setzen(session_id: str, body: ChatEinstellungIn) -> dict:
    """Wahl an einer bestehenden Unterhaltung merken (None = lassen, "" =
    Standard). Eine noch nicht begonnene Unterhaltung wird NICHT angelegt —
    ihre Wahl schickt der Chat mit der ersten Nachricht."""
    _pruefe_chat_wahl(body.model, body.reasoning)
    gibt = await asyncio.to_thread(chat_store.setze_einstellung, session_id, body.model, body.reasoning)
    return {"gespeichert": gibt, **(await asyncio.to_thread(chat_store.einstellung, session_id))}


@app.get("/api/chat/{session_id}")
async def chat_history(session_id: str) -> dict:
    return {
        "session_id": session_id,
        "messages": await asyncio.to_thread(chat_store.display_messages, session_id),
        "einstellung": {**(await asyncio.to_thread(chat_store.einstellung, session_id)),
                        "art": (await asyncio.to_thread(chat_store.leitstand_stand, session_id))["art"]},
    }


@app.delete("/api/chat/{session_id}")
async def chat_delete(session_id: str) -> dict:
    return {"deleted": await asyncio.to_thread(chat_store.delete_session, session_id)}


# --- Chat-Streaming (F3) ----------------------------------------------------
# Laufende Streams: stream_id -> Abbruch-Flag. Der Abbrechen-Knopf setzt es;
# es greift VOR dem nächsten Tool-Call (ein laufender LLM-Call läuft durch).
_stream_abbruch: dict[str, bool] = {}
# create_task-Referenzen halten: asyncio hält laufende Tasks nur schwach —
# ohne das Set könnte der GC einen laufenden Chat-Turn einsammeln.
_chat_tasks: set[asyncio.Task] = set()

_SSE_HEADERS = {
    # nginx puffert /api/ (kein proxy_buffering off dort) — dieser Header
    # schaltet das je Antwort ab, sonst käme der Strom erst am Ende an.
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


@app.post("/api/chat/stream")
async def chat_stream(body: ChatIn) -> StreamingResponse:
    """Wie /api/chat, aber als SSE-Strom: start → tool… → done/aborted/error.

    Der Blackbox-POST zeigte bei bis zu 25 Tool-Runden minutenlang nur
    „denkt…" — hier sieht das Frontend jeden Tool-Call live und kann
    abbrechen. Verliert der Client die Verbindung (Handy gesperrt), läuft der
    Turn serverseitig weiter und speichert — die Antwort steht dann wie beim
    alten Endpunkt im gespeicherten Verlauf.
    """
    art = await _chat_art(body)
    if art == "leitstand":
        gemerkt = await asyncio.to_thread(chat_store.einstellung, body.session_id)
        wahl_modell = (gemerkt["model"] if body.model is None else body.model) or ""
        wahl_stufe = (gemerkt["reasoning"] if body.reasoning is None else body.reasoning) or ""
    else:
        cfg, wahl_modell, wahl_stufe = await _chat_cfg(body.session_id, body.model, body.reasoning)
        if llm.needs_api_key(cfg) and not os.environ.get("ANTHROPIC_API_KEY"):
            raise HTTPException(
                503, "ANTHROPIC_API_KEY fehlt — oder ORCH_PROVIDER=ollama setzen."
            )
    session_id = body.session_id or uuid.uuid4().hex
    stream_id = uuid.uuid4().hex

    async def merke_wahl() -> None:
        await asyncio.to_thread(chat_store.setze_einstellung, session_id, wahl_modell, wahl_stufe)
    _stream_abbruch[stream_id] = False
    queue: asyncio.Queue = asyncio.Queue()

    async def lauf() -> None:
        try:
            async with _lock_for(session_id):
                messages = await asyncio.to_thread(chat_store.load, session_id)
                if art == "leitstand":
                    messages.append({"role": "user", "content": body.message})
                    try:
                        erg = await _leitstand_turn(
                            session_id, messages, body, wahl_modell, wahl_stufe,
                            on_tool=lambda name: queue.put({"type": "tool", "name": name}),
                            ist_abgebrochen=lambda: _stream_abbruch.get(stream_id, False),
                            lauf_id=stream_id)
                    except leitstand.LeitstandFehler as exc:
                        await queue.put({"type": "error", "detail": f"Leitstand: {exc}",
                                         "session_id": session_id})
                        return
                    if erg["abgebrochen"]:
                        await queue.put({"type": "aborted", "session_id": session_id})
                        return
                    await queue.put({
                        "type": "done", "session_id": session_id, "reply": erg["text"],
                        "tool_calls": erg["tool_calls"], "modell": erg["modell"],
                        "stufe": erg["reasoning"], "stufe_ignoriert": False,
                        "leitstand": True, "maschine": erg["maschine"],
                        "kosten": erg["kosten"], "sitzung": erg["sitzung"]})
                    return
                messages.append({"role": "user", "content": await _chat_text(body)})
                try:
                    async with mcp_session() as (session, tools):
                        result = await run_turn(
                            session, tools, messages, cfg,
                            on_tool=lambda name: queue.put({"type": "tool", "name": name}),
                            ist_abgebrochen=lambda: _stream_abbruch.get(stream_id, False),
                        )
                except Exception as exc:  # noqa: BLE001 — wie /api/chat: Stand sichern
                    # Bis hierher ausgeführte Tools sind echte Seiteneffekte —
                    # History reparieren und sichern statt wegwerfen.
                    await asyncio.to_thread(
                        chat_store.save, session_id, llm.repariere_history(messages)
                    )
                    await merke_wahl()
                    # Die MCP-Session verpackt, was in ihr geworfen wird, in
                    # eine ExceptionGroup — erst der Kern sagt, ob der Mensch
                    # abgebrochen hat oder der Provider gescheitert ist.
                    kern = llm.fehler_kern(exc)
                    if isinstance(kern, llm.TurnAbbruch):
                        await queue.put({"type": "aborted", "session_id": session_id})
                    else:
                        await queue.put(
                            {"type": "error", "detail": f"Orchestrator-Fehler: {kern}",
                             "session_id": session_id}
                        )
                    return
                await asyncio.to_thread(chat_store.save, session_id, messages)
                await merke_wahl()
                await queue.put(
                    {
                        "type": "done",
                        "session_id": session_id,
                        "reply": result["text"],
                        "tool_calls": result["tool_calls"],
                        "modell": result.get("modell") or "",
                        "stufe": result.get("reasoning") or "",
                        "stufe_ignoriert": bool(result.get("reasoning_ignoriert")),
                    }
                )
        except BaseException as exc:
            # Bug-Hunt M9: ein Fehler VOR dem inneren try (chat_store.load bei
            # gesperrter DB, Abbruch beim Herunterfahren) ließ den Browser ewig
            # „denkt…“ zeigen — gen() bekam nie ein Schluss-Ereignis. Kam schon
            # eines, liest diese zweite Meldung niemand mehr: unschädlich.
            queue.put_nowait({"type": "error", "session_id": session_id,
                              "detail": "Orchestrator-Fehler: "
                                        + (str(llm.fehler_kern(exc)) or type(exc).__name__)})
            raise
        finally:
            _stream_abbruch.pop(stream_id, None)

    task = asyncio.create_task(lauf())
    _chat_tasks.add(task)
    task.add_done_callback(_chat_tasks.discard)

    async def gen():
        start = {"type": "start", "stream_id": stream_id, "session_id": session_id}
        yield f"data: {json.dumps(start)}\n\n"
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=20)
            except asyncio.TimeoutError:
                yield ": ping\n\n"  # hält nginx' 60-s-Read-Timeout fern
                continue
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            if item["type"] in ("done", "aborted", "error"):
                return

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


@app.post("/api/chat/stream/{stream_id}/cancel")
async def chat_stream_cancel(stream_id: str) -> dict:
    """Laufenden Stream-Turn anhalten — greift vor dem nächsten Tool-Call."""
    bekannt = stream_id in _stream_abbruch
    if bekannt:
        _stream_abbruch[stream_id] = True
    return {"ok": True, "known": bekannt}


# --- Dateibaum -------------------------------------------------------------

@app.get("/api/files")
async def files(path: str = "") -> dict:
    try:
        return list_dir(path)
    except FilesError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/files/suche")
async def files_suche(request: Request, path: str = "", q: str = "",
                      inhalt: bool = False) -> dict:
    """Rekursive Suche im Workspace (Issue #45): Namen oder — mit inhalt=1 —
    Textinhalt; Treffer- und Zeitdeckel liegen in app.files."""
    try:
        return await _bis_browser_weg(request, asyncio.to_thread(ws_files.suche, path, q, inhalt))
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc


async def _bis_browser_weg(request: Request, aufgabe):
    """Eine längere Suche laufen lassen, aber abbrechen, sobald der Browser die
    Anfrage aufgibt (AbortController) — sonst liefe find/grep auf der Maschine
    bis zum Zeitdeckel weiter, obwohl niemand mehr auf das Ergebnis wartet."""
    task = asyncio.ensure_future(aufgabe)
    try:
        while True:
            fertig, _ = await asyncio.wait({task}, timeout=0.5)
            if fertig:
                return task.result()
            if await request.is_disconnected():
                task.cancel()
                raise HTTPException(499, "Suche abgebrochen")
    except asyncio.CancelledError:
        task.cancel()
        raise


@app.get("/api/files/content")
async def file_content(path: str) -> dict:
    try:
        return read_file(path)
    except FilesError as exc:
        raise HTTPException(404, str(exc)) from exc


class FileWriteIn(BaseModel):
    path: str
    content: str
    # Kodierung aus dem Lese-Ergebnis (utf-8/utf-8-sig/utf-16/cp1252) —
    # so bleibt eine Windows-Datei beim Speichern eine Windows-Datei.
    encoding: str = "utf-8"
    neu: bool = False   # Datei-Panel „Neue Datei": vorhandene nie überschreiben


def _attachment(filename: str) -> dict[str, str]:
    return {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
    }


# Inline-Auslieferung für Vorschau und Wiedergabe im Dashboard (Issues #25/#26).
# Ohne sie führt jeder Blick auf ein Screenshot, PDF oder eine Sprachnotiz über
# den Download-Ordner und eine fremde App — auf dem Handy so umständlich, dass
# man es lässt.
#
# Skriptfähige Formate werden dabei eingesperrt: Eine SVG- oder HTML-Datei darf
# ein Agent jederzeit ins Projekt legen, und inline im Origin des Dashboards
# ausgeliefert liefe ihr Skript mit den Rechten der angemeldeten Sitzung. Die
# CSP `sandbox` (ohne allow-scripts) unterbindet das. Bilder, PDF und Audio
# bekommen sie NICHT: Chromes PDF-Betrachter braucht Skripte und bliebe sonst
# leer.
SKRIPTFAEHIG = {
    "image/svg+xml",
    "text/html",
    "application/xhtml+xml",
    "text/xml",
    "application/xml",
}


def _medientyp(filename: str) -> str:
    typ, _ = mimetypes.guess_type(filename)
    return typ or "application/octet-stream"


def _inline(filename: str, medientyp: str) -> dict[str, str]:
    kopf = {
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}"
    }
    if medientyp in SKRIPTFAEHIG:
        kopf["Content-Security-Policy"] = "sandbox"
    return kopf


@app.put("/api/files/content")
async def file_write(body: FileWriteIn) -> dict:
    try:
        return write_file(body.path, body.content, body.encoding, neu=body.neu)
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/files/download")
async def file_download(path: str) -> FileResponse:
    try:
        p = file_path(path)
    except FilesError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(p, filename=p.name, headers=_attachment(p.name))


@app.get("/api/files/download-ordner")
async def file_download_ordner(path: str = "") -> StreamingResponse:
    """Ordner als ZIP, gestreamt (app/zipstrom.py) — gesperrte Bereiche und
    Symlinks bleiben draußen."""
    from app import files as ws
    from app import zipstrom

    try:
        base = ws._safe(path)
    except FilesError as exc:
        raise HTTPException(404, str(exc)) from exc
    if not base.is_dir():
        raise HTTPException(404, f"kein Verzeichnis: {path}")
    name = zipstrom.zip_name(path)
    eintraege = zipstrom.workspace_eintraege(base, ws.GESPERRT, ws.WORKSPACE)
    return StreamingResponse(
        zipstrom.zip_strom(eintraege), media_type="application/zip", headers=_attachment(name)
    )


@app.get("/api/files/raw")
async def file_raw(path: str) -> FileResponse:
    """Wie /download, aber zum Anzeigen im Dashboard statt zum Speichern.

    Der Medientyp MUSS stimmen: nginx setzt `X-Content-Type-Options: nosniff`,
    ein `application/octet-stream` ergäbe also eine leere Fläche bzw. einen
    stummen Player. FileResponse bringt Range-Requests mit — ohne die kann
    Safari Audio weder abspielen noch spulen.
    """
    try:
        p = file_path(path)
    except FilesError as exc:
        raise HTTPException(404, str(exc)) from exc
    typ = _medientyp(p.name)
    return FileResponse(p, media_type=typ, headers=_inline(p.name, typ))


# --- Upload (Issue #48, app/upload.py) ---------------------------------------
# Zwei Formen auf derselben Route: der Rumpf IST die Datei (`?name=`, so lädt
# das Frontend — je Datei eine Anfrage, gestreamt, mit Fortschritt), oder
# multipart mit Feld `files` (alter Weg, bleibt für fremde Aufrufer).

@app.get("/api/upload/grenze")
async def upload_grenze() -> dict:
    """Grenze je Datei in MB (0 = unbegrenzt) — das Frontend prüft vor dem Senden."""
    return {"max_mb": upload.MAX_MB}


async def _upload_quellen(request: Request, name: str | None):
    """Liefert (dateiname, leser)-Paare für beide Upload-Formen."""
    try:
        upload.pruefe_laenge(request.headers.get("content-length"))
    except upload.UploadZuGross as exc:
        raise HTTPException(413, str(exc)) from exc
    if request.headers.get("content-type", "").lower().startswith("multipart/"):
        form = await request.form()
        dateien = [v for v in form.getlist("files") if hasattr(v, "filename")]
        if not dateien:
            raise HTTPException(400, "keine Dateien im Upload")
        return [(f.filename, f) for f in dateien]
    if not name:
        raise HTTPException(400, "Dateiname fehlt (?name=)")
    return [(name, upload.KoerperLeser(request.stream()))]


@app.post("/api/files/upload")
async def file_upload(request: Request, path: str = "", name: str | None = None,
                      relpath: str | None = None, vorhanden: str | None = None) -> dict:
    # relpath/vorhanden: Ordner-Upload (#84) — Unterordner anlegen; mit
    # vorhanden=behalten wird eine existierende Datei übersprungen statt ersetzt.
    try:
        modus = upload.pruefe_vorhanden(vorhanden)
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc
    saved, uebersprungen = [], []
    for dateiname, leser in await _upload_quellen(request, name or (relpath and posixpath.basename(relpath))):
        try:
            saved.append(await upload.schreibe_lokal(path, dateiname, leser, relpath, modus))
        except upload.UploadZuGross as exc:
            raise HTTPException(413, str(exc)) from exc
        except ws_files.SchonDa as exc:
            uebersprungen.append(str(exc))
        except FilesError as exc:
            raise HTTPException(400, str(exc)) from exc
    return {"saved": saved, "uebersprungen": uebersprungen}


class VorhandenIn(BaseModel):
    path: str = ""
    namen: list[str]


@app.post("/api/files/vorhanden")
async def file_vorhanden(body: VorhandenIn) -> dict:
    """Welche relativen Pfade unter `path` es schon gibt (Ordner-Upload, #84)."""
    try:
        return {"vorhanden": await asyncio.to_thread(ws_files.vorhanden, body.path, body.namen)}
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc


class MkdirIn(BaseModel):
    path: str


class RenameIn(BaseModel):
    path: str
    new_path: str


@app.post("/api/files/mkdir")
async def file_mkdir(body: MkdirIn) -> dict:
    try:
        return ws_files.make_dir(body.path)
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/files/rename")
async def file_rename(body: RenameIn) -> dict:
    try:
        return ws_files.rename(body.path, body.new_path)
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/files")
async def file_delete(path: str) -> dict:
    try:
        return ws_files.delete(path)
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Dateien auf den Agenten-PCs (SFTP) -------------------------------------

@app.get("/api/remote/{name}/files")
async def remote_list(request: Request, name: str, path: str = "") -> dict:
    await _gast_pfad(request, name, path)
    try:
        return await remote_files.list_dir(name, path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/remote/{name}/suche")
async def remote_suche(request: Request, name: str, path: str = "", q: str = "",
                       inhalt: bool = False) -> dict:
    """Rekursive Suche auf der Maschine (find/grep über SSH, Issue #45)."""
    await _gast_pfad(request, name, path)
    try:
        return await _bis_browser_weg(request, remote_files.suche(name, path, q, inhalt))
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/remote/{name}/file")
async def remote_read(request: Request, name: str, path: str) -> dict:
    await _gast_pfad(request, name, path)
    try:
        return await remote_files.read_file(name, path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.put("/api/remote/{name}/file")
async def remote_write(request: Request, name: str, body: FileWriteIn) -> dict:
    await _gast_pfad(request, name, body.path)
    try:
        return await remote_files.write_file(name, body.path, body.content, body.encoding,
                                             neu=body.neu)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


async def _remote_strom(name: str, path: str):
    """Ersten Chunk VOR dem Response-Start holen (Review P2): scheitert der
    SSH-Weg erst beim Streamen, gäbe es sonst ein 200 mit leerem Body — der
    Browser zeigte eine 0-Byte-Datei, und der Fehler war weg."""
    quelle = remote_files.stream_file(name, path)
    try:
        erster = await quelle.__anext__()
    except StopAsyncIteration:
        erster = None  # leere Datei: legitim

    async def strom():
        if erster is not None:
            yield erster
            async for teil in quelle:
                yield teil

    return strom()


@app.get("/api/remote/{name}/download")
async def remote_download(request: Request, name: str, path: str) -> StreamingResponse:
    import posixpath

    await _gast_pfad(request, name, path)
    filename = posixpath.basename(path) or "download"
    try:
        strom = await _remote_strom(name, path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc
    return StreamingResponse(
        strom,
        media_type="application/octet-stream",
        headers=_attachment(filename),
    )


@app.get("/api/remote/{name}/download-ordner")
async def remote_download_ordner(request: Request, name: str, path: str) -> StreamingResponse:
    """Ordner einer Maschine als ZIP, gestreamt über SFTP (app/zipstrom.py).
    Die SFTP-Sitzung bleibt in Gebrauch, solange der Strom läuft."""
    from app import zipstrom

    await _gast_pfad(request, name, path)
    # Erst prüfen, dann streamen: ein Fehler davor ist noch ein echter
    # HTTP-Status statt eines abgebrochenen Downloads.
    try:
        async with remote_files.sftp_client(name) as sftp:
            base = str(await sftp.realpath(path or "."))
            ist_ordner = stat.S_ISDIR((await sftp.stat(base)).permissions or 0)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(404, f"nicht lesbar: {path} ({exc})") from exc
    if not ist_ordner:
        raise HTTPException(404, f"kein Verzeichnis: {path}")

    async def strom():
        async with remote_files.sftp_client(name) as sftp:
            async for teil in zipstrom.zip_strom(zipstrom.sftp_eintraege(sftp, base)):
                yield teil

    return StreamingResponse(
        strom(), media_type="application/zip", headers=_attachment(zipstrom.zip_name(base))
    )


@app.get("/api/remote/{name}/raw")
async def remote_raw(request: Request, name: str, path: str) -> StreamingResponse:
    """Inline-Fassung für entfernte Quellen.

    Einschränkung gegenüber dem lokalen Weg: Ein Stream kann keine
    Range-Requests beantworten. Bilder und PDFs sind davon unberührt, Audio
    spielt von vorn, lässt sich aber nicht spulen — und Safari verweigert die
    Wiedergabe womöglich ganz.
    """
    import posixpath

    await _gast_pfad(request, name, path)
    filename = posixpath.basename(path) or "download"
    typ = _medientyp(filename)
    try:
        strom = await _remote_strom(name, path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc
    return StreamingResponse(
        strom,
        media_type=typ,
        headers=_inline(filename, typ),
    )


@app.post("/api/remote/{name}/mkdir")
async def remote_mkdir(request: Request, name: str, body: MkdirIn) -> dict:
    await _gast_pfad(request, name, body.path)
    try:
        return await remote_files.make_dir(name, body.path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/remote/{name}/rename")
async def remote_rename(request: Request, name: str, body: RenameIn) -> dict:
    await _gast_pfad(request, name, body.path, body.new_path, wurzel_ok=False)
    try:
        return await remote_files.rename(name, body.path, body.new_path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.delete("/api/remote/{name}/files")
async def remote_delete(request: Request, name: str, path: str) -> dict:
    await _gast_pfad(request, name, path, wurzel_ok=False)
    try:
        return await remote_files.delete(name, path)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/remote/{name}/upload")
async def remote_upload(request: Request, name: str, path: str,
                        datei: str | None = None, relpath: str | None = None,
                        vorhanden: str | None = None) -> dict:
    # `name` ist hier die Maschine — der Dateiname des Roh-Uploads heißt
    # deshalb `datei` (bei /api/files/upload: `name`). relpath/vorhanden wie
    # bei /api/files/upload (#84).
    await _gast_pfad(request, name, path)
    try:
        modus = upload.pruefe_vorhanden(vorhanden)
    except FilesError as exc:
        raise HTTPException(400, str(exc)) from exc
    saved, uebersprungen = [], []
    for dateiname, leser in await _upload_quellen(request, datei or (relpath and posixpath.basename(relpath))):
        try:
            saved.append(await remote_files.upload_file(name, path, dateiname, leser,
                                                        relpath, modus))
        except ws_files.SchonDa as exc:
            uebersprungen.append(str(exc))
        except RemoteFilesError as exc:
            if getattr(leser, "zu_gross", False):
                raise HTTPException(413, str(upload.UploadZuGross())) from exc
            raise HTTPException(502, str(exc)) from exc
    return {"saved": saved, "uebersprungen": uebersprungen}


@app.post("/api/remote/{name}/vorhanden")
async def remote_vorhanden(request: Request, name: str, body: VorhandenIn) -> dict:
    await _gast_pfad(request, name, body.path)
    try:
        return {"vorhanden": await remote_files.vorhanden(name, body.path, body.namen)}
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/remote/{name}/eingang-ordner")
async def remote_eingang_ordner(name: str, ordner: str) -> dict:
    """Ordner aus dem Terminal (#84): freien Ordner im Eingang anlegen; die
    Dateien folgen über /api/remote/{name}/upload mit path=<path> und relpath."""
    try:
        return await remote_files.eingang_ordner(name, ordner)
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/remote/{name}/eingang")
async def remote_eingang(request: Request, name: str, datei: str | None = None) -> dict:
    """Upload aus dem Terminal (Issue #53) in den Eingangsordner der Maschine;
    liefert die absoluten Pfade für die Terminal-Eingabe."""
    # `name` ist hier die Maschine — der Dateiname des Roh-Uploads heißt
    # deshalb `datei` (bei /api/files/upload: `name`).
    saved = []
    for dateiname, leser in await _upload_quellen(request, datei):
        try:
            saved.append(await remote_files.eingang_upload(name, dateiname, leser))
        except RemoteFilesError as exc:
            if getattr(leser, "zu_gross", False):
                raise HTTPException(413, str(upload.UploadZuGross())) from exc
            raise HTTPException(502, str(exc)) from exc
    return {"saved": saved}


# --- Container-Fenster (app/container.py, Issue #49) -----------------------
# Nur lesend; Shell im Container läuft über /ws/ssh mit sid "c:<quelle>:<ziel>".

class ContainerSchalterIn(BaseModel):
    docker: bool | None = None
    proxmox: bool | None = None


def _container_http(exc: container.ContainerFehler) -> HTTPException:
    return HTTPException(exc.status, str(exc))


@app.get("/api/container")
async def container_schalter_liste() -> dict:
    return {"schalter": await asyncio.to_thread(container.schalter)}


@app.put("/api/container/{name}/schalter")
async def container_schalter_setzen(name: str, body: ContainerSchalterIn) -> dict:
    if not any(a.get("name") == name for a in load_agents_full()):
        raise HTTPException(404, f"Keine Verbindung '{name}'")
    eintrag = await asyncio.to_thread(container.setze_schalter, name, body.docker, body.proxmox)
    return {"name": name, **eintrag}


@app.get("/api/container/{name}")
async def container_liste(name: str) -> dict:
    try:
        return await container.liste(name)
    except container.ContainerFehler as exc:
        raise _container_http(exc) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/container/{name}/{quelle}/{ziel}/dateien")
async def container_dateien(name: str, quelle: str, ziel: str, pfad: str = "/") -> dict:
    try:
        return await container.dateien(name, quelle, ziel, pfad)
    except container.ContainerFehler as exc:
        raise _container_http(exc) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/container/{name}/{quelle}/{ziel}/lesen")
async def container_lesen(name: str, quelle: str, ziel: str, pfad: str) -> dict:
    try:
        return await container.lesen(name, quelle, ziel, pfad)
    except container.ContainerFehler as exc:
        raise _container_http(exc) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/container/{name}/{quelle}/{ziel}/download")
async def container_download(name: str, quelle: str, ziel: str, pfad: str) -> StreamingResponse:
    import posixpath

    quelle_strom = container.herunterladen(name, quelle, ziel, pfad)
    # Ersten Block VOR dem Response-Start holen (wie _remote_strom): scheitert
    # schon der, gibt es einen Fehlerstatus statt einer leeren Datei.
    try:
        try:
            erster = await quelle_strom.__anext__()
        except StopAsyncIteration:
            erster = None
    except container.ContainerFehler as exc:
        raise _container_http(exc) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc

    async def strom():
        if erster is not None:
            yield erster
            async for teil in quelle_strom:
                yield teil

    return StreamingResponse(
        strom(),
        media_type="application/octet-stream",
        headers=_attachment(posixpath.basename(pfad) or "download"),
    )


@app.get("/api/container/{name}/{quelle}/{ziel}/logs")
async def container_logs(name: str, quelle: str, ziel: str, zeilen: int = 200) -> dict:
    try:
        return await container.logs(name, quelle, ziel, zeilen)
    except container.ContainerFehler as exc:
        raise _container_http(exc) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


# --- Austausch-Ordner je Maschine (app/austausch.py) ------------------------

class AustauschOrdnerIn(BaseModel):
    ordner: str = ""


class AustauschSendenIn(BaseModel):
    von: str
    an: str
    pfade: list[str]
    nachricht: str | None = None


@app.get("/api/austausch")
async def austausch_liste() -> dict:
    """Je Maschine: geht Austausch (SSH), ist er an, wo liegt der Ordner."""
    maschinen = await asyncio.to_thread(austausch.uebersicht)
    return {
        "maschinen": maschinen,
        "max_mb": austausch.MAX_MB,
        "standard_ordner": austausch.STANDARD_ORDNER,
    }


@app.post("/api/austausch/senden")
async def austausch_senden(body: AustauschSendenIn) -> dict:
    """Dateien von Maschine `von` in den Austausch-Ordner von `an` legen.

    Läuft über die gecachten SFTP-Verbindungen des Datei-Panels. Am Dashboard
    sitzt der Mensch — als Absender der Benachrichtigung steht deshalb der
    Orchestrator, die Herkunfts-Maschine nennt der Text.
    """
    try:
        ergebnis = await austausch.uebergib(
            body.von,
            body.pfade,
            body.an,
            melder=ORCHESTRATOR,
            nachricht=body.nachricht,
            verbinde=remote_files.sftp_client,
        )
    except AustauschError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc
    if not ergebnis["zugestellt"]:
        # Fürs Modell ist der Fehler ein Rückgabewert, fürs Panel ein Status:
        # ein 200 mit leerer Zustellung sähe dort wie ein Erfolg aus.
        raise HTTPException(400, ergebnis.get("error") or "keine Datei zugestellt")
    return ergebnis


@app.put("/api/austausch/{name}")
async def austausch_einschalten(name: str, body: AustauschOrdnerIn) -> dict:
    """Ordner auf der Maschine anlegen (SFTP) und den Empfang einschalten."""
    try:
        return await austausch.richte_ein(name, body.ordner, remote_files.sftp_client)
    except AustauschError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RemoteFilesError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.delete("/api/austausch/{name}")
async def austausch_ausschalten(name: str) -> dict:
    """Nur der Schalter — Ordner und Dateien bleiben auf der Maschine."""
    try:
        return await asyncio.to_thread(austausch.schalte_aus, name)
    except AustauschError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Verbindungen / Settings ----------------------------------------------

@app.get("/api/connections")
async def connections() -> dict:
    return {"connections": load_connections()}


_CONN_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


class ConnectionIn(BaseModel):
    name: str
    host: str
    port: int = 22
    user: str
    private_key: str | None = None  # leer = Server erzeugt neues ed25519-Paar
    # Issue #79: der Assistent verlangt die bewusste Bestätigung des Host-Keys
    hostkey_bestaetigen: bool = False


def _setup_command(public_key: str) -> str:
    return (
        "mkdir -p ~/.ssh && chmod 700 ~/.ssh && "
        f"echo '{public_key}' >> ~/.ssh/authorized_keys && "
        "chmod 600 ~/.ssh/authorized_keys"
    )


@app.post("/api/connections")
async def connection_create(body: ConnectionIn) -> dict:
    """Neue SSH-Verbindung anlegen (agents_ui.yaml + Key unter /workspace/keys)."""
    import asyncssh

    if not _CONN_NAME_RE.match(body.name):
        raise HTTPException(400, "Name: nur Buchstaben/Zahlen/_/-, max. 32 Zeichen")
    # vor dem Schlüssel-Erzeugen: eine kaputte agents_ui.yaml lehnt das
    # Speichern ohnehin ab (M22) — dann auch keine verwaisten Schlüssel
    _config._yaml_agents(_config.AGENTS_UI_YAML, streng=True)
    if any(a.get("name") == body.name for a in load_agents_full()):
        raise HTTPException(400, f"Verbindung '{body.name}' existiert schon")
    if body.private_key:
        try:
            key = asyncssh.import_private_key(body.private_key)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"privater Schlüssel nicht lesbar: {exc}") from exc
    else:
        key = asyncssh.generate_private_key(
            "ssh-ed25519", comment=f"agent-dashboard:{body.name}"
        )

    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    key_path = KEYS_DIR / f"{body.name}_key"
    key_path.write_bytes(key.export_private_key())
    key_path.chmod(0o600)
    public_key = key.export_public_key().decode().strip()
    (KEYS_DIR / f"{body.name}_key.pub").write_text(public_key + "\n", encoding="utf-8")

    add_ui_connection(body.name, body.host, body.port, body.user, str(key_path),
                      hostkey_bestaetigen=body.hostkey_bestaetigen)
    return {
        "name": body.name,
        "public_key": public_key,
        "setup_command": _setup_command(public_key),
    }


# --- Einrichtungs-Assistent (Issue #79) --------------------------------------
# Jeder Schritt ist eine eigene Route: einzeln wiederholbar („prüfen /
# reparieren"), idempotent, und der Assistent im Verbindungen-Dialog zeigt nach
# jedem Aufruf, was stimmt und was fehlt.

def _einrichtung_name(name: str) -> None:
    if not _CONN_NAME_RE.match(name):
        raise HTTPException(400, "Name: nur Buchstaben/Zahlen/_/-, max. 32 Zeichen")


def _laufende_watcher() -> set[str]:
    try:
        return set(auto_watcher.manager.laufende())   # IST-Zustand, im Loop gelesen
    except Exception:  # noqa: BLE001
        return set()


def _basis_url(request: Request) -> str:
    return (f"{request.headers.get('x-forwarded-proto') or request.url.scheme}://"
            f"{request.headers.get('host') or request.url.netloc}")


async def _einrichtung(aufruf, *args):
    """Schritt ausführen; Klartext-Fehler des Assistenten als 400."""
    try:
        if asyncio.iscoroutinefunction(aufruf):
            return await aufruf(*args)
        return await asyncio.to_thread(aufruf, *args)
    except einrichtung.EinrichtungFehler as exc:
        raise HTTPException(400, str(exc)) from exc


class TokenMaschineIn(BaseModel):
    name: str
    description: str = ""


@app.post("/api/einrichtung/token")
async def einrichtung_token(body: TokenMaschineIn, request: Request) -> dict:
    """Maschine anlegen, die sich selbst über HTTPS meldet (Windows, hinter
    NAT). Der Token steht NUR in dieser Antwort."""
    _einrichtung_name(body.name)
    return await _einrichtung(einrichtung.token_maschine, body.name, _basis_url(request),
                              body.description[:200])


@app.get("/api/einrichtung/{name}")
async def einrichtung_ueberblick(name: str, request: Request) -> dict:
    _einrichtung_name(name)
    daten = await _einrichtung(einrichtung.ueberblick, MAILBOXES, name, _laufende_watcher())
    if daten["verbindung"]["typ"] == "token":
        daten["anleitung"] = einrichtung.token_anleitung(name, _basis_url(request))
    return daten


@app.get("/api/einrichtung/{name}/hostkey")
async def einrichtung_hostkey(name: str) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.hostkey, name)


class HostkeyIn(BaseModel):
    fingerabdruck: str
    ersetzen: bool = False


@app.post("/api/einrichtung/{name}/hostkey")
async def einrichtung_hostkey_bestaetigen(name: str, body: HostkeyIn) -> dict:
    _einrichtung_name(name)
    ergebnis = await _einrichtung(einrichtung.hostkey_bestaetigen, name,
                                  body.fingerabdruck, body.ersetzen)
    # eine wartende, an der Bestätigung gescheiterte Verbindung nicht weiterreichen
    remote_files.verwerfe(name)
    return ergebnis


@app.post("/api/einrichtung/{name}/pruefungen")
async def einrichtung_pruefungen(name: str) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.pruefungen, name)


@app.post("/api/einrichtung/{name}/mcp")
async def einrichtung_mcp(name: str) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.mcp, name)


class McpPortIn(BaseModel):
    port: int


@app.put("/api/einrichtung/{name}/mcp-port")
async def einrichtung_mcp_port(name: str, body: McpPortIn) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.setze_mcp_port, name, body.port)


@app.post("/api/einrichtung/{name}/inbox-wache")
async def einrichtung_inbox_wache(name: str) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.inbox_wache, name)


@app.get("/api/einrichtung/{name}/konten")
async def einrichtung_konten(name: str) -> dict:
    """Claude-Konten auf der Maschine (F14): Ordner, Links, MCP, angemeldet."""
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.konten_stand, name)


@app.post("/api/einrichtung/{name}/konten/{konto}")
async def einrichtung_konto(name: str, konto: str) -> dict:
    """Ein Konto auf der Maschine einrichten (alles außer der Anmeldung)."""
    _einrichtung_name(name)
    if not konten.id_ok(konto):
        raise HTTPException(400, "ungültige Konto-Kennung")
    return await _einrichtung(einrichtung.konto_einrichten, name, konto)


@app.post("/api/einrichtung/{name}/probe")
async def einrichtung_probe(name: str) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.probe_starten, MAILBOXES, name)


@app.get("/api/einrichtung/{name}/probe")
async def einrichtung_probe_stand(name: str) -> dict:
    _einrichtung_name(name)
    return await _einrichtung(einrichtung.probe_stand, MAILBOXES, name, _laufende_watcher())


@app.get("/api/connections/{name}/pubkey")
async def connection_pubkey(name: str) -> dict:
    """Public Key + Einrichtungsbefehl einer UI-Verbindung erneut anzeigen."""
    if not _CONN_NAME_RE.match(name):
        # Review N: der Name landet in Schlüssel-Dateipfaden.
        raise HTTPException(400, "Name: nur Buchstaben/Zahlen/_/-, max. 32 Zeichen")
    pub_path = KEYS_DIR / f"{name}_key.pub"
    if not pub_path.exists():
        raise HTTPException(404, "kein Dashboard-verwalteter Schlüssel für diese Verbindung")
    public_key = pub_path.read_text(encoding="utf-8").strip()
    return {
        "name": name,
        "public_key": public_key,
        "setup_command": _setup_command(public_key),
    }


@app.delete("/api/connections/{name}")
async def connection_delete(name: str) -> dict:
    """UI-verwaltete Verbindung entfernen (handgepflegte agents.yaml bleibt tabu)."""
    if not _CONN_NAME_RE.match(name):
        # Review N: der Name landet in Schlüssel-Dateipfaden (unlink!).
        raise HTTPException(400, "Name: nur Buchstaben/Zahlen/_/-, max. 32 Zeichen")
    removed = remove_ui_connection(name)
    if removed is None:
        raise HTTPException(
            404, "nicht gefunden oder in agents.yaml gepflegt (dort von Hand entfernen)"
        )
    for suffix in ("_key", "_key.pub", "_token"):
        p = KEYS_DIR / f"{name}{suffix}"
        if p.exists():
            p.unlink()
    # Einstellungen aus dem Dialog (Issue #73) mitnehmen — Rechte und Modell
    # gehören zu DIESER Maschine, nicht zu einer später gleich benannten.
    try:
        await asyncio.to_thread(agent_einstellungen.vergiss, name)
    except Exception as exc:  # noqa: BLE001 — Aufräumen, kein Grund für einen Fehler
        print(f"{_log_zeit()} [einstellungen] {name}: {exc}", flush=True)
    # Projekt-Terminals der Verbindung mitnehmen — Pfade gehören zu DIESER
    # Maschine, nicht zu einer später gleich benannten.
    try:
        projekte.entferne_verbindung(name)
    except Exception:
        pass
    # Der Austausch-Schalter hängt am NAMEN: bliebe er stehen, empfinge eine
    # später gleich benannte (andere!) Maschine sofort Dateien, ohne dass
    # jemand den Ordner dort eingeschaltet hätte.
    try:
        austausch.schalte_aus(name)
    except AustauschError:
        pass
    # Container-Schalter ebenso (Issue #49).
    try:
        container.entferne_verbindung(name)
    except Exception:  # noqa: BLE001
        pass
    return {"deleted": name}


@app.get("/api/integrations")
async def integrations_list() -> dict:
    return {"integrations": list_integrations()}


# --- Rollen (Dashboard-Paket St.1) -----------------------------------------
# Rollen-Dateien pflegt der Mensch (Agenten-Panel → Rollen-Dialog); der
# MCP-Server bettet sie beim send_task in den Task-Envelope ein. Namensprüfung
# macht rollen._pfad (dieselbe Strenge wie Agentennamen — Path-Traversal).

class RolleIn(BaseModel):
    text: str


@app.get("/api/rollen")
async def rollen_liste() -> dict:
    # Vorlagen (Issue #72): Vorschläge für den Dialog, nichts davon ist aktiv
    return {"rollen": rollen.liste_rollen(),
            "vorlagen": [{**v, "text": rollen.vorlage_text(v)} for v in rollen.VORLAGEN],
            "effort_stufen": list(rollen.EFFORT_STUFEN)}


@app.get("/api/rollen/{name}")
async def rolle_lesen(name: str) -> dict:
    try:
        text = rollen.roher_text(name)
    except rollen.RollenFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    if text is None:
        raise HTTPException(404, f"Rolle '{name}' gibt es nicht.")
    # Geparste Felder best-effort mitliefern — eine von Hand zerschriebene
    # Datei soll im Dialog trotzdem aufgehen (zum Reparieren).
    try:
        geparst = rollen.lade_rolle(name)
    except rollen.RollenFehler as exc:
        geparst = {"fehler": str(exc)}
    return {"name": name, "text": text, "geparst": geparst}


@app.put("/api/rollen/{name}")
async def rolle_speichern(name: str, body: RolleIn) -> dict:
    try:
        gespeichert = rollen.speichere_rolle(name, body.text)
    except rollen.RollenFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"gespeichert": name, **{k: v for k, v in gespeichert.items() if k != "prompt"}}


@app.delete("/api/rollen/{name}")
async def rolle_loeschen(name: str) -> dict:
    try:
        weg = rollen.loesche_rolle(name)
    except rollen.RollenFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    if not weg:
        raise HTTPException(404, f"Rolle '{name}' gibt es nicht.")
    return {"geloescht": name}


# --- Zeitpläne (Dashboard-Paket St.2) ---------------------------------------
# Der Planer-Loop (app/zeitplaene.py) läuft im API-Prozess; hier nur die
# Verwaltung. PUT ersetzt die ganze Liste (der Dialog schickt sie komplett),
# `letzter_lauf` bestehender Pläne bleibt dabei serverseitig erhalten.

class ZeitplaeneIn(BaseModel):
    plaene: list[dict[str, Any]]


@app.get("/api/zeitplaene")
async def zeitplaene_liste() -> dict:
    plaene, fehler = zeitplaene.lade_plaene()
    return {"plaene": plaene, **({"fehler": fehler} if fehler else {})}


@app.put("/api/zeitplaene")
async def zeitplaene_speichern(body: ZeitplaeneIn) -> dict:
    try:
        return {"plaene": zeitplaene.speichere_plaene(body.plaene)}
    except zeitplaene.ZeitplanFehler as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/zeitplaene/{name}/jetzt")
async def zeitplan_jetzt(name: str) -> dict:
    """Einen Plan sofort laufen lassen — der Test-Knopf im Dialog."""
    try:
        bericht = zeitplaene.jetzt_ausfuehren(name)
    except zeitplaene.ZeitplanFehler as exc:
        raise HTTPException(404, str(exc)) from exc
    if bericht.get("fehler"):
        raise HTTPException(400, bericht["fehler"])
    return bericht


@app.get("/api/models")
async def models() -> dict:
    """Verfügbare Modelle des aktiven Providers + aktuell wirksames Modell.

    LLM-frei robust: list_models ist best-effort und liefert bei Fehler [].
    """
    cfg = llm.apply_settings(llm.provider_from_env(), load_settings())
    return {
        "provider": cfg["provider"],
        "current": cfg.get("model", ""),
        # Synchroner HTTP-Aufruf mit 10 s Timeout: im Thread, sonst steht bei
        # hängendem Ollama der ganze Event-Loop (API + Terminals).
        "models": await asyncio.to_thread(llm.list_models, cfg),
    }


@app.get("/api/settings")
async def get_settings() -> dict:
    return load_settings()


@app.put("/api/settings")
async def put_settings(body: SettingsIn) -> dict:
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    return save_settings(patch)


# --- Live-Events (F4) -------------------------------------------------------

@app.get("/api/events")
async def events_stream() -> StreamingResponse:
    """Mailbox-Änderungen als SSE — das Frontend lädt dann sofort nach.

    Das 5–8-s-Polling im Frontend bleibt als Fallback: reißt dieser Strom ab
    (Standby, Proxy), stimmt die Anzeige spätestens einen Poll später wieder.
    """
    async def gen():
        q = events.broadcaster.subscribe()
        try:
            yield "retry: 3000\n\n"  # Reconnect-Abstand für den Browser
            yield f"data: {json.dumps({'type': 'hallo'})}\n\n"
            while True:
                try:
                    item = await asyncio.wait_for(q.get(), timeout=25)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"  # hält nginx' 60-s-Read-Timeout fern
                    continue
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            events.broadcaster.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


# --- Web-Push (F10) ---------------------------------------------------------

class PushSubIn(BaseModel):
    # Exakt das JSON von PushSubscription.toJSON() im Browser.
    endpoint: str
    keys: dict[str, str] = {}
    expirationTime: float | None = None


class PushUnsubIn(BaseModel):
    endpoint: str


@app.get("/api/push/key")
async def push_key() -> dict:
    """VAPID-Public-Key (beim ersten Aufruf erzeugt) + Versand-Status."""
    key = await asyncio.to_thread(push.public_key)
    return {
        "enabled": key is not None,
        "key": key,
        "subscriptions": push.anzahl_subscriptions(),
        # False = pywebpush (noch) nicht im Image: Subscriptions sammeln geht,
        # gesendet wird erst nach dem nächsten Rebuild.
        "sender": push.versand_verfuegbar(),
    }


@app.post("/api/push/subscribe")
async def push_subscribe(body: PushSubIn) -> dict:
    try:
        # to_thread (Review N): darunter liegt ein threading.Lock + Datei-I/O.
        n = await asyncio.to_thread(
            push.add_subscription, body.model_dump(exclude_none=True)
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "subscriptions": n}


@app.post("/api/push/unsubscribe")
async def push_unsubscribe(body: PushUnsubIn) -> dict:
    return {"removed": await asyncio.to_thread(push.remove_subscription, body.endpoint)}


@app.post("/api/push/test")
async def push_test() -> dict:
    """Testbenachrichtigung an alle Geräte (Knopf in den Settings)."""
    n = await push.sende_an_alle(
        "agent-dashboard", "Push-Benachrichtigungen funktionieren.", tag="push-test"
    )
    return {"gesendet": n, "subscriptions": push.anzahl_subscriptions()}


# --- Automatikmodus (Issue #12) --------------------------------------------

class AutomatikIn(BaseModel):
    an: bool
    # Issue #65: beim Einschalten gleich festlegen, was außer Tasks weckt.
    weckt: list[str] | None = None


class WecktIn(BaseModel):
    arten: list[str]


# --- Leitstand (Issue #80 B) ------------------------------------------------

@app.get("/api/leitstand")
async def leitstand_stand() -> dict:
    e = await asyncio.to_thread(leitstand.einstellung)
    kanal = (await asyncio.to_thread(mcp_scope.read_port_map)).get(ORCHESTRATOR)
    return {**e, "kanal": kanal if e["an"] else None}


class LeitstandIn(BaseModel):
    maschine: str = ""
    workdir: str = ""
    port: int | None = None
    post: bool | None = None


class LeitstandPostIn(BaseModel):
    an: bool


@app.put("/api/leitstand/post")
async def leitstand_post_schalter(body: LeitstandPostIn) -> dict:
    """Schalter 📬 im Chat: neue Post von selbst zustellen — ohne die
    Maschine neu zu prüfen."""
    e = await asyncio.to_thread(leitstand.einstellung)
    await asyncio.to_thread(save_settings, {"leitstand": {
        "maschine": e["maschine"], "workdir": e["workdir"], "port": e["port"], "post": body.an}})
    return await asyncio.to_thread(leitstand.einstellung)


@app.put("/api/leitstand")
async def leitstand_setzen(body: LeitstandIn) -> dict:
    """Leitstand festlegen (leere Maschine = aus). Prüft die Maschine per SSH;
    Kanal und Tunnel folgen von selbst (MCP-Dienst ≤ 20 s, Tunnel ≤ 60 s)."""
    try:
        return await leitstand.richte_ein(body.maschine, body.workdir, body.port, body.post)
    except leitstand.LeitstandFehler as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/automatik")
async def automatik_status() -> dict:
    """Not-Aus + je SSH-Agent: gewünschter Zustand und ECHTER Prozess-Status."""
    return auto_watcher.manager.status()


@app.post("/api/automatik/notaus")
async def automatik_notaus(body: AutomatikIn) -> dict:
    """Globaler Not-Aus: an = alle Watcher sofort hart stoppen. Beim Lösen
    starten die einzeln eingeschalteten Automatiken wieder (settings.json)."""
    await auto_watcher.manager.notaus(body.an)
    return auto_watcher.manager.status()


@app.post("/api/automatik/{name}")
async def automatik_schalten(name: str, body: AutomatikIn) -> dict:
    """Automatik eines Agenten an/aus. Aus = sanft: laufender Task darf fertig
    werden, danach endet der Watcher-Prozess auf dem Agenten-PC wirklich."""
    status = auto_watcher.manager.status()
    agent = status["agents"].get(name)
    if agent is None:
        raise HTTPException(404, f"kein SSH-Agent '{name}'")
    if body.an and not agent["startbar"]:
        raise HTTPException(409, f"'{name}' hat keine nutzbare SSH-Verbindung (key_file?)")
    if body.an and body.weckt is not None:
        auto_watcher.manager.setze_weckt(name, body.weckt)
    # Von Hand geschaltet = kein Einmal-Lauf mehr (Issue #59), sonst schaltete
    # sich eine bewusst eingeschaltete Automatik nach dem ersten Task ab.
    await auto_watcher.manager.einmal(name, False)
    await auto_watcher.manager.schalte(name, body.an)
    return auto_watcher.manager.status()


@app.put("/api/automatik/{name}/weckt")
async def automatik_weckt(name: str, body: WecktIn) -> dict:
    """Worauf die Automatik außer Tasks reagiert (message/response/question) —
    Issue #65. Gewinnt gegen `automatik_weckt` in agents.yaml."""
    if name not in auto_watcher.manager.status()["agents"]:
        raise HTTPException(404, f"kein SSH-Agent '{name}'")
    auto_watcher.manager.setze_weckt(name, body.arten)
    return auto_watcher.manager.status()


@app.post("/api/automatik/{name}/wecken")
async def automatik_wecken(name: str) -> dict:
    """Liegende Post EINMAL als Weckruf-Task einstellen (Issue #65)."""
    if name not in auto_watcher.manager.status()["agents"]:
        raise HTTPException(404, f"kein SSH-Agent '{name}'")
    bericht = await asyncio.to_thread(auto_watcher.manager.wecke_jetzt, name)
    return {**auto_watcher.manager.status(), "geweckt": bericht["geweckt"],
            "gebremst": bericht["gebremst"]}


# --- Freigaben der Automatik (Issue #56) -----------------------------------

class FreigabeEntscheidIn(BaseModel):
    erlauben: bool
    immer: str | None = None   # Muster für die „Immer erlauben"-Liste
    nie: str | None = None     # Muster für die „Nie erlauben"-Liste
    wer: str | None = None


class FreigabeEinstellungIn(BaseModel):
    an: bool | None = None
    timeout: int | None = None
    immer: list[str] | None = None
    nie: list[str] | None = None


@app.get("/api/freigaben")
async def freigaben_liste() -> dict:
    """Offene Freigabe-Anfragen (fürs Banner) + Einstellungen je Agent."""
    offen = await asyncio.to_thread(freigaben.offene, MAILBOXES)
    settings = load_settings()
    namen = {a.get("name") for a in load_agents_full() if a.get("name")}
    namen |= set((settings.get("freigaben") or {}).keys())
    return {"offen": offen, "tool": freigaben.TOOL_NAME,
            "agents": {n: freigaben.einstellung(n, settings) for n in sorted(namen)}}


@app.post("/api/freigaben/{agent}/{fid}")
async def freigabe_entscheiden(agent: str, fid: str, body: FreigabeEntscheidIn) -> dict:
    try:
        anfrage = await asyncio.to_thread(
            freigaben.entscheide, MAILBOXES, agent, fid, body.erlauben,
            "push" if body.wer == "push" else "dashboard", body.immer, body.nie)
    except freigaben.FreigabeFehler as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": fid, "status": anfrage["status"], "regel": anfrage.get("regel")}


@app.put("/api/freigaben/{agent}")
async def freigabe_einstellung(agent: str, body: FreigabeEinstellungIn) -> dict:
    """Freigaben je Agent ein-/ausschalten, Frist und Muster-Listen pflegen.
    Ein-/Ausschalten wirkt beim nächsten Start der Automatik dieses Agenten."""
    try:
        neu = await asyncio.to_thread(
            lambda: freigaben.setze_einstellung(
                agent, an=body.an, timeout=body.timeout, immer=body.immer, nie=body.nie))
    except freigaben.FreigabeFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    warnung = [m for m in neu["immer"] if freigaben.sieht_nach_geheimnis(m)]
    return {"agent": agent, **neu,
            **({"warnung": "Diese Muster enthalten etwas, das wie Zugangsdaten aussieht — "
                           "besser ein Geheimnis anlegen und im Befehl $NAME schreiben: "
                           + "; ".join(warnung)} if warnung else {})}


# --- Zustellung in die Terminal-Sitzung (Issue #67) ---------------------------

class ZustellungIn(BaseModel):
    sitzung: bool | None = None
    push: bool | None = None


@app.get("/api/zustellung/{agent}")
async def zustellung_lesen(agent: str) -> dict:
    return {"agent": agent, **zustellung.einstellung(agent)}


@app.put("/api/zustellung/{agent}")
async def zustellung_setzen(agent: str, body: ZustellungIn) -> dict:
    """Tasks in die laufende Claude-Sitzung des Projekt-Terminals tippen statt
    headless — wirkt beim nächsten Start der Automatik dieses Agenten."""
    try:
        neu = await asyncio.to_thread(
            lambda: zustellung.setze_einstellung(agent, body.sitzung, body.push))
    except zustellung.ZustellFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"agent": agent, **neu}


# --- Tagesbericht (Issue #63) -------------------------------------------------

class BerichtPauseIn(BaseModel):
    tage: int   # > 0 = so viele Tage Pause; 0 = abbestellen (aus)


@app.get("/api/tagesbericht")
async def tagesbericht_seite(tag: str | None = None) -> dict:
    """Die Berichts-Seite: je Agent die feste Auswertung eines Tages — gibt
    es immer, auch wenn kein Push eingeschaltet ist."""
    from datetime import date as _date
    try:
        wann = _date.fromisoformat(tag) if tag else None
    except ValueError:
        raise HTTPException(400, "tag: JJJJ-MM-TT") from None
    settings = load_settings()
    berichte = await asyncio.to_thread(tagesbericht.alle, MAILBOXES, wann, settings)
    return {"tag": (wann or _date.today()).isoformat(), "berichte": berichte,
            "einstellung": tagesbericht.einstellung(settings)}


@app.post("/api/tagesbericht/pause")
async def tagesbericht_pause(body: BerichtPauseIn) -> dict:
    """Aus dem Push heraus: eine Woche pausieren bzw. abbestellen."""
    neu = tagesbericht.pausiere(load_settings(), int(body.tage))
    save_settings({"tagesbericht": neu})
    return neu


# --- Deploy-Pakete (Issue #61) -----------------------------------------------

class PaketPhaseIn(BaseModel):
    phase: str
    notiz: str | None = None


@app.get("/api/pakete")
async def pakete_liste(offen: bool = False) -> dict:
    """Gemeldete Deploy-/Freigabe-Pakete: offene zuerst, dann der Verlauf."""
    return {"pakete": await asyncio.to_thread(pakete.liste, offen), "phasen": pakete.PHASEN}


@app.post("/api/pakete/{token}/phase")
async def paket_phase(token: str, body: PaketPhaseIn) -> dict:
    """Der Mensch setzt eine Phase von Hand (z. B. „live" nach eigener
    Prüfung oder „zurueckgezogen" für ein liegengebliebenes Paket)."""
    if token not in {p["token"] for p in await asyncio.to_thread(pakete.liste, False, 10000)}:
        raise HTTPException(404, f"kein Paket '{token}'")
    try:
        return await asyncio.to_thread(
            lambda: pakete.melde(token, body.phase, "dashboard", note=body.notiz))
    except pakete.PaketFehler as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Vorgangs-Ansicht (Issue #58) -------------------------------------------

class VorgangNotizIn(BaseModel):
    notiz: str = ""


@app.get("/api/vorgaenge")
async def vorgaenge_liste(tage: float = 14.0, archiv: bool = False) -> dict:
    """Vorgänge über alle Agenten (nur auf Anforderung gelesen, kein Poll)."""
    tage = max(1.0, min(float(tage), 365.0))
    return {"tage": tage, "vorgaenge": await asyncio.to_thread(
        vorgaenge.liste, MAILBOXES, tage, archiv)}


@app.get("/api/vorgaenge/{vorgang}")
async def vorgang_zeitleiste(vorgang: str) -> dict:
    try:
        return await asyncio.to_thread(vorgaenge.zeitleiste, MAILBOXES, vorgang)
    except vorgaenge.VorgangFehler as exc:
        raise HTTPException(404, str(exc)) from exc


@app.put("/api/vorgaenge/{vorgang}/notiz")
async def vorgang_notiz(vorgang: str, body: VorgangNotizIn) -> dict:
    try:
        return await asyncio.to_thread(
            vorgaenge.setze_notiz, MAILBOXES, vorgang, body.notiz, "dashboard")
    except vorgaenge.VorgangFehler as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Liegende Tasks (Issue #59) --------------------------------------------

class LiegezeitAktionIn(BaseModel):
    aktion: str   # automatik | spaeter | pause


@app.post("/api/liegezeit/{agent}")
async def liegezeit_aktion(agent: str, body: LiegezeitAktionIn) -> dict:
    """Aktion aus Push bzw. Panel: `automatik` = Einmal-Lauf (Automatik an,
    nach getaner Arbeit von selbst wieder aus), `spaeter` = in einer Stunde
    erneut melden, `pause` = 24 h keine Liegezeit-Meldungen für den Agenten."""
    _agent_base(agent)
    if body.aktion == "automatik":
        status = auto_watcher.manager.status()["agents"].get(agent)
        if status is None or not status["startbar"]:
            raise HTTPException(409, f"'{agent}' hat keine nutzbare SSH-Verbindung für die Automatik")
        if not status["gewuenscht"]:
            await auto_watcher.manager.einmal(agent, True)
            await auto_watcher.manager.schalte(agent, True)
        return {"agent": agent, "aktion": "automatik", "einmal": not status["gewuenscht"]}
    if body.aktion == "spaeter":
        bis = await asyncio.to_thread(liegezeit.spaeter, MAILBOXES, agent)
        return {"agent": agent, "aktion": "spaeter", "bis": bis}
    if body.aktion == "pause":
        from datetime import datetime as _dt, timedelta as _td
        einst = dict(load_settings().get("liegezeit") or {})
        pausen = dict(einst.get("pause_bis") or {})
        pausen[agent] = (_dt.now().astimezone() + _td(hours=liegezeit.PAUSE_STUNDEN)
                         ).isoformat(timespec="minutes")
        einst["pause_bis"] = pausen
        save_settings({"liegezeit": einst})
        return {"agent": agent, "aktion": "pause", "bis": pausen[agent]}
    raise HTTPException(400, "aktion: automatik | spaeter | pause")


# --- Geheimnis-Speicher (Issue #64) ----------------------------------------

class GeheimnisIn(BaseModel):
    wert: str


class GeheimnisEnvIn(BaseModel):
    env_datei: bool


def _geheimnis_stand(agent: str) -> dict:
    return {"agent": agent, "namen": geheimnisse.namen(agent),
            "env_datei": bool((load_settings().get("geheimnisse_env_datei") or {}).get(agent)),
            "verfuegbar": geheimnisse.verfuegbar()}


async def _env_datei_jetzt(agent: str) -> None:
    """Die env-Datei auf der Maschine gleich nachziehen (best effort — beim
    nächsten Start der Automatik geschieht es ohnehin)."""
    try:
        async with remote_files.sftp_client(agent) as sftp:
            await auto_watcher._env_datei_pflegen(sftp, agent)
    except Exception:  # noqa: BLE001 — Token-Maschine oder gerade nicht erreichbar
        pass


@app.get("/api/geheimnisse/{agent}")
async def geheimnisse_liste(agent: str) -> dict:
    """Nur die NAMEN der Geheimnisse eines Agenten — Werte gibt die API nie zurück."""
    return _geheimnis_stand(agent)


@app.put("/api/geheimnisse/{agent}/{name}")
async def geheimnis_setzen(agent: str, name: str, body: GeheimnisIn) -> dict:
    try:
        await asyncio.to_thread(geheimnisse.setze, agent, name, body.wert)
    except geheimnisse.GeheimnisFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    auto_watcher.manager._weck.set()   # laufendem Watcher gleich nachreichen
    await _env_datei_jetzt(agent)
    return _geheimnis_stand(agent)


@app.delete("/api/geheimnisse/{agent}/{name}")
async def geheimnis_loeschen(agent: str, name: str) -> dict:
    try:
        await asyncio.to_thread(geheimnisse.loesche, agent, name)
    except geheimnisse.GeheimnisFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    auto_watcher.manager._weck.set()
    await _env_datei_jetzt(agent)
    return _geheimnis_stand(agent)


@app.put("/api/geheimnisse/{agent}")
async def geheimnis_env_datei(agent: str, body: GeheimnisEnvIn) -> dict:
    """Geheimnisse zusätzlich als ~/.agent-dashboard/env (0600) ablegen — für
    interaktive Sitzungen (`. ~/.agent-dashboard/env` in der Shell-Startdatei)."""
    if not AGENT_NAME_RE.fullmatch(agent or ""):
        raise HTTPException(400, "ungültiger Agentenname")
    schalter = dict(load_settings().get("geheimnisse_env_datei") or {})
    schalter[agent] = bool(body.env_datei)
    save_settings({"geheimnisse_env_datei": schalter})
    await _env_datei_jetzt(agent)
    return _geheimnis_stand(agent)


# --- SSH-Terminal ----------------------------------------------------------

@app.get("/api/ssh/sessions")
async def ssh_sessions(request: Request) -> dict:
    """Laufende Terminal-Sessions — fürs UI (Badge an den Tabs, Auto-Reopen)."""
    liste = list_sessions()
    b = _gast(request)
    if b is not None:   # Gäste sehen nur ihre eigenen
        liste = [x for x in liste if benutzer.darf_sid(b, str(x.get("name")), str(x.get("sid")))]
    return {"sessions": liste}


def _gast_sid(request: Request, name: str, sid: str) -> None:
    b = _gast(request)
    if b is not None and not benutzer.darf_sid(b, name, sid):
        raise HTTPException(403, "für Gäste nicht freigegeben")


@app.delete("/api/ssh/{name}/session")
async def ssh_session_kill(request: Request, name: str, sid: str) -> dict:
    """Persistente Terminal-Session explizit beenden (Beenden-Button im UI)."""
    _gast_sid(request, name, sid)
    return {"killed": await kill_session(name, sid)}


@app.get("/api/ssh/{name}/buffer")
async def ssh_session_buffer(request: Request, name: str, sid: str) -> dict:
    """Klartext-Verlauf einer laufenden Terminal-Session (Kopier-Modus).

    Liefert den serverseitigen Replay-Puffer ANSI-bereinigt — im Gegensatz
    zum xterm-Puffer enthält er auch, was eine Alt-Screen-TUI (Claude Code)
    nur neu gezeichnet statt gescrollt hat.
    """
    _gast_sid(request, name, sid)
    text = await hole_verlauf(name, sid)
    if text is None:
        raise HTTPException(404, f"Keine laufende Terminal-Session '{sid}' für '{name}'.")
    # Issue #64: bekannte Geheimniswerte der Maschine nicht im Mitschnitt zeigen
    text = await asyncio.to_thread(geheimnisse.schwaerze, name, text)
    return {"name": name, "sid": sid, "text": text}


# --- Projekt-Terminals (11.10.2026, app/projekte.py) -------------------------

@app.get("/api/projekte")
async def projekte_alle(request: Request) -> dict:
    """{verbindung: [{name, pfad, befehl}]} — fürs Terminal-Panel und den Dialog."""
    alle = await asyncio.to_thread(projekte.lade_alle)
    b = _gast(request)
    if b is not None:   # Gäste: nur die eigene Verbindung, nur Freigegebenes
        v = b.get("verbindung") or ""
        alle = {v: [p for p in alle.get(v, []) if p["name"] in benutzer.alle_projekte(b)]} if v else {}
    return {"projekte": alle}


class ProjekteIn(BaseModel):
    projekte: list[dict]


@app.put("/api/projekte/{verbindung}")
async def projekte_setzen(verbindung: str, body: ProjekteIn) -> dict:
    """Projektliste einer Verbindung ersetzen (leere Liste = Verbindung raus)."""
    if not _CONN_NAME_RE.match(verbindung):
        raise HTTPException(400, "Name: nur Buchstaben/Zahlen/_/-, max. 32 Zeichen")
    if not any(a.get("name") == verbindung for a in load_agents_full()):
        raise HTTPException(404, f"Verbindung '{verbindung}' gibt es nicht")
    try:
        liste = await asyncio.to_thread(projekte.speichere, verbindung, body.projekte)
    except projekte.ProjektFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"verbindung": verbindung, "projekte": liste}


# --- Claude-Konten (F14, app/konten.py) --------------------------------------

@app.get("/api/konten")
async def konten_liste() -> dict:
    """Kontenliste + wer welches Konto eingestellt hat."""
    def lies():
        liste = konten.lade()
        return {"konten": [{**k, "benutzt_von": konten.benutzt_von(k["id"])} for k in liste],
                "farben": list(konten.FARBEN)}
    return await asyncio.to_thread(lies)


class KontenIn(BaseModel):
    konten: list[dict]


@app.put("/api/konten")
async def konten_setzen(body: KontenIn) -> dict:
    try:
        await asyncio.to_thread(konten.speichere, body.konten)
    except konten.KontoFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    return await konten_liste()


# --- Gast-Benutzer (25.12.2026, app/benutzer.py) --------------------------------
# Nur für den Admin — die Middleware lässt Gäste hier nie durch.

def _gast_schluessel(verbindung: str) -> str:
    try:
        return (KEYS_DIR / f"{verbindung}_key.pub").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


async def _gast_skript_hinlegen(quelle: str) -> None:
    """scripts/gast_einrichten.sh nach ~/.agent-dashboard/ der Quell-Maschine."""
    pfad = next((w / "scripts" / "gast_einrichten.sh" for w in (Path(__file__).resolve().parents[1], Path("/app"))
                 if (w / "scripts" / "gast_einrichten.sh").is_file()), None)
    if pfad is None:
        raise HTTPException(500, "scripts/gast_einrichten.sh fehlt im Dashboard")
    try:
        async with remote_files.sftp_client(quelle) as sftp:
            try:
                await sftp.mkdir(".agent-dashboard")
            except Exception:  # noqa: BLE001 — gibt es schon
                pass
            async with sftp.open(".agent-dashboard/gast_einrichten.sh", "wb") as f:
                await f.write(pfad.read_bytes())
    except RemoteFilesError as exc:
        raise HTTPException(502, f"Skript nicht auf „{quelle}“ abgelegt: {exc}") from exc


def _benutzer_aus(b: dict) -> dict:
    aus = benutzer.oeffentlich(b) if "hash" in b or "salz" in b else dict(b)
    schluessel = _gast_schluessel(aus.get("verbindung") or "")
    voll = benutzer.hole(aus["name"]) or {}
    aus["befehl"] = benutzer.einrichte_befehl(voll, schluessel) if schluessel and voll.get("verbindung") else ""
    return aus


@app.get("/api/benutzer")
async def benutzer_liste() -> dict:
    def lies():
        alle_projekte = projekte.lade_alle()
        quellen = [{"name": a["name"], "projekte": [p["name"] for p in alle_projekte.get(a["name"], [])]}
                   for a in load_agents_full()
                   if (a.get("connection") or {}).get("type", "ssh") == "ssh" and alle_projekte.get(a["name"])]
        return {"benutzer": [_benutzer_aus(b) for b in benutzer.lade()], "quellen": quellen,
                "konten": [{"id": k["id"], "name": k["name"]} for k in konten.lade()]}
    return await asyncio.to_thread(lies)


class BenutzerNeuIn(BaseModel):
    name: str
    passwort: str
    quelle: str
    konto: str = ""
    linux: str = ""


@app.post("/api/benutzer")
async def benutzer_neu(body: BenutzerNeuIn) -> dict:
    """Gast anlegen: Benutzer + eigene Gast-Verbindung (neuer Schlüssel) auf
    die Quell-Maschine als Linux-Benutzer `linux` (Vorgabe: der Name)."""
    import asyncssh

    name = body.name.strip().lower()
    linux = (body.linux or name).strip().lower()
    if not benutzer.NAME_RE.match(linux) or linux in benutzer.VERBOTEN:
        raise HTTPException(400, "Linux-Name: Kleinbuchstaben, Ziffern, _ und -")
    quelle = next((a for a in load_agents_full() if a.get("name") == body.quelle), None)
    qconn = (quelle or {}).get("connection") or {}
    if not qconn.get("host"):
        raise HTTPException(400, f"„{body.quelle}“ ist keine SSH-Verbindung")
    if linux == str(qconn.get("user") or "").lower():
        raise HTTPException(400, f"„{linux}“ ist der Benutzer der Verbindung {body.quelle} selbst")
    if body.konto and konten.hole(body.konto) is None:
        raise HTTPException(400, f"Konto {body.konto!r} ist unbekannt")
    gname = benutzer.gast_verbindung_name(name)
    if any(a.get("name") == gname for a in _config.load_agents_mit_gaesten()):
        raise HTTPException(400, f"Verbindung „{gname}“ gibt es schon")
    if benutzer.hole(name):
        raise HTTPException(400, f"Benutzer „{name}“ gibt es schon")
    try:
        aus = benutzer.setze(name, passwort=body.passwort, verbindung=gname, neu=True,
                             quelle=body.quelle, konto=body.konto, linux=linux)
    except benutzer.BenutzerFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    key = asyncssh.generate_private_key("ssh-ed25519", comment=f"agent-dashboard:{gname}")
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    key_path = KEYS_DIR / f"{gname}_key"
    key_path.write_bytes(key.export_private_key())
    key_path.chmod(0o600)
    (KEYS_DIR / f"{gname}_key.pub").write_text(key.export_public_key().decode().strip() + "\n", encoding="utf-8")
    add_ui_connection(gname, qconn["host"], int(qconn.get("port") or 22), linux, str(key_path),
                      description=f"Gast {name}", gast=True)
    await _gast_skript_hinlegen(body.quelle)
    return await asyncio.to_thread(_benutzer_aus, aus)


class BenutzerIn(BaseModel):
    passwort: str | None = None
    an: bool | None = None
    projekte: list[str] | None = None
    konto: str | None = None


@app.put("/api/benutzer/{name}")
async def benutzer_aendern(name: str, body: BenutzerIn) -> dict:
    if body.konto and konten.hole(body.konto) is None:
        raise HTTPException(400, f"Konto {body.konto!r} ist unbekannt")
    extra = {"konto": body.konto} if body.konto is not None else {}
    vorher = (benutzer.hole(name) or {}).get("version")
    try:
        aus = await asyncio.to_thread(benutzer.setze, name, passwort=body.passwort or None, an=body.an,
                                      projekte=body.projekte, **extra)
        if body.projekte is not None or body.konto is not None:
            await asyncio.to_thread(benutzer.projekte_spiegeln, benutzer.hole(name))
    except (benutzer.BenutzerFehler, projekte.ProjektFehler) as exc:
        raise HTTPException(400, str(exc)) from exc
    if (benutzer.hole(name) or {}).get("version") != vorher and aus.get("verbindung"):
        await trenne_clients(aus["verbindung"])   # alte Sitzungen sofort raus
    if body.projekte is not None and aus.get("quelle"):
        await _gast_skript_hinlegen(aus["quelle"])
    return await asyncio.to_thread(_benutzer_aus, aus)


@app.delete("/api/benutzer/{name}")
async def benutzer_loeschen(name: str) -> dict:
    """Benutzer weg, seine Gast-Verbindung samt Schlüssel und Terminals auch.
    Der Linux-Benutzer auf der Maschine bleibt (ohne Schlüssel kommt dort
    niemand mehr herein — er hatte kein Passwort)."""
    b = benutzer.hole(name)
    if b is None:
        raise HTTPException(404, f"Benutzer „{name}“ gibt es nicht")
    await asyncio.to_thread(benutzer.entferne, name)
    v = b.get("verbindung") or ""
    if v:
        for sess in list_sessions():
            if sess.get("name") == v:
                await kill_session(v, sess["sid"])
        remove_ui_connection(v)
        for suffix in ("_key", "_key.pub"):
            (KEYS_DIR / f"{v}{suffix}").unlink(missing_ok=True)
        projekte.entferne_verbindung(v)
        remote_files.verwerfe(v)
    return {"deleted": name, "linux": b.get("linux") or name}


# --- Lagebild ------------------------------------------------------------------

def _lagebild_400(exc: Exception) -> HTTPException:
    return HTTPException(400, str(exc))


@app.get("/api/lagebild")
async def lagebild_holen() -> dict:
    """Einstellungen + Stand von der Maschine (der Stand darf fehlen: dann
    steht der Grund in `stand_fehler`)."""
    cfg = await asyncio.to_thread(lagebild.lade)
    aus: dict = {"einstellungen": {k: cfg[k] for k in ("an", "verbindung", "uhrzeit", "konto",
                                                        "modell", "vorhaben", "abhaengigkeiten")},
                 "verbindungen": list((await asyncio.to_thread(projekte.lade_alle)).keys()),
                 "konten": [{"id": k["id"], "name": k["name"], "farbe": k["farbe"]}
                            for k in await asyncio.to_thread(konten.lade)],
                 "modelle": list(lagebild.MODELLE)}
    try:
        aus["stand"] = await lagebild.stand()
    except Exception as exc:  # noqa: BLE001
        aus["stand_fehler"] = str(exc) or type(exc).__name__
    return aus


@app.put("/api/lagebild")
async def lagebild_speichern(body: dict = Body(...)) -> dict:
    try:
        await asyncio.to_thread(lagebild.speichere, body)
    except lagebild.LagebildFehler as exc:
        raise _lagebild_400(exc) from exc
    return await lagebild_holen()


class LagebildLaufIn(BaseModel):
    nur: list[str] | None = None
    erzwingen: bool = False


@app.post("/api/lagebild/lauf")
async def lagebild_lauf(body: LagebildLaufIn) -> dict:
    try:
        return await lagebild.starte(body.nur, body.erzwingen)
    except lagebild.LagebildFehler as exc:
        raise _lagebild_400(exc) from exc


@app.get("/api/lagebild/seite")
async def lagebild_seite(name: str) -> dict:
    try:
        return {"name": name, "text": await lagebild.seite(name)}
    except lagebild.LagebildFehler as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/lagebild/abhaengigkeit")
async def lagebild_abhaengigkeit(body: dict = Body(...)) -> dict:
    try:
        await asyncio.to_thread(lagebild.abhaengigkeit, str(body.get("aktion") or ""), body)
    except lagebild.LagebildFehler as exc:
        raise _lagebild_400(exc) from exc
    return {"ok": True}


@app.post("/api/lagebild/unterwegs/{eid}")
async def lagebild_unterwegs(eid: str, body: dict = Body(default={})) -> dict:
    try:
        await asyncio.to_thread(lagebild.unterwegs_erledigt, eid, body.get("erledigt", True) is not False)
    except lagebild.LagebildFehler as exc:
        raise _lagebild_400(exc) from exc
    return {"ok": True}


def _projekt_oder_404(verbindung: str, name: str) -> dict:
    if not _CONN_NAME_RE.match(verbindung):
        raise HTTPException(400, "ungültiger Verbindungsname")
    p = projekte.finde(verbindung, name)
    if p is None:
        raise HTTPException(404, f"Projekt '{name}' gibt es bei '{verbindung}' nicht")
    return p


@app.get("/api/projekte/{verbindung}/{name}/konto")
async def projekt_konto(verbindung: str, name: str) -> dict:
    """Eingestelltes Konto (soll) und das der laufenden tmux-Sitzung (ist) —
    für das Abzeichen und den Hinweis im Terminal-Kopf. `ist` None = keine
    Sitzung bzw. nicht feststellbar (Windows, Maschine weg)."""
    p = _projekt_oder_404(verbindung, name)
    try:
        soll = konten.fuer_projekt(verbindung, p)
    except konten.KontoFehler as exc:
        return {"soll": None, "ist": None, "fehler": str(exc)}
    ist = None
    try:
        async with remote_files._nutze(verbindung) as v:
            aus, _ab, _err = await remote_files._fuehre_aus(
                v.conn, projekte.konto_kommando(p), 10)
        treffer = re.search(r"@@ist=(\S*)", aus)
        if treffer:
            ist = konten.hole(treffer.group(1) or konten.STANDARD_ID)
            ist = konten.kurz(ist) if ist else {"id": treffer.group(1), "name": treffer.group(1),
                                                 "farbe": "grau"}
    except Exception:  # noqa: BLE001 — Anzeige, kein Grund für einen Fehler
        ist = None
    return {"soll": konten.kurz(soll), "ist": ist}


@app.post("/api/projekte/{verbindung}/{name}/neustart")
async def projekt_neustart(verbindung: str, name: str) -> dict:
    """Claude in der Projekt-Sitzung beenden und mit dem eingestellten Konto
    neu starten (`claude --continue`). Bricht laufende Arbeit ab — das
    Frontend fragt vorher nach."""
    from app import profil
    p = _projekt_oder_404(verbindung, name)
    try:
        konto = konten.fuer_projekt(verbindung, p)
    except konten.KontoFehler as exc:
        raise HTTPException(400, str(exc)) from exc
    p = {**p, "befehl": profil.claude_mit_profil(p["befehl"], profil.profil(verbindung))}
    try:
        async with remote_files._nutze(verbindung) as v:
            aus, _ab, err = await remote_files._fuehre_aus(
                v.conn, projekte.neustart_kommando(p, konto), 20)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Maschine nicht erreichbar: {exc}") from exc
    if "@@keine" in aus:
        raise HTTPException(409, "Die Sitzung läuft nicht (mehr) — einfach neu öffnen.")
    if "@@neu" not in aus:
        raise HTTPException(502, (err or aus).strip()[:400] or "Neustart fehlgeschlagen")
    return {"ok": True, "konto": konten.kurz(konto)}


@app.websocket("/ws/ssh/{name}")
async def ws_ssh(websocket: WebSocket, name: str) -> None:
    sitz = await asyncio.to_thread(auth.sitzung, websocket.cookies.get(auth.COOKIE_NAME))
    if sitz is None:
        # erst accept, dann close: nur so kommt der Code 4401 beim Client an
        # (Reconnect-Logik unterscheidet "nicht angemeldet" von Netz-Abbruch)
        await websocket.accept()
        await websocket.close(code=4401)
        return
    # Gäste: nur die eigene Verbindung, nur freigegebene Projekte — keine
    # freie Shell (sid "main"/"2"), keine Konto-Anmeldung, keine Container.
    if sitz["rolle"] == "gast" and not benutzer.darf_sid(
            sitz["benutzer"], name, websocket.query_params.get("sid") or "main"):
        await websocket.accept()
        await websocket.close(code=4403)
        return
    await ssh_bridge(websocket, name)


# --- MCP über HTTPS (Issue #32) --------------------------------------------
# Agenten ohne SSH — ein Notebook mit Claude Desktop, ein Gerät hinter NAT —
# erreichen ihren gebundenen MCP-Kanal über denselben HTTPS-Zugang wie der
# Browser. Das Dashboard reicht die Anfrage an den Loopback-Port des Kanals
# weiter; die MCP-Ports selbst bleiben unveröffentlicht wie bisher.
#
# Die Identität kommt weiter aus dem Kanal, nicht aus einem Parameter: Ein
# Token öffnet genau den Port SEINES Agenten. Wer Token X hat, kann nicht als
# Y auftreten, weil er Y's Port nicht erreicht (Issue #13).

_MCP_WEITERGELEITETE_KOPFZEILEN = {
    "content-type",
    "accept",
    "mcp-session-id",
    "mcp-protocol-version",
    "last-event-id",
    # Verbrauchsmeldung einer Token-Maschine (Issue #74): OTLP darf gzip sein
    "content-encoding",
}


async def _mcp_weiterleiten(request: Request, agent: str, rest: str = "") -> Response:
    try:
        mcp_token.pruefe(agent, request.headers.get("authorization"))
    except mcp_token.TokenFehler as exc:
        print(f"[mcp-http] abgelehnt: {exc}", flush=True)
        # Nach außen bewusst ohne Grund: Ob ein Agent existiert, ob sein Token
        # fehlt oder falsch ist, geht einen nicht angemeldeten Client nichts an.
        return JSONResponse({"detail": "nicht berechtigt"}, status_code=401)

    # Außenadresse merken (Issue #57): damit nennt fetch_file/upload_url dem
    # Agenten eine vollständige URL — der MCP-Prozess kennt sie sonst nicht.
    try:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("host")
        if host:
            zwischenspeicher.merke_basis(agent, f"{proto}://{host}")
    except Exception:  # noqa: BLE001 — reine Bequemlichkeit
        pass

    scopes = mcp_scope.read_port_map()
    port = scopes.get(agent)
    if not port:
        return JSONResponse(
            {"detail": "für diesen Agenten gibt es keinen gebundenen Kanal"},
            status_code=404,
        )

    ziel = f"http://127.0.0.1:{port}/mcp{rest}"
    kopf = {
        k: v
        for k, v in request.headers.items()
        if k.lower() in _MCP_WEITERGELEITETE_KOPFZEILEN
    }
    rumpf = await request.body()

    client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=None))
    try:
        anfrage = client.build_request(
            request.method, ziel, headers=kopf, content=rumpf
        )
        # `stream=True`: Streamable HTTP antwortet je nach Aufruf mit einer
        # einzelnen JSON-Antwort ODER einem offenen SSE-Strom. Würde hier auf
        # den vollständigen Rumpf gewartet, bliebe jede Server-Meldung liegen,
        # bis die Verbindung endet.
        antwort = await client.send(anfrage, stream=True)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        await client.aclose()
        return JSONResponse(
            {"detail": f"MCP-Kanal nicht erreichbar: {exc}"}, status_code=502
        )

    async def strom():
        try:
            async for stueck in antwort.aiter_raw():
                yield stueck
        finally:
            try:
                await antwort.aclose()
            finally:
                await client.aclose()

    durchreichen = {
        k: v
        for k, v in antwort.headers.items()
        if k.lower() in {"content-type", "mcp-session-id", "cache-control"}
    }
    return StreamingResponse(
        strom(), status_code=antwort.status_code, headers=durchreichen
    )


# --- Dateien abholen/hochladen ohne SSH (Issue #57) -------------------------
# Kein Session-Cookie und kein Bearer-Token: der zufällige Schlüssel je Datei
# IST die Berechtigung (nur der adressierte Agent bekommt ihn über sein
# gebundenes MCP-Tool). Stehen VOR den Auffang-Routen unten.

def _datei_zugriff(agent: str, datei_id: str, schluessel: str | None) -> dict:
    try:
        return zwischenspeicher.pruefe(agent, datei_id, schluessel)
    except zwischenspeicher.SpeicherFehler:
        raise HTTPException(404, "nicht gefunden") from None


@app.get("/mcp/{agent}/datei/{datei_id}")
async def mcp_datei_abholen(agent: str, datei_id: str,
                            schluessel: str | None = None) -> FileResponse:
    meta = _datei_zugriff(agent, datei_id, schluessel)
    pfad = zwischenspeicher.inhalt(datei_id)
    if meta.get("status") != "bereit" or not pfad.is_file():
        raise HTTPException(404, "nicht gefunden")
    zwischenspeicher.aktualisiere(datei_id, abgeholt=int(meta.get("abgeholt") or 0) + 1,
                                  abgeholt_am=_log_zeit())
    print(f"{_log_zeit()} [austausch] {agent} holt {datei_id} ab ({meta.get('name')})",
          flush=True)
    return FileResponse(pfad, media_type="application/octet-stream",
                        headers=_attachment(str(meta.get("name") or datei_id)))


@app.put("/mcp/{agent}/datei/{datei_id}")
async def mcp_datei_hochladen(agent: str, datei_id: str, request: Request,
                              schluessel: str | None = None) -> dict:
    meta = _datei_zugriff(agent, datei_id, schluessel)
    if meta.get("status") != "erwartet":
        raise HTTPException(409, "diese Upload-URL wurde schon benutzt")
    try:
        upload.pruefe_laenge(request.headers.get("content-length"))
    except upload.UploadZuGross as exc:
        raise HTTPException(413, str(exc)) from exc
    leser = upload.KoerperLeser(request.stream())
    ziel = zwischenspeicher.inhalt(datei_id)
    geschrieben = 0
    try:
        fh = await asyncio.to_thread(open, ziel, "wb")
        try:
            while True:
                stueck = await leser.read(upload.CHUNK)
                if not stueck:
                    break
                await asyncio.to_thread(fh.write, stueck)
                geschrieben += len(stueck)
        finally:
            await asyncio.to_thread(fh.close)
    except upload.UploadZuGross as exc:
        ziel.unlink(missing_ok=True)
        raise HTTPException(413, str(exc)) from exc
    except BaseException:
        ziel.unlink(missing_ok=True)  # abgebrochen: URL bleibt für einen neuen Versuch gültig
        raise
    an = str(meta.get("weiter_an") or "")
    try:
        ergebnis = await austausch.stelle_zu(
            ziel, an, name=meta.get("name"), von=agent, nachricht=meta.get("notiz"),
            in_austausch_ordner=True)
    except austausch.AustauschError as exc:
        zwischenspeicher.loesche(datei_id)
        raise HTTPException(409, str(exc)) from exc
    zwischenspeicher.loesche(datei_id)  # liegt jetzt am Ziel bzw. als eigener Abhol-Eintrag
    ereignisse.schreibe(MAILBOXES, agent, "send_file", f"1 Datei(en) an {an} (hochgeladen)",
                        an=an, dateien=1, bytes=geschrieben)
    return {"an": an, "bytes": geschrieben, "zugestellt": ergebnis.get("zugestellt"),
            "gemeldet": ergebnis.get("gemeldet")}


@app.post("/mcp/{agent}")
@app.get("/mcp/{agent}")
@app.delete("/mcp/{agent}")
async def mcp_kanal(agent: str, request: Request) -> Response:
    return await _mcp_weiterleiten(request, agent)


@app.post("/mcp/{agent}/{rest:path}")
@app.get("/mcp/{agent}/{rest:path}")
async def mcp_kanal_unterpfad(agent: str, rest: str, request: Request) -> Response:
    return await _mcp_weiterleiten(request, agent, f"/{rest}" if rest else "")
