"""Provider-neutrale LLM-Schicht (Multi-Provider).

Ein Agentic-Loop (`run_turn`), zwei Backends:
  - ollama    : lokal, über reines HTTP (urllib, KEINE Extra-Abhängigkeit)
  - anthropic : Claude über das offizielle SDK (lazy importiert)

Die History wird in einem **neutralen** Format gehalten und erst beim Aufruf
ins Provider-Format übersetzt. So teilen sich Claude und Ollama denselben Loop
und dieselbe Mailbox-/Tool-Anbindung.

Neutrales Nachrichtenformat:
  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [{"id","name","input"}],
   "_anthropic": [<rohe Content-Blöcke>]}   # nur auf dem Anthropic-Pfad
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}

`_anthropic` hält die Provider-rohen Blöcke einer Assistant-Antwort (inklusive
Thinking samt Signatur). Beim Fortsetzen einer Tool-Runde müssen sie unverändert
zurückgereicht werden — aus Text + tool_calls neu zusammengebaute Nachrichten
verlieren die Signatur und die API weist die Fortsetzung ab. Andere Provider
ignorieren das Feld.

Tools (neutral): [{"name","description","input_schema"}]  (= MCP-Form).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
import urllib.error
import urllib.request
from typing import Any, Awaitable, Callable

DEFAULT_MAX_TOKENS = 16000

# Obergrenze für LLM-Runden pro Nutzer-Eingabe. Ohne Cap dreht ein Modell,
# das immer weiter Tools ruft, endlos (jede Runde = ein LLM-Call).
MAX_TOOL_ROUNDS = int(os.environ.get("ORCH_MAX_TOOL_ROUNDS", "25"))

# Obergrenze je Tool-Ergebnis in der History. Ein großes read_project_file
# fährt sonst in JEDER weiteren Runde erneut mit — Kosten, Latenz und
# irgendwann ein hartes Kontextlimit.
MAX_TOOL_RESULT_CHARS = int(os.environ.get("ORCH_MAX_TOOL_RESULT", "30000"))

# Ollama-Antwortzeit: Cloud-Modelle über den lokalen Ollama-Proxy können lange
# brauchen, lokale Modelle auf schwacher Hardware auch.
OLLAMA_TIMEOUT = float(os.environ.get("OLLAMA_TIMEOUT", "180"))


class TurnAbbruch(Exception):
    """Nutzer-Abbruch eines laufenden Turns (Abbrechen-Knopf im Chat, F3).

    Wird vom call_tool-Wrapper geworfen, BEVOR das nächste Tool läuft. Der
    Loop unten reicht sie bewusst durch statt sie wie einen Tool-Fehler zu
    schlucken — der Aufrufer fängt sie, repariert die History
    (repariere_history) und speichert den Stand."""


def fehler_kern(exc: BaseException) -> BaseException:
    """Die eigentliche Ausnahme aus einer ExceptionGroup holen.

    Der Chat-Turn läuft innerhalb der MCP-Session, und die steckt in einer
    anyio-TaskGroup: alles, was darin geworfen wird, kommt außen als
    „unhandled errors in a TaskGroup (1 sub-exception)" an. Damit ging der
    Satz des Providers verloren, und ein Nutzer-Abbruch (TurnAbbruch) wurde
    nicht mehr als Abbruch erkannt, sondern als Fehler gemeldet (gemessen mit
    mcp 1.30.0, 06.12.2026). Ein TurnAbbruch irgendwo in der Gruppe gewinnt."""
    blaetter: list[BaseException] = []

    def sammle(e: BaseException) -> None:
        if isinstance(e, BaseExceptionGroup):
            for kind in e.exceptions:
                sammle(kind)
        else:
            blaetter.append(e)

    sammle(exc)
    for blatt in blaetter:
        if isinstance(blatt, TurnAbbruch):
            return blatt
    return blaetter[0] if blaetter else exc


def kappe_tool_ergebnis(text: str, grenze: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Zu lange Tool-Ausgaben kürzen — sichtbar, nicht heimlich."""
    if len(text) <= grenze:
        return text
    return text[:grenze] + f"\n…[gekürzt: {len(text)} Zeichen insgesamt]"


def repariere_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """History nach einem abgebrochenen Turn wieder gültig machen.

    Ein assistant-Turn mit tool_calls braucht zu JEDEM Call ein tool-Result —
    bricht die Runde vorher ab, lehnt der nächste Provider-Call die Nachricht
    ab und die Session wäre dauerhaft kaputt. Statt die Runde (und damit das
    Wissen um bereits ausgeführte Tools, etwa ein verschicktes send_task)
    wegzuwerfen, tragen wir die fehlenden Ergebnisse als "abgebrochen" nach.
    """
    beantwortet = {m.get("tool_call_id") for m in messages if m.get("role") == "tool"}
    out: list[dict[str, Any]] = []
    for m in messages:
        out.append(m)
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            if tc.get("id") in beantwortet:
                continue
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id"),
                    "name": tc.get("name"),
                    "content": "[Abgebrochen: Fehler im Orchestrator-Turn — Ergebnis "
                               "unbekannt, das Tool wurde ggf. bereits ausgeführt.]",
                }
            )
    return out


def provider_from_env() -> dict[str, Any]:
    """Provider-Konfiguration aus Umgebungsvariablen.

    ORCH_PROVIDER = ollama | anthropic (Default: anthropic).
    """
    provider = os.environ.get("ORCH_PROVIDER", "anthropic").lower()
    if provider == "ollama":
        return {
            "provider": "ollama",
            "base_url": os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
            "model": os.environ.get("OLLAMA_MODEL", "gpt-oss:120b-cloud"),
        }
    return {
        "provider": "anthropic",
        "model": os.environ.get("ORCH_MODEL", "claude-opus-4-8"),
    }


def needs_api_key(cfg: dict[str, Any]) -> bool:
    return cfg["provider"] == "anthropic"


def apply_settings(cfg: dict[str, Any], settings: dict[str, Any] | None) -> dict[str, Any]:
    """Dashboard-Settings über die Env-Defaults legen (Live-Modellwahl).

    Aktuell nur das Modell — der Provider bleibt env-bestimmt, damit Keys/Base-URL
    eine Wahrheit haben. Leeres `orch_model` = Env-Default.
    """
    model = (settings or {}).get("orch_model")
    if model:
        return {**cfg, "model": model}
    return cfg


# --- Reasoning-Stufe je Unterhaltung (Issue #80) ----------------------------
# Provider-neutral: cfg["reasoning"] ist "" (Standard des Providers) oder eine
# dieser Stufen. Erst beim Aufruf wird daraus `think` (Ollama) bzw. `effort`
# (Anthropic) — nichts Provider-Spezifisches in orchestrator_core/main.
REASONING_STUFEN = ("aus", "low", "medium", "high", "xhigh", "max")
_MODELL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,199}$")


def modell_ok(wert: Any) -> bool:
    return isinstance(wert, str) and bool(_MODELL_RE.match(wert))


def reasoning_ok(wert: Any) -> bool:
    return wert in REASONING_STUFEN


def _ollama_think(reasoning: str | None) -> Any:
    """Neutral → Ollamas `think`. None = Feld weglassen (Standard des Modells).

    Gemessen mit Ollama 0.40.19 (06.12.2026): `false` schaltet das Denken
    wirklich ab; `true` und Stufen-Texte werden angenommen — ob ein Modell
    die Stufen unterscheidet, entscheidet es selbst (gpt-oss tut es)."""
    if not reasoning:
        return None
    if reasoning == "aus":
        return False
    return {"xhigh": "high", "max": "high"}.get(reasoning, reasoning)


def _anthropic_effort(reasoning: str | None) -> str:
    """Neutral → `output_config.effort`. Standard bleibt `high` wie bisher;
    „aus" gibt es dort nicht (Denken lässt sich auf den aktuellen Modellen
    nicht abschalten) → die kleinste Stufe."""
    return {"": "high", "aus": "low"}.get(reasoning or "", reasoning or "high")


_faehigkeiten: dict[tuple[str, str], tuple[float, Any]] = {}
FAEHIGKEITEN_MERKEN_S = 600.0


def modell_faehigkeiten(cfg: dict[str, Any], modell: str) -> list[str] | None:
    """Was das Modell kann, soweit der Provider es verrät (best-effort, gemerkt).

    Ollama: `capabilities` aus /api/show (z. B. thinking, tools, vision).
    Anthropic: die unterstützten effort-Stufen aus der Models API, als
    `effort:<stufe>`. None = unbekannt (Fehler, kein Schlüssel) — dann bietet
    die Oberfläche alles an, was der Provider grundsätzlich kennt."""
    schluessel = (cfg["provider"] + "|" + str(cfg.get("base_url") or ""), modell)
    gemerkt = _faehigkeiten.get(schluessel)
    if gemerkt and time.monotonic() - gemerkt[0] < FAEHIGKEITEN_MERKEN_S:
        return gemerkt[1]
    wert: list[str] | None = None
    try:
        if cfg["provider"] == "ollama":
            req = urllib.request.Request(
                cfg["base_url"].rstrip("/") + "/api/show",
                data=json.dumps({"model": modell}).encode("utf-8"),
                headers={"content-type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                daten = json.loads(resp.read().decode("utf-8"))
            caps = daten.get("capabilities")
            wert = [str(c) for c in caps] if isinstance(caps, list) else None
        else:
            from anthropic import Anthropic

            effort = (Anthropic().models.retrieve(modell).capabilities or {}).get("effort") or {}
            if effort.get("supported"):
                wert = [f"effort:{s}" for s in ("low", "medium", "high", "xhigh", "max")
                        if (effort.get(s) or {}).get("supported")]
            else:
                wert = []
    except Exception:  # noqa: BLE001 — Auskunft ist optional, nie chat-blockierend
        wert = None
    _faehigkeiten[schluessel] = (time.monotonic(), wert)
    return wert


def reasoning_optionen(cfg: dict[str, Any], faehigkeiten: list[str] | None = None) -> list[str]:
    """Welche Stufen die Oberfläche für Provider + Modell anbietet."""
    if cfg["provider"] == "ollama":
        if faehigkeiten is not None and "thinking" not in faehigkeiten:
            return []
        return ["aus", "low", "medium", "high"]
    alle = ["low", "medium", "high", "xhigh", "max"]
    if faehigkeiten is None:
        return alle
    return [s for s in alle if f"effort:{s}" in faehigkeiten]


def list_models(cfg: dict[str, Any]) -> list[str]:
    """Verfügbare Modelle des aktiven Providers (best-effort, [] bei Fehler).

    Ollama: /api/tags (listet auch :cloud-Modelle). Anthropic: Models API
    (braucht den Schlüssel; ohne ihn [] wie bisher).
    """
    if cfg["provider"] != "ollama":
        try:
            from anthropic import Anthropic

            return sorted(m.id for m in Anthropic().models.list())
        except Exception:  # noqa: BLE001 — Listing ist optional
            return []
    try:
        req = urllib.request.Request(cfg["base_url"].rstrip("/") + "/api/tags")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return sorted(m["name"] for m in data.get("models", []) if m.get("name"))
    except Exception:  # noqa: BLE001 — Listing ist optional, nie chat-blockierend
        return []


# --- Ollama (Standardlib-HTTP) --------------------------------------------

def _ollama_messages(system: str, messages: list[dict]) -> list[dict]:
    out = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                msg["tool_calls"] = [
                    {"function": {"name": tc["name"], "arguments": tc["input"]}}
                    for tc in m["tool_calls"]
                ]
            out.append(msg)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_name": m.get("name"), "content": m["content"]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


def _ollama_tools(tools: list[dict]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t["input_schema"],
            },
        }
        for t in tools
    ]


class ProviderFehler(RuntimeError):
    """Der Provider hat abgelehnt — mit SEINER Begründung statt nur „HTTP 400"."""


def _ollama_post(cfg: dict, payload: dict) -> dict:
    req = urllib.request.Request(
        cfg["base_url"].rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=OLLAMA_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Ollama erklärt sich im Rumpf ({"error": "… was retired on …"}) — seit
        # das Modell je Unterhaltung wählbar ist, braucht der Mensch den Satz.
        roh = exc.read().decode("utf-8", errors="replace")[:500]
        try:
            text = str(json.loads(roh).get("error") or roh)
        except (json.JSONDecodeError, AttributeError):
            text = roh
        raise ProviderFehler(f"Ollama {exc.code}: {text.strip() or exc.reason}") from exc


def _ollama_call_sync(cfg: dict, system: str, messages: list[dict], tools: list[dict]) -> dict:
    payload = {
        "model": cfg["model"],
        "messages": _ollama_messages(system, messages),
        "tools": _ollama_tools(tools),
        "stream": False,
    }
    think = _ollama_think(cfg.get("reasoning"))
    ignoriert = False
    if think is not None:
        payload["think"] = think
    try:
        data = _ollama_post(cfg, payload)
    except ProviderFehler as exc:
        # Modell ohne Denk-Fähigkeit: nicht scheitern, sondern ohne den
        # Schalter laufen und es an der Antwort vermerken.
        if think is None or "does not support thinking" not in str(exc):
            raise
        payload.pop("think")
        ignoriert = True
        data = _ollama_post(cfg, payload)
    msg = data.get("message", {})
    tool_calls = []
    for tc in msg.get("tool_calls", []) or []:
        fn = tc.get("function", {})
        args = fn.get("arguments", {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        # Eindeutige ID statt Rundenzähler (Review N): "call_0" kollidierte
        # rundenübergreifend — repariere_history hielt einen offenen Call
        # dann fälschlich für beantwortet (Provider-Wechsel-Falle).
        tool_calls.append({"id": f"call_{uuid.uuid4().hex[:12]}",
                           "name": fn.get("name"), "input": args})
    ergebnis = {"text": msg.get("content") or "", "tool_calls": tool_calls}
    if ignoriert:
        ergebnis["reasoning_ignoriert"] = True
    return ergebnis


# --- Anthropic (SDK, lazy) -------------------------------------------------

def _anthropic_blocks(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in messages:
        if m["role"] == "user":
            out.append({"role": "user", "content": [{"type": "text", "text": m["content"]}]})
        elif m["role"] == "assistant":
            roh = m.get("_anthropic")
            if roh:
                # Unverändert zurückreichen: Thinking-Blöcke tragen eine
                # Signatur, die beim Neubau aus Text+tool_calls verloren ginge.
                out.append({"role": "assistant", "content": roh})
                continue
            blocks: list[dict] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls", []) or []:
                blocks.append(
                    {"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["input"]}
                )
            if not blocks:
                # Leere Assistant-Nachricht: die API lehnt sie ab und die
                # Session wäre ab da dauerhaft kaputt — lieber auslassen.
                continue
            out.append({"role": "assistant", "content": blocks})
        elif m["role"] == "tool":
            out.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                    ],
                }
            )
    return _verschmelze_user(out)


def _verschmelze_user(msgs: list[dict]) -> list[dict]:
    """Aufeinanderfolgende user-Nachrichten zu einer zusammenfassen.

    Tool-Ergebnisse sind in Anthropic-Form ebenfalls user-Nachrichten; nach
    einem abgebrochenen Turn (siehe main._reparierte_history) können ein
    tool_result und die nächste Nutzereingabe direkt aufeinander folgen.
    tool_result-Blöcke müssen dabei vorn stehen.
    """
    out: list[dict] = []
    for m in msgs:
        if out and m["role"] == "user" and out[-1]["role"] == "user":
            zusammen = list(out[-1]["content"]) + list(m["content"])
            zusammen.sort(key=lambda b: 0 if b.get("type") == "tool_result" else 1)
            out[-1] = {"role": "user", "content": zusammen}
        else:
            out.append(m)
    return out


_anthropic_client = None


async def _anthropic_call(cfg: dict, system: str, messages: list[dict], tools: list[dict]) -> dict:
    global _anthropic_client
    if _anthropic_client is None:
        from anthropic import AsyncAnthropic

        _anthropic_client = AsyncAnthropic()
    resp = await _anthropic_client.messages.create(
        model=cfg["model"],
        max_tokens=DEFAULT_MAX_TOKENS,
        thinking={"type": "adaptive"},
        output_config={"effort": _anthropic_effort(cfg.get("reasoning"))},
        # Cache-Punkt hinter System-Prompt + Tool-Liste: beides ist über eine
        # Session byte-stabil und fährt in jeder der bis zu 25 Runden erneut mit.
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        tools=tools,
        messages=_anthropic_blocks(messages),
    )
    text_parts, tool_calls = [], []
    for block in resp.content:
        if block.type == "text":
            text_parts.append(block.text)
        elif block.type == "tool_use":
            tool_calls.append({"id": block.id, "name": block.name, "input": block.input})
    if resp.stop_reason == "max_tokens" and not tool_calls:
        text_parts.append(
            f"\n[Abgeschnitten: Antwortlimit von {DEFAULT_MAX_TOKENS} Tokens erreicht.]"
        )
    return {
        "text": "\n".join(text_parts),
        "tool_calls": tool_calls,
        # Rohblöcke für die Fortsetzung aufheben (Thinking + Signatur).
        "raw": _rohbloecke(resp),
    }


def _rohbloecke(resp) -> list[dict] | None:
    """Anthropic-Content-Blöcke als JSON-taugliche Dicts (für die History)."""
    try:
        return [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
    except Exception:  # noqa: BLE001 — ohne Rohblöcke bauen wir sie eben neu
        return None


# --- Gemeinsamer Loop ------------------------------------------------------

async def _complete(cfg: dict, system: str, messages: list[dict], tools: list[dict]) -> dict:
    if cfg["provider"] == "ollama":
        return await asyncio.to_thread(_ollama_call_sync, cfg, system, messages, tools)
    return await _anthropic_call(cfg, system, messages, tools)


async def run_turn(
    cfg: dict,
    system: str,
    messages: list[dict],
    tools: list[dict],
    call_tool: Callable[[str, dict], Awaitable[str]],
) -> dict[str, Any]:
    """Eine Nutzer-Eingabe vollständig abarbeiten (inkl. aller Tool-Calls).

    `messages` wird in-place (neutral) fortgeschrieben. `call_tool(name, input)`
    führt ein Tool aus und liefert den Ergebnistext. Rückgabe:
    {"text": <Antwort>, "tool_calls": [{name, input}, ...]}.
    """
    texts: list[str] = []
    log: list[dict] = []
    # Womit die Antwort entstand (Issue #80) — steht an jeder Assistant-
    # Nachricht der History und im Ergebnis; die Provider-Übersetzer lesen
    # diese Felder nicht.
    herkunft: dict[str, Any] = {"modell": cfg.get("model") or "",
                                "reasoning": cfg.get("reasoning") or ""}
    for round_no in range(1, MAX_TOOL_ROUNDS + 1):
        result = await _complete(cfg, system, messages, tools)
        if result["text"]:
            texts.append(result["text"])
        if result.get("reasoning_ignoriert"):
            herkunft["reasoning_ignoriert"] = True
        eintrag = {
            "role": "assistant",
            "content": result["text"],
            "tool_calls": result["tool_calls"],
            **herkunft,
        }
        if result.get("raw"):
            eintrag["_anthropic"] = result["raw"]
        messages.append(eintrag)
        if not result["tool_calls"]:
            return {"text": "\n".join(texts), "tool_calls": log, **herkunft}
        # Letzte Runde: Tools nicht mehr ausführen, aber trotzdem tool_results
        # anhängen — sonst hinterlässt der Abbruch dangling tool_calls in der
        # History und der nächste Provider-Call (Anthropic) schlägt fehl.
        aborted = round_no == MAX_TOOL_ROUNDS
        for tc in result["tool_calls"]:
            log.append({"name": tc["name"], "input": tc["input"], "skipped": aborted})
            if aborted:
                output = (
                    f"Abgebrochen: Tool-Runden-Limit ({MAX_TOOL_ROUNDS}) erreicht — nicht ausgeführt."
                )
            else:
                try:
                    output = await call_tool(tc["name"], tc["input"] or {})
                except TurnAbbruch:
                    raise  # Nutzer-Abbruch ist KEIN Tool-Fehler (siehe Klasse)
                except Exception as exc:  # noqa: BLE001
                    # Ein gescheiterter Tool-Call beendet nicht den ganzen Turn:
                    # das Modell bekommt den Fehler als Ergebnis und kann darauf
                    # reagieren (anderes Tool, Rückfrage, Abbruch mit Erklärung).
                    output = f"[TOOL-FEHLER] {type(exc).__name__}: {exc}"
                    log[-1]["error"] = str(exc)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "name": tc["name"],
                    "content": kappe_tool_ergebnis(output),
                }
            )
    texts.append(f"[Abbruch: Tool-Runden-Limit ({MAX_TOOL_ROUNDS}) erreicht — Aufgabe evtl. unvollständig.]")
    return {"text": "\n".join(texts), "tool_calls": log, **herkunft}
