// Prüfstand: mountet einzelne Teile der Oberfläche OHNE Backend, Login oder
// Chat, damit sie sich in einem echten Browser prüfen lassen.
//
//   ?panel=workspace  (Default)  Fensteranordnung  -> tests/test_workspace_browser.cjs
//   ?panel=agenten               Agenten-Panel     -> tests/test_agents_browser.cjs
//   ?panel=maus                  Maus für App/Markieren (#68) -> tests/test_maus_browser.cjs
//   ?panel=erinnerungen          Erinnerungen an den Menschen (#70) -> tests/test_erinnerungen_browser.cjs
//   ?panel=banner                Rückfragen/Freigaben/Erinnerungen eingeklappt -> tests/test_banner_browser.cjs
//   ?panel=keybar                Tastenleiste      -> tests/test_keybar_browser.cjs
//   ?panel=leisten               Kopfleiste ☰/⏳ + Teilen-Dialog (27.12.2026) -> tests/test_leisten_browser.cjs
//   ?panel=skills                Skill-Bibliothek in den Einstellungen (Stufe B) -> tests/test_stufeb_browser.cjs
//   ?panel=sammelstelle          Sammelstelle + Runden-Einstellung (Stufe B)     -> tests/test_stufeb_browser.cjs
//   ?panel=wissen[&gast=1]       Wissensspeicher-Dialog (27.12.2026)            -> tests/test_wissen_browser.cjs
//   ?panel=terminal              xterm + Leiste    -> tests/test_terminal_browser.cjs
//   ?panel=dateien               Datei-Panel       -> tests/test_dateien_browser.cjs
//   ?panel=terminalfenster       Terminal verdoppeln -> tests/test_terminalfenster_browser.cjs
//   ?panel=schrift               Terminal-Schrift, Unicode 11, Mindestspalten -> tests/test_schrift_browser.cjs
//   ?panel=tastatur              Tastatur ohne Größenänderung -> tests/test_tastatur_browser.cjs
//   ?panel=langdruck             Langer Druck → Zeile/Absatz  -> tests/test_langdruck_browser.cjs
//   ?panel=link                  Links im Terminal (echtes Terminal.jsx) -> tests/test_link_browser.cjs
//   ?panel=fenster               Fenster ein-/ausblenden (#50) -> tests/test_fenster_browser.cjs
//   ?panel=container             Container-Fenster (#49)       -> tests/test_container_browser.cjs
//
// Temporäre Datei — gehört nicht in den Auslieferungs-Build.
import { createRoot } from "react-dom/client";
import AgentsPanel from "./components/AgentsPanel";
import FilesPanel from "./components/FilesPanel";
import GastAnsicht from "./components/GastAnsicht";
import BenutzerEinstellung from "./components/BenutzerEinstellung";
import KeyBar from "./components/KeyBar";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { Unicode11Addon } from "@xterm/addon-unicode11";
import "@xterm/xterm/css/xterm.css";
import { SCHRIFT_FAMILIE, schriftenLaden, schriftFuerSpalten } from "./termSchrift";
import { tastaturRahmen } from "./termTastatur";
import { langDruck, pufferZeileBei } from "./termLangdruck";
import { logischeZeilen, textBei } from "./termAbsatz";
import { fittenOhneSprung, wischScrollen } from "./termScroll";
import { imeEingabe } from "./termEingabe";
import { istSichtbar } from "./termVerbindung";
import Workspace from "./components/Workspace";
import TerminalPanel, { TerminalVorrat, useTerminalFenster } from "./components/TerminalPanel";
import { panelId } from "./terminalFenster";
import FensterMenue from "./components/FensterAuswahl";
import ContainerPanel from "./components/ContainerPanel";
import ConnectionsModal from "./components/ConnectionsModal";
import Chat from "./components/Chat";
import { LagebildKnopf } from "./components/Lagebild";
import Terminal from "./components/Terminal";
import { WachhaltenKnopf, WachhaltenEinstellung } from "./components/Wachhalten";
import { starteWachhalten } from "./wachhalten";
import { ausDrop } from "./ordnerUpload";
import { uploadEingang } from "./api";
import { DialogHost } from "./components/Dialog";
import ErinnerungenBanner, { ErinnerungenAbzeichen } from "./components/MeineErinnerungen";
import QuestionsBanner from "./components/QuestionsBanner";
import FreigabenBanner from "./components/FreigabenBanner";
import { LS_VERSTECKT, umschalten, versteckteLesen, versteckteText } from "./fensterSichtbar";
import { useEffect as useEffectP, useRef as useRefP, useState as useStateP } from "react";
import { mausSchalter, mausStandard, rechtsklickFuerBrowser } from "./termMaus";
import MausHinweis, { TerminalMausEinstellung } from "./components/MausHinweis";
import TopBar from "./components/TopBar";
import TeilenDialog from "./components/TeilenDialog";
import SkillsEinstellung from "./components/SkillsEinstellung";
import Sammelstelle from "./components/Sammelstelle";
import Wissen from "./components/Wissen";
import RundenEinstellung from "./components/RundenEinstellung";
import { abholen as teilenAbholen } from "./teilen";
import "./index.css";

const platzhalter = (name) => (
  <div className="p-2 text-xs text-slate-500">{name}</div>
);

// Ein echtes iframe, damit der Fokus-Test etwas zum Hineinklicken hat.
// KEIN autofocus: Sonst zieht der Rahmen den Fokus schon beim Laden zu sich,
// und der spätere Klick hinein ist gar kein Fokuswechsel mehr — der Test
// prüfte dann nichts.
const rahmen = (
  <iframe
    title="ext"
    className="h-full w-full flex-1 border-0 bg-white"
    srcDoc="<html><body style='margin:0;height:100vh;background:#123'><button id='drin' style='width:100%;height:100%'>VNC</button></body></html>"
  />
);

const panels = [
  { id: "dateien", title: "Dateien", body: platzhalter("Dateien") },
  { id: "chat", title: "Chat", body: platzhalter("Chat") },
  { id: "terminal", title: "Terminal", body: platzhalter("Terminal") },
  { id: "agenten", title: "Agenten", body: platzhalter("Agenten") },
  { id: "ext:vnc", title: "VNC", body: rahmen },
];

// --- Agenten-Panel gegen eine erfundene Mailbox (Issue #33) ----------------
// Statt eines echten Backends antwortet ein fetch-Doppel. Es liefert genau die
// Form, die /api/agents/{name}/tasks liefert — inklusive `messages` — und
// merkt sich POSTs, damit der Test das Archivieren nachweisen kann.
const nachrichten = [
  {
    id: "message-1",
    kind: "message",
    sender: "deverp",
    text: "Bericht liegt im Projektordner.",
    status: "pending",
    created_at: new Date().toISOString(),
  },
  {
    id: "question-1",
    kind: "question",
    sender: "erp",
    text: "Soll ich die alte Tabelle löschen?",
    status: "needs_confirm",
    created_at: new Date().toISOString(),
  },
];
window.__posts = [];
// Antwort mit Lauf-Daten des Watchers (Issues #37–#39): verweigerter Aufruf,
// Timeout, Sitzung zum Übernehmen — und in der Liste nur angeschnitten (#41).
const antwortMitLauf = {
  task_id: "task-9",
  status: "error",
  result: "angeschnitten…",
  gekuerzt: true,
  log: "[watcher] Timeout: 900s ohne Lebenszeichen",
  responded_at: new Date().toISOString(),
  lauf: {
    sitzung: "fortgesetzt",
    session_id: "9a2d20b8-b893-43c0-8867-a80963446b17",
    kontext: 84000,
    timeout: "Timeout: 900s ohne Lebenszeichen",
    fortsetzbar: true,
    verweigert: [{ tool: "Bash", eingabe: "cat /etc/shadow" }],
    // Reasoning-Stufe des Laufs (Issue #72)
    effort: "high",
    effort_quelle: "rolle",
    // Subagenten dieses Laufs (Issue #78)
    subagenten: { gestartet: 1, typen: { suche: 1 } },
    subagenten_modus: "bibliothek",
  },
  verbrauch: { total_cost_usd: 0.12, modelle: { "claude-opus-5-5": 0.08, "claude-haiku-5-5": 0.04 } },
};

// Inbox von PMNB029: ein wartender Task und einer, den ein Watcher vor elf
// Tagen beansprucht hat und der seither „in Arbeit" hängt (Issue #69).
const vorTagen = (n) => new Date(Date.now() - n * 86400000).toISOString();
const inboxPMNB = [
  // requeues: zwei verstummte Watcher-Läufe → Abzeichen „↩ 2/3" (#47)
  { task_id: "task-1", status: "pending", instruction: "bau das", requeues: 2 },
  { task_id: "task-haengt", status: "running", instruction: "seit Tagen in Arbeit",
    claim_von: "watcher", claimed_at: vorTagen(11.02), zuletzt_aktiv: vorTagen(11) },
];

// Am Kostendeckel angehalten (Issue #76): kein Fehlschlag, sondern fortsetzbar
const antwortBudget = {
  task_id: "task-teuer",
  status: "error",
  result: "Schritt eins ist fertig.",
  responded_at: new Date(Date.now() - 600000).toISOString(),
  lauf: { budget_erreicht: true, budget: 5, fortsetzbar: true,
          session_id: "11111111-2222-3333-4444-555555555555" },
};

// Dialog „Agent bearbeiten" (Issue #73): ein kleines Abbild des Servers —
// Überlagerung über den yaml-Stand, Prüfung des Modellnamens, Verlauf.
const einstYaml = { model: "opus", workdir: "/srv/arbeit", tools: ["inbox", "send_message"] };
const einstSchema = {
  description: { gruppe: "allgemein", art: "text" },
  workdir: { gruppe: "allgemein", art: "pfad" },
  model: { gruppe: "modell", art: "modell" },
  effort: { gruppe: "modell", art: "wahl", optionen: ["low", "medium", "high", "xhigh", "max"] },
  profil_auf_maschine: { gruppe: "modell", art: "bool", standard: false },
  modelle_erlaubt: { gruppe: "modell", art: "modell_liste" },
  permission_mode: { gruppe: "rechte", art: "wahl", optionen: ["plan", "default", "acceptEdits", "bypassPermissions"] },
  allowed_tools: { gruppe: "rechte", art: "tool_liste" },
  tools: { gruppe: "rechte", art: "mcp_tools" },
  subagenten: { gruppe: "rechte", art: "segment", optionen: ["aus", "bibliothek", "frei"] },
  subagenten_modell: { gruppe: "rechte", art: "modell" },
  automatik_timeout: { gruppe: "automatik", art: "ganzzahl", min: 60, standard: 7200 },
  resume: { gruppe: "automatik", art: "bool", standard: true },
  max_kosten_lauf: { gruppe: "kosten", art: "betrag" },
  max_kosten_lauf_modus: { gruppe: "kosten", art: "wahl", optionen: ["warnen", "stoppen"], standard: "warnen" },
  verbrauchsmeldung: { gruppe: "kosten", art: "bool", standard: true },
  // Issue #81: frische Sitzung im Handbetrieb
  frisch: { gruppe: "handbetrieb", art: "bool", standard: true },
  frisch_kontext: { gruppe: "handbetrieb", art: "ganzzahl", min: 10000, standard: 300000 },
  frisch_ruhe_min: { gruppe: "handbetrieb", art: "ganzzahl", min: 0, standard: 15 },
};
let einstOverlay = {};
const einstVerlauf = [];
const einstStand = () => ({
  agent: "PMNB029",
  typ: "ssh",
  felder: Object.fromEntries(
    Object.keys(einstSchema).map((f) => [
      f,
      f in einstOverlay
        ? { wert: einstOverlay[f], quelle: "dashboard", yaml: einstYaml[f] ?? null, wirkt: "lauf" }
        : f in einstYaml
          ? { wert: einstYaml[f], quelle: "yaml", yaml: einstYaml[f], wirkt: "lauf" }
          : { wert: null, quelle: "standard", yaml: null, wirkt: "lauf" },
    ]),
  ),
  schema: einstSchema,
  mcp_tools: ["inbox", "send_message", "remind", "send_task"],
  verlauf: [...einstVerlauf].reverse(),
  automatik_laeuft: true,
});
const einstWirksam = (o, f) => (f in o ? o[f] : (einstYaml[f] ?? null));
function einstSchreibe(neu, hinweis) {
  const felder = [...new Set([...Object.keys(einstOverlay), ...Object.keys(neu)])].filter(
    (f) => (f in einstOverlay) !== (f in neu) || JSON.stringify(einstOverlay[f]) !== JSON.stringify(neu[f]),
  );
  if (!felder.length) return;
  einstVerlauf.push({
    version: einstVerlauf.length + 1,
    zeit: new Date().toISOString(),
    wer: "dashboard",
    hinweis,
    vorher: { ...einstOverlay },
    aenderungen: felder.map((f) => ({
      feld: f, alt: einstWirksam(einstOverlay, f), neu: einstWirksam(neu, f),
      zurueckgesetzt: f in einstOverlay && !(f in neu),
    })),
  });
  einstOverlay = neu;
}

function fetchDoppel(url, opt = {}) {
  const json = (data) =>
    Promise.resolve({ ok: true, status: 200, json: async () => data });
  const abgelehnt = (detail) =>
    Promise.resolve({ ok: false, status: 400, json: async () => ({ detail }) });
  if (url.includes("/einstellungen") || url.endsWith("/profil/schreiben") || url.endsWith("/verbrauchsmeldung/einrichten")) {
    window.__einst = window.__einst || [];
    const body = opt.body ? JSON.parse(opt.body) : null;
    if (opt.method) window.__einst.push({ url, methode: opt.method, body });
    if (url.endsWith("/verbrauchsmeldung/einrichten"))
      return json({ pfad: "~/.claude/settings.json", unveraendert: false, an: true,
                    geschrieben: { "env.CLAUDE_CODE_ENABLE_TELEMETRY": "1" },
                    hinweis: "Gilt für Sitzungen, die ab jetzt gestartet werden — laufende Sitzungen melden erst nach einem Neustart." });
    if (url.endsWith("/profil/schreiben"))
      return json({ pfad: "~/.claude/settings.json", geschrieben: { model: "sonnet", effortLevel: "high" },
                    unveraendert: false, sicherung: "~/.claude/settings.json.dashboard-sicherung" });
    if (url.endsWith("/pruefe-workdir"))
      return json(body.pfad === "/srv/arbeit" ? { pfad: body.pfad, vorhanden: true, hinweis: "" }
        : { pfad: body.pfad, vorhanden: false, hinweis: "Das Verzeichnis gibt es auf der Maschine nicht." });
    if (url.endsWith("/zurueckrollen")) {
      const ziel = einstVerlauf.find((v) => v.version === body.version);
      einstSchreibe({ ...ziel.vorher }, `zurückgerollt auf den Stand vor Version ${body.version}`);
      return json(einstStand());
    }
    if (opt.method === "PUT") {
      if (/[^A-Za-z0-9._-]/.test(body.setzen?.model || ""))
        return abgelehnt("model: kein Modellname (Alias wie sonnet/opus/haiku oder die volle Modell-ID)");
      const neu = { ...einstOverlay, ...(body.setzen || {}) };
      for (const f of body.zuruecksetzen || []) delete neu[f];
      einstSchreibe(neu);
    }
    return json(einstStand());
  }
  // Gesundheit der Maschinen (Issue #77): drei Zeilen — eine gesunde Maschine,
  // eine, bei der niemand liest und ein Watcher-Task seit elf Tagen hängt,
  // und ein reines Postfach. `frisch=1` ist die Abfrage per SSH.
  if (url.startsWith("/api/gesundheit")) {
    window.__gesundheit = window.__gesundheit || [];
    window.__gesundheit.push(`${opt.method || "GET"} ${url}`);
    if (url.endsWith("/claude-update"))
      return json({ ok: true, ausgabe: "Claude Code ist aktuell (2.1.337)" });
    // Issue #82: Knopf „Frische Sitzung“ — der Helfer auf der Maschine startet
    if (url.endsWith("/frisch")) {
      window.__frisch = JSON.parse(opt.body || "{}");
      return json({ ok: true, grund: "Helfer gestartet — sobald die Sitzung frei ist, sichert sie ihren Stand, dann folgt /clear." });
    }
    if (url.includes("frisch=1")) window.__gesundheitGeprueft = true;
    const frisch = !!window.__gesundheitGeprueft;
    const gesund = { erreichbar: true, geprueft: new Date().toISOString(), claude: { pfad: "/home/dev/.local/bin/claude", version: "2.1.337" },
      auth: { angemeldet: true, art: "claude.ai", abo: "max", gilt_bis: "2099-01-01T00:00:00Z" }, tunnel: "ok", mcp_registriert: true };
    // Issue #82: Claude-Sitzungen — eine seit Tagen laufende große, eine kleine
    const sitzungen = {
      geprueft: new Date().toISOString(),
      liste: [
        { id: "5e551011-aaaa-4bbb-8ccc-000000000001", projekt: "/srv/arbeit/gehaeuse", start: "2026-11-24T08:00:00+01:00",
          alter_h: 312, kontext: 470000, modell: "claude-opus-5-5", kompaktierungen: 22, subagenten: 41, frei: true, ampel: "rot" },
        { id: "5e551011-aaaa-4bbb-8ccc-000000000002", projekt: "/srv/arbeit/doku", start: "2026-12-07T09:00:00+01:00",
          alter_h: 2, kontext: 42000, modell: "claude-sonnet-5-5", kompaktierungen: 0, subagenten: 0, frei: false, ampel: "gruen" },
      ],
    };
    const alt = { ...gesund, claude: { pfad: "/usr/local/bin/claude", version: "2.1.300" }, sitzungen };
    return json({
      hinweis: { an: false, stunden: 4 },
      sitzung_ampel: { gelb_kontext: 300000, gelb_h: 24, rot_kontext: 600000, rot_h: 72, push: false },
      agents: [
        { agent: "PMNB029", typ: "ssh", mcp_port: 9100, fern: frisch ? gesund : null,
          post: { arten: {}, offen: 0, aeltestes_min: null, in_arbeit: [] }, liest: { wer: "sitzung", aktiv_min: 2 },
          ampel: frisch ? { erreichbar: "gruen", claude: "gruen", angemeldet: "gruen", mcp: "gruen", liest: "gruen", aktivitaet: "grau", post: "gruen", sitzung: "grau" }
            : { erreichbar: "grau", claude: "grau", angemeldet: "grau", mcp: "grau", liest: "gruen", aktivitaet: "grau", post: "gruen", sitzung: "grau" } },
        { agent: "zabbix", typ: "ssh", mcp_port: 9101, fern: frisch ? alt : null,
          post: { arten: { task: 5, message: 2 }, offen: 7, aeltestes_min: 16 * 1440,
                  in_arbeit: [{ id: "task-haengt", von: "watcher", minuten: 11 * 1440, wartet_auf_antwort: false }] },
          liest: { wer: "niemand", aktiv_min: null },
          ampel: { erreichbar: frisch ? "gruen" : "grau", claude: frisch ? "gelb" : "grau", angemeldet: frisch ? "gruen" : "grau",
                   mcp: frisch ? "gruen" : "grau", liest: "rot", aktivitaet: "grau", post: "rot", sitzung: frisch ? "rot" : "grau" } },
        { agent: "orchestrator", typ: "postfach", mcp_port: null, fern: null,
          post: { arten: { message: 5 }, offen: 5, aeltestes_min: 100 * 1440, in_arbeit: [] }, liest: { wer: "niemand", aktiv_min: null },
          ampel: { erreichbar: "grau", claude: "grau", angemeldet: "grau", mcp: "grau", liest: "rot", aktivitaet: "grau", post: "rot", sitzung: "grau" } },
      ],
    });
  }
  if (opt.method === "POST") {
    window.__posts.push(url);
    if (url.endsWith("/requeue")) {
      const id = url.split("/").slice(-2)[0];
      const tk = inboxPMNB.find((x) => x.task_id === id);
      if (tk) Object.assign(tk, { status: "pending", claim_von: undefined, claimed_at: undefined, zuletzt_aktiv: undefined });
      return json({ requeued: id });
    }
    if (url.includes("/read")) {
      const id = url.split("/inbox/")[1].split("/")[0];
      const weg = nachrichten.findIndex((m) => m.id === id);
      if (weg >= 0) nachrichten.splice(weg, 1);
      return json({ archived: id });
    }
    return json({});
  }
  // Rollen-Dialog (Issue #72): eine gespeicherte Rolle, zwei Vorlagen — eine
  // davon heißt wie die gespeicherte und wird deshalb nicht mehr angeboten.
  if (url === "/api/rollen")
    return json({
      rollen: [{ name: "routine", beschreibung: "Nachläufe", model: "sonnet", effort: "medium", hat_prompt: true }],
      vorlagen: [
        { name: "routine", beschreibung: "Nachläufe", model: "sonnet", effort: "medium", text: "---\nmodel: sonnet\n---\nx\n" },
        { name: "doku", beschreibung: "Doku und Zusammenfassungen", model: "sonnet", effort: "low",
          text: "---\nbeschreibung: Doku und Zusammenfassungen\nmodel: sonnet\neffort: low\n---\nDu schreibst Dokumentation.\n" },
      ],
    });
  if (url === "/api/zeitplaene") return json({ plaene: [] });
  if (url === "/api/agents") return json({ agents: ["PMNB029", "erp"] });
  // Automatik an, reagiert aber nur auf Tasks → die zwei Nachrichten oben
  // bleiben liegen, und das Panel muss es sagen (Issue #36).
  if (url === "/api/automatik")
    return json({
      notaus: false,
      agents: {
        PMNB029: {
          gewuenscht: true, startbar: true, status: "an", detail: "", seit: null,
          log: [], gesperrt: false, weckt: ["task"], ungeweckt: 2,
        },
      },
    });
  // Ereignis-Log (Beobachtbarkeit): drei Einträge, einer mit Task
  if (url.startsWith("/api/agents/PMNB029/ereignisse")) {
    const frage = new URL(url, location.origin).searchParams;
    const probleme = frage.get("probleme") === "1";
    const ohneRoutine = frage.get("ohne_routine") === "1";
    const alle = [
      { zeit: new Date().toISOString(), art: "verweigert", schwere: "warnung", task_id: "task-9",
        text: "1 verweigerte Aufrufe: Bash", details: { anzahl: 1, werkzeuge: ["Bash"] } },
      { zeit: new Date(Date.now() - 60000).toISOString(), art: "sitzung", schwere: "warnung", task_id: "task-9",
        text: "neue Sitzung: Kontext 164k über Grenze 150k", details: { kontext_neustart: true } },
      { zeit: new Date(Date.now() - 120000).toISOString(), art: "lauf", schwere: "info", task_id: "task-9",
        text: "Lauf error · 6 min · 5k Tok · 0.12 $ · Kontext 164k", details: { dauer: 379 } },
      { zeit: new Date(Date.now() - 3600000).toISOString(), art: "watcher_start", schwere: "info", task_id: null,
        text: "Watcher gestartet (MCP :9100)", details: {} },
      // Routine (Issue #71): ohne „Routine zeigen" unsichtbar
      { zeit: new Date(Date.now() - 7200000).toISOString(), art: "pflege", schwere: "info", task_id: null,
        text: "gestern 23 alte Einträge archiviert", details: { anzahl: 23 } },
    ];
    const sichtbar = ohneRoutine ? alle.filter((e) => e.art !== "pflege") : alle;
    const eintraege = probleme ? sichtbar.filter((e) => e.schwere !== "info") : sichtbar;
    return json({ eintraege, mehr: false, gesamt: sichtbar.length, routine: 1 });
  }
  if (url.startsWith("/api/agents/erp/ereignisse"))
    return json({ eintraege: [], mehr: false, gesamt: 0 });
  // Einzelabruf der ungekürzten Antwort (Issue #41)
  if (url.startsWith("/api/agents/PMNB029/outbox/task-9"))
    return json({ ...antwortMitLauf, result: "VOLLER TEXT der Antwort", gekuerzt: undefined });
  if (url.startsWith("/api/agents/PMNB029/tasks"))
    return json({
      agent: "PMNB029",
      inbox: inboxPMNB.map((x) => ({ ...x })),
      // Was läuft (Issue #75): eine Sitzung hat sich gemeldet
      sitzungen: [{ projekt: "zeitalter", modell: "claude-opus-5-5", effort: "high", minuten: 5, quelle: "sitzung" }],
      profil: { model: "sonnet", effort: "medium" },
      // Verbrauch der Sitzungen von Hand (Issue #74), von Claude Code gemeldet
      sitzungsverbrauch: {
        heute: { tokens: 245000, kosten: 3.21, sitzungen: 2, aktiv_s: 5400 },
        tage: [3.21, 0, 1.5, 6.4, 0.2, 0, 2.0].map((k, i) => ({
          datum: new Date(Date.now() - i * 86400000).toISOString().slice(0, 10), tokens: k * 80000, kosten: k, sitzungen: k ? 1 : 0, aktiv_s: 0 })),
        modelle: [{ modell: "claude-opus-5-5", tokens: 900000, kosten: 12.1 }, { modell: "claude-haiku-5-5", tokens: 60000, kosten: 1.21 }],
        stufen: [{ effort: "high", kosten: 12.1 }, { effort: "low", kosten: 1.21 }],
        quellen: [{ quelle: "main", kosten: 12.9 }, { quelle: "subagent", kosten: 0.41 }],
        zuletzt: new Date().toISOString(),
      },
      outbox: [antwortMitLauf, antwortBudget],
      messages: nachrichten,
    });
  if (url.startsWith("/api/agents/erp/tasks"))
    return json({ agent: "erp", inbox: [], outbox: [], messages: [] });
  return json({});
}

// --- Datei-Panel: Austausch-Ordner je Maschine ------------------------------
// Drei Maschinen: erp (Ordner aus), deverp (Ordner an), notebook (Token, kein
// SSH). Das Doppel führt den Schalter-Zustand mit und schneidet jeden
// schreibenden Aufruf samt Body mit (window.__aufrufe).
const austauschStand = {
  erp: { moeglich: true, aktiv: false, ordner: null, pfad: null },
  deverp: { moeglich: true, aktiv: true, ordner: "austausch", pfad: "/home/u/austausch" },
  notebook: { moeglich: false, aktiv: false, ordner: null, pfad: null },
};
window.__aufrufe = [];

function fetchDoppelDateien(url, opt = {}) {
  const json = (data, status = 200) =>
    Promise.resolve({ ok: status < 400, status, json: async () => data });
  const methode = opt.method || "GET";
  const body = opt.body ? JSON.parse(opt.body) : null;
  if (methode !== "GET") window.__aufrufe.push({ url, methode, body });

  if (url === "/api/connections")
    return json({ connections: Object.keys(austauschStand).map((name) => ({ name })) });
  if (url === "/api/austausch" && methode === "GET")
    return json({
      maschinen: Object.entries(austauschStand).map(([name, e]) => ({ name, ...e })),
      max_mb: 200,
      standard_ordner: "austausch",
    });
  if (url === "/api/austausch/senden")
    return json({
      von: body.von,
      an: body.an,
      zugestellt: [
        { name: "export.csv", pfad: `/home/u/austausch/von-${body.von}/export.csv`, bytes: 1234 },
      ],
      fehler: [],
      gemeldet: true,
    });
  if (url.startsWith("/api/austausch/")) {
    const name = decodeURIComponent(url.split("/")[3]);
    if (methode === "DELETE") {
      austauschStand[name] = { ...austauschStand[name], aktiv: false, ordner: null, pfad: null };
      return json({ name, aktiv: false });
    }
    if ((body.ordner || "").includes(".."))
      return json({ detail: "»..« ist im Ordner-Pfad nicht erlaubt" }, 400);
    const ordner = body.ordner || "austausch";
    austauschStand[name] = { moeglich: true, aktiv: true, ordner, pfad: `/home/u/${ordner}` };
    return json({ name, aktiv: true, ordner, pfad: `/home/u/${ordner}` });
  }
  // Suche (Issue #45): Namen bzw. Inhalt, beides ab /home/u
  if (url.includes("/suche?")) {
    const sp = new URL(url, location.origin).searchParams;
    const q = sp.get("q") || "";
    window.__aufrufe.push({ url: url.split("?")[0], methode: "GET", body: { q, inhalt: sp.get("inhalt"), path: sp.get("path") } });
    if (sp.get("inhalt") === "1")
      return json({
        path: "/home/u", q, inhalt: true, gekuerzt: false, dauer: 0.1,
        treffer: [{ name: "fehler.log", path: "/home/u/projekt/logs/fehler.log", type: "file",
                    size: null, zeile: 2, text: "Hier steht ein Fehler-String" }],
      });
    return json({
      path: "/home/u", q, inhalt: false, gekuerzt: true, dauer: 0.1,
      treffer: [
        { name: "logs", path: "/home/u/projekt/logs", type: "dir", size: null },
        { name: "fehler.log", path: "/home/u/projekt/logs/fehler.log", type: "file", size: 36 },
      ],
    });
  }
  if (url.startsWith("/api/files")) return json({ path: "", entries: [] });
  if (url.startsWith("/api/remote/")) {
    const pfad = new URL(url, location.origin).searchParams.get("path") || "/home/u";
    if (pfad !== "/home/u") return json({ path: pfad, parent: "/home/u", entries: [] });
    return json({
      path: "/home/u",
      parent: "/home",
      entries: [
        { name: "projekt", path: "/home/u/projekt", type: "dir", size: null },
        { name: "export.csv", path: "/home/u/export.csv", type: "file", size: 1234 },
        { name: "riesig.iso", path: "/home/u/riesig.iso", type: "file", size: 300 * 1024 * 1024 },
      ],
    });
  }
  return json({});
}

const welches = new URLSearchParams(location.search).get("panel");
if (welches === "terminal") {
  // Echtes xterm in DERSELBEN Schachtelung wie Terminal.jsx (h-full flex-col →
  // relative min-h-0 flex-1 → ref-div h-full), darunter die Tastenleiste.
  // Gefüllt mit Verlauf, damit es etwas zu scrollen gibt.
  const wurzel = document.getElementById("root");
  createRoot(wurzel).render(
    <div className="flex h-[var(--app-h,100dvh)] w-full flex-col">
      <div className="relative min-h-0 w-full flex-1">
        <div id="termhost" className="h-full w-full" />
      </div>
      <KeyBar mods={{}} onToggleMod={() => {}} onKey={() => {}} onCopyMode={() => {}}
        onTextMode={() => {}} onSchrift={() => {}} onTastatur={() => {}} />
    </div>,
  );
  setTimeout(() => {
    const term = new XTerm({ fontSize: 13, theme: { background: "#1e293b" }, cursorBlink: true });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(document.getElementById("termhost"));
    fit.fit();
    for (let i = 1; i <= 300; i++) term.writeln(`Zeile ${i} — Ausgabe im Verlauf`);
    // Dieselben zwei Handgriffe wie in Terminal.jsx — der Test prüft damit den
    // Code, der auch produktiv läuft, nicht eine Nachbildung.
    if (!new URLSearchParams(location.search).has("roh")) {
      wischScrollen(term);
      window.__ime = imeEingabe(term);
    }
    window.__term = term;
    // Was xterm an die ANWENDUNG schickt (Maus-Reports, Pfeiltasten): der
    // TUI-Test liest hier mit, statt eine echte PTY zu brauchen.
    window.__daten = [];
    term.onData((d) => window.__daten.push(d));
    // Sichtbarkeits-Wächter wie in Terminal.jsx (termVerbindung.js, Befund 1):
    // ausgeblendet wird nicht gefittet — der Test versteckt den Host per
    // display:none und prüft, dass die Spalten stehen bleiben.
    const host = document.getElementById("termhost");
    window.__fit = () => {
      if (!istSichtbar(host)) return false;
      fittenOhneSprung(term, () => fit.fit());
      return true;
    };
    window.__fitRoh = () => fit.fit();
    window.__fitVorschlag = () => fit.proposeDimensions(); // was das FitAddon roh messen würde
    window.__verstecken = (ja) => {
      host.parentElement.style.display = ja ? "none" : "";
    };
  }, 0);
} else if (welches === "schrift") {
  // Dieselbe Terminal-Konfiguration wie Terminal.jsx (Schrift, Unicode 11,
  // Mindestspalten am Handy), dazu die Zeilen einer Claude-Code-Mehrfachfrage.
  const wurzel = document.getElementById("root");
  wurzel.innerHTML = '<div id="termhost" style="height:100dvh;width:100%"></div>';
  const start = Number(new URLSearchParams(location.search).get("groesse") || 16);
  const term = new XTerm({ fontSize: start, fontFamily: SCHRIFT_FAMILIE, allowProposedApi: true, theme: { background: "#1e293b" } });
  const fit = new FitAddon();
  term.loadAddon(fit);
  term.loadAddon(new Unicode11Addon());
  term.unicode.activeVersion = "11";
  term.open(document.getElementById("termhost"));
  const spaltenBei = (g) => {
    const vorher = term.options.fontSize;
    term.options.fontSize = g;
    const cols = fit.proposeDimensions()?.cols;
    term.options.fontSize = vorher;
    return cols ?? Infinity;
  };
  window.__term = term;
  window.__bereit = schriftenLaden(start).then((geladen) => {
    term.options.fontFamily = SCHRIFT_FAMILIE;
    const vorher = spaltenBei(start);
    term.options.fontSize = schriftFuerSpalten(start, spaltenBei, undefined, 9);
    fit.fit();
    term.write("\x1b[2J\x1b[H");
    term.writeln("← \x1b[7m☐ Test 1\x1b[0m  ☒ Test 2  ☐ Test 3  ✔ Submit →");
    term.writeln("");
    term.writeln("❯ 1. Erste Option mit längerem Text");
    term.writeln("  2. [✔] Alpha   3. [ ] Beta");
    term.writeln("⏵⏵ auto mode on · ✻ ◐ ⏺ ⎿ ⧉");
    term.writeln("╭──────────╮");
    term.writeln("│ Rahmen   │");
    term.writeln("╰──────────╯");
    return {
      geladen,
      monoGeladen: document.fonts.check(`${start}px "Terminal Mono"`),
      symboleGeladen: document.fonts.check(`${start}px "Terminal Symbole"`, "⏵"),
      unicode: term.unicode.activeVersion,
      spaltenVorher: vorher,
      groesse: term.options.fontSize,
      spalten: term.cols,
      breiteHaken: term.unicode.getStringCellWidth ? term.unicode.getStringCellWidth("✔☒⏺") : null,
    };
  });
} else if (welches === "tastatur") {
  // Tastatur auf/zu ohne echtes Handy: die Hülle wird kleiner gestellt, ein
  // Schalter ersetzt viewport.js. Gezählt wird jede Größenänderung von xterm
  // (das wäre ein resize an die Gegenseite = Neuzeichnen von Claude Code).
  const wurzel = document.getElementById("root");
  wurzel.innerHTML = '<div id="huelle" style="position:relative;height:700px;width:100%"><div id="termhost" style="height:100%;width:100%"></div></div>';
  const huelle = document.getElementById("huelle");
  const host = document.getElementById("termhost");
  const term = new XTerm({ fontSize: 13, theme: { background: "#1e293b" } });
  const fit = new FitAddon();
  term.loadAddon(fit);
  term.open(host);
  let offen = false;
  const roh = new URLSearchParams(location.search).has("roh");
  const rahmen = roh ? null : tastaturRahmen(host, term, () => offen);
  if (rahmen) term.onCursorMove(() => rahmen.nachfuehren());
  window.__groessen = 0;
  term.onResize(() => window.__groessen++);
  const neuMessen = () => { rahmen?.anwenden(); fit.fit(); };
  neuMessen();
  for (let i = 1; i <= 120; i++) term.writeln(`Zeile ${i}`);
  term.write("❯ Eingabe");
  window.__term = term;
  window.__tastatur = (auf) => new Promise((fertig) => {
    offen = auf;
    huelle.style.height = auf ? "300px" : "700px";
    neuMessen();
    setTimeout(() => {
      const zelle = host.querySelector(".xterm-screen").clientHeight / term.rows;
      const cursorOben = host.getBoundingClientRect().top + term.buffer.active.cursorY * zelle;
      const h = huelle.getBoundingClientRect();
      fertig({ zeilen: term.rows, groessen: window.__groessen, cursorSichtbar: cursorOben >= h.top && cursorOben + zelle <= h.bottom + 1 });
    }, 100);
  });
} else if (welches === "link") {
  // Links im Terminal (20.12.2026): das ECHTE Terminal.jsx, die Gegenstelle
  // ist ein nachgebauter WebSocket, der beim Öffnen eine Claude-Code-artige
  // Ausgabe schickt — mit &maus vorher die Maus-Modi wie tmux (`mouse on`).
  // &freigabe: der Projekt-Status meldet die Auto-Modus-Frage (27.12.2026)
  const mitFreigabe = new URLSearchParams(location.search).has("freigabe");
  window.fetch = (url) =>
    Promise.resolve({ ok: true, status: 200, text: async () => "",
      json: async () => (mitFreigabe && String(url).startsWith("/api/projektstatus")
        ? { status: { server: { test: { zustand: "wartet", text: "Run anyway? … ctrl+x y this session", seit: 1, freigabe: "ctrlx" } } } }
        : {}) });
  class GegenWS {
    constructor() {
      this.readyState = 0;
      window.__ws = this;
      window.__gesendet = [];
      setTimeout(() => {
        this.readyState = 1;
        this.onopen?.();
        const maus = new URLSearchParams(location.search).has("maus") ? "\x1b[?1000h\x1b[?1002h\x1b[?1006h" : "";
        // Breite aus der ersten Größenmeldung: die lange Adresse bricht wie bei
        // Claude Code GENAU am Rand um (harter Wechsel + zwei Leerzeichen)
        const gr = window.__gesendet.map((x) => JSON.parse(x)).find((x) => x.type === "resize");
        const cols = gr?.cols || 40;
        const lang = "⏺ Doku: https://example.com/doku/" + "abcdefghij".repeat(20);
        const stuecke = [lang.slice(0, cols - 1)];
        for (let i = cols - 1; i < lang.length; i += cols - 3) stuecke.push("  " + lang.slice(i, i + cols - 3));
        const letzt = stuecke.pop();
        window.__langeAdresse = "https://example.com/doku/" + "abcdefghij".repeat(20) + "/ende";
        const zeilen = [];
        for (let i = 1; i <= 40; i++) zeilen.push(`Verlauf ${i}`);
        zeilen.push("", "⏺ Fertig. Der PR liegt hier:", "  https://github.com/b/p/pull/42", "",
          ...stuecke, letzt + "/ende", "  und noch Text", "", "> ");
        this.onmessage?.({ data: maus + zeilen.join("\r\n") });
      }, 50);
    }
    send(d) {
      window.__gesendet.push(d);
    }
    close() {
      this.readyState = 3;
    }
  }
  GegenWS.OPEN = 1;
  window.WebSocket = GegenWS;
  createRoot(document.getElementById("root")).render(
    <div className="h-[100dvh] w-full">
      <Terminal name="server" sid="p:test" />
    </div>,
  );
} else if (welches === "langdruck") {
  // Echtes xterm mit Claude-Code-artigem Inhalt, Wischen (termScroll.js) UND
  // langer Druck (termLangdruck.js) an derselben Wurzel wie in Terminal.jsx.
  const wurzel = document.getElementById("root");
  wurzel.innerHTML = '<div id="termhost" style="height:100dvh;width:100%"></div>';
  const host = document.getElementById("termhost");
  const term = new XTerm({ fontSize: 13, theme: { background: "#1e293b" } });
  const fit = new FitAddon();
  term.loadAddon(fit);
  term.open(host);
  fit.fit();
  for (let i = 1; i <= 80; i++) term.writeln(`Verlauf ${i}`);
  term.writeln("");
  term.writeln("> zeig mir den Befehl");
  term.writeln("");
  term.writeln("● Hier ist der Befehl, mit dem du die App baust und installierst:");
  term.writeln("  ./kapsel/bauen.sh install");
  term.writeln("");
  term.write("> ");
  wischScrollen(term);
  window.__treffer = [];
  langDruck(host, ({ y }) => {
    const zeile = pufferZeileBei(term, y);
    window.__treffer.push(zeile >= 0 ? textBei(logischeZeilen(term.buffer.active), zeile) : null);
  });
  // Bildschirm-Y der Mitte einer Zeile, die `text` enthält
  window.__yVon = (text) => {
    const buf = term.buffer.active;
    for (let i = 0; i < buf.length; i++) {
      if (buf.getLine(i)?.translateToString(true).includes(text)) {
        const r = host.querySelector(".xterm-screen").getBoundingClientRect();
        return r.top + (i - buf.viewportY + 0.5) * (r.height / term.rows);
      }
    }
    return null;
  };
  window.__term = term;
} else if (welches === "maus") {
  // Issue #68: echtes xterm + Schalter (termMaus.js) + Hinweis + Tastenleiste
  // + Einstellungs-Abschnitt — verdrahtet wie in Terminal.jsx.
  function MausStand() {
    const hostRef = useRefP(null);
    const mausRef = useRefP(null);
    const [captured, setCaptured] = useStateP(false);
    const [appWill, setAppWill] = useStateP(false);
    const [modus, setModus] = useStateP(mausStandard);
    useEffectP(() => {
      const term = new XTerm({ fontSize: 13, theme: { background: "#1e293b" } });
      const fit = new FitAddon();
      term.loadAddon(fit);
      term.open(hostRef.current);
      const rechtsklickAb = rechtsklickFuerBrowser(hostRef.current);
      fit.fit();
      const lese = () => setCaptured(term.element.classList.contains("enable-mouse-events"));
      const obs = new MutationObserver(lese);
      obs.observe(term.element, { attributes: true, attributeFilter: ["class"] });
      window.__gesendet = [];
      window.__radGesperrt = [];
      term.onData((d) => window.__gesendet.push(d));
      const maus = mausSchalter(term, {
        modus,
        onWunsch: setAppWill,
        onRadGesperrt: (i) => window.__radGesperrt.push(i),
        // ?tmux = wie ein Projekt-Terminal (tmux blättert 5 Zeilen je Meldung)
        radZeilen: new URLSearchParams(location.search).has("tmux") ? 5 : 1,
      });
      mausRef.current = maus;
      // Wischen wie in Terminal.jsx: der Fingerweg wird zum Mausrad
      const wisch = wischScrollen(term);
      window.__term = term;
      window.__maus = maus;
      for (let i = 1; i <= 12; i++) term.writeln(`Zeile ${i} mit etwas Text zum Markieren`);
      return () => {
        obs.disconnect();
        rechtsklickAb();
        wisch();
        maus.dispose();
        term.dispose();
      };
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    const umschalten = () => {
      const neu = modus === "app" ? "markieren" : "app";
      setModus(neu);
      mausRef.current.setze(neu);
    };
    return (
      <div className="flex h-dvh flex-col bg-slate-800">
        <div className="relative min-h-0 flex-1">
          <div ref={hostRef} className="h-full w-full" />
          <MausHinweis captured={captured} appWill={appWill} modus={modus} verdeckt={false} />
        </div>
        <KeyBar
          mods={{}}
          onToggleMod={() => {}}
          onKey={() => {}}
          onCopyMode={() => {}}
          mausModus={modus}
          onMaus={umschalten}
        />
        <div className="bg-white p-2 text-sm">
          <TerminalMausEinstellung />
        </div>
      </div>
    );
  }
  createRoot(document.getElementById("root")).render(<MausStand />);
} else if (welches === "keybar") {
  // Die Leiste allein, mit allen Knöpfen wie im Terminal — geprüft wird, ob
  // sie sich am Handy waagerecht wischen lässt (sie ist breiter als jedes
  // Telefon).
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col justify-end bg-slate-800">
      <KeyBar
        mods={{}}
        onToggleMod={() => {}}
        onKey={() => {}}
        onCopyMode={() => {}}
        onTextMode={() => {}}
        onSchrift={() => {}}
        onTastatur={() => {}}
        onAnhang={() => {}}
        onMaus={() => {}}
        onSchnell={() => {}}
      />
    </div>,
  );
} else if (welches === "ordner") {
  // Ordner hochladen (Issue #84): Datei-Panel (Workspace) + Chat. XHR (der
  // Upload-Weg) und fetch sind nachgebaut; window.__uploads schneidet jeden
  // Upload mit (URL + Größe), window.__vorhanden steuert, was „es schon
  // gibt", window.__drop(selektor, baum) spielt ein Drag & Drop mit Ordnern
  // über webkitGetAsEntry nach (readEntries liefert in Zweierstücken, wie
  // Chrome in Stücken liefert).
  window.__uploads = [];
  window.__vorhanden = [];
  window.__aufrufe = [];
  class XhrDoppel {
    constructor() {
      this.upload = {};
      this.status = 0;
      this.responseText = "";
    }
    open(m, url) {
      this.url = url;
    }
    setRequestHeader() {}
    abort() {
      this.onabort?.();
    }
    send(datei) {
      const q = new URL(this.url, location.origin).searchParams;
      window.__uploads.push({ url: this.url, path: q.get("path"), relpath: q.get("relpath"),
        name: q.get("name") || q.get("datei"), vorhanden: q.get("vorhanden"), size: datei.size });
      setTimeout(() => {
        this.upload.onprogress?.({ loaded: datei.size });
        if ((q.get("relpath") || "").includes("kaputt")) {
          this.status = 502;
          this.responseText = JSON.stringify({ detail: "Platte voll" });
        } else {
          this.status = 200;
          const eingang = this.url.includes("/eingang?");
          const ziel = eingang
            ? `/home/u/.agent-dashboard/eingang/heute/${q.get("datei")}`
            : [q.get("path"), q.get("relpath") || q.get("name")].filter(Boolean).join("/");
          // der Eingang (#53) nennt `name`, der Ordner-Upload nicht
          this.responseText = JSON.stringify({ saved: [{ path: ziel, size: datei.size, ...(eingang ? { name: q.get("datei") } : {}) }], uebersprungen: [] });
        }
        this.onload?.();
      }, 5);
    }
  }
  window.XMLHttpRequest = XhrDoppel;
  window.fetch = (url, opt = {}) => {
    const json = (data, status = 200) => Promise.resolve({ ok: status < 400, status, body: null, json: async () => data });
    const methode = opt.method || "GET";
    const body = opt.body && typeof opt.body === "string" ? JSON.parse(opt.body) : null;
    const pfad = String(url).split("?")[0];
    window.__aufrufe.push({ url: String(url), pfad, methode, body });
    if (pfad === "/api/upload/grenze") return json({ max_mb: 1 });
    if (pfad === "/api/files/vorhanden") return json({ vorhanden: body.namen.filter((n) => window.__vorhanden.includes(n)) });
    if (pfad === "/api/files")
      return json({ path: "", entries: [{ name: "projekt", path: "projekt", type: "dir", size: null }] });
    if (pfad === "/api/connections") return json({ connections: [] });
    if (pfad === "/api/austausch") return json({ maschinen: [], max_mb: 200, standard_ordner: "austausch" });
    if (pfad === "/api/chat/sessions") return json({ sessions: [] });
    if (pfad === "/api/chat/einstellung")
      return json({ art: "", art_fest: false, leitstand: { an: false }, provider: "ollama", standard_modell: "m",
        modelle: ["m"], model: "", reasoning: "", wirksam: "m", stufen: [], stufen_bekannt: true });
    if (pfad === "/api/chat/stream") return json({ detail: "Prüfstand: kein Chat" }, 500);
    if (pfad.endsWith("/eingang-ordner")) {
      const name = new URL(String(url), location.origin).searchParams.get("ordner");
      const p = `/home/u/.agent-dashboard/eingang/heute/${name}-2`;
      return json({ path: p, anzeige: p, name: `${name}-2` });
    }
    return json({});
  };
  // Terminal-Weg (#53/#84) ohne xterm: dieselbe Funktion, die Terminal.jsx ruft
  window.__eingang = (baum) =>
    new Promise((ok) => {
      const z = document.createElement("div");
      document.body.appendChild(z);
      z.addEventListener("drop", (e) => ausDrop(e.dataTransfer).then((l) => uploadEingang("werkstatt", l)).then(ok));
      z.id = "eingangziel";
      window.__drop("#eingangziel", baum);
    });
  const eintrag = (name, inhalt) =>
    typeof inhalt === "object" && !(inhalt instanceof Uint8Array)
      ? {
          isFile: false, isDirectory: true, name,
          createReader() {
            const kinder = Object.entries(inhalt).map(([n, i]) => eintrag(n, i));
            let pos = 0;
            return { readEntries(ok) { setTimeout(() => { ok(kinder.slice(pos, pos + 2)); pos += 2; }, 0); } };
          },
        }
      : {
          isFile: true, isDirectory: false, name,
          file(ok) { ok(new File([inhalt], name)); },
        };
  window.__drop = (selektor, baum) => {
    const ziel = document.querySelector(selektor);
    const items = Object.entries(baum).map(([n, i]) => ({ kind: "file", webkitGetAsEntry: () => eintrag(n, i) }));
    const dt = { types: ["Files"], items, files: [] };
    for (const art of ["dragover", "drop"]) {
      const ev = new Event(art, { bubbles: true, cancelable: true });
      Object.defineProperty(ev, "dataTransfer", { value: dt });
      ziel.dispatchEvent(ev);
    }
  };
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <div className="flex min-h-0 flex-1 flex-col border-b"><FilesPanel refreshKey={0} onOpenFile={() => {}} /></div>
      <div className="flex min-h-0 flex-1 flex-col"><Chat sessionId={null} setSessionId={() => {}} onActivity={() => {}} onDone={() => {}} /></div>
      <DialogHost />
    </div>,
  );
} else if (welches === "dateien") {
  window.fetch = fetchDoppelDateien;
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <FilesPanel refreshKey={0} onOpenFile={(f) => window.__aufrufe.push({ url: "editor", methode: "OPEN", body: f })} />
    </div>,
  );
} else if (welches === "terminalfenster") {
  // Terminal-Panel verdoppeln: echte Panels, echter Fenster-Manager, aber ein
  // fetch-Doppel statt Backend. Zwei Verbindungen; auf "server" laufen schon
  // zwei Sessions (main und 2). Die Terminals selbst bekommen keine
  // WebSocket-Gegenstelle — geprüft werden Fenster und Tabs, nicht xterm.
  window.fetch = (url) => {
    const json = (data) => Promise.resolve({ ok: true, status: 200, json: async () => data });
    if (String(url).startsWith("/api/connections"))
      return json({ connections: [
        { name: "server", user: "u", host: "h1" },
        { name: "werkstatt", user: "u", host: "h2" },
      ] });
    if (String(url).startsWith("/api/ssh/sessions"))
      return json({ sessions: [{ name: "server", sid: "main" }, { name: "server", sid: "2" }] });
    // Projekt-Terminals (11.10.2026): nur werkstatt hat welche.
    // F14: Konto des Projekts zeitalter — steht seit 19.12.2026 im Tab
    if (/^\/api\/projekte\/[^/]+\/[^/]+\/konto/.test(String(url))) {
      const firma = { id: "konto2", name: "Firma", farbe: "lila" };
      return json({ soll: firma, ist: firma });
    }
    // Projekt-Status (27.12.2026): bot wartet auf eine Antwort, zeitalter arbeitet
    if (String(url).startsWith("/api/projektstatus/sichtbar")) {
      (window.__sichtbar = window.__sichtbar || []).push(url);
      return json({ ok: true });
    }
    if (String(url).startsWith("/api/projektstatus"))
      return json({ status: { werkstatt: {
        bot: { zustand: "wartet", text: "Tee oder Kaffee?\n❯ 1. Tee\n  2. Kaffee", seit: 1 },
        zeitalter: { zustand: "arbeitet", text: "", seit: 2 },
      } } });
    if (String(url).startsWith("/api/projekte"))
      return json({ projekte: { werkstatt: [
        { name: "zeitalter", pfad: "/home/u/zeitalter", befehl: "claude --continue" },
        { name: "bot", pfad: "/home/u/bot", befehl: "claude" },
        // &viele: 19 Projekte wie im Echtbetrieb (Liste am Handy scrollen)
        ...(new URLSearchParams(location.search).has("viele")
          ? Array.from({ length: 17 }, (_, i) => ({
              name: i === 10 ? "videolader" : `projekt-${i + 3}`,
              pfad: `/home/u/ein/ziemlich/langer/pfad/projekt-${i + 3}`,
              befehl: "claude --continue",
            }))
          : []),
      ] } });
    // „Was läuft" (Issue #75): im Projekt zeitalter hat sich eine Sitzung gemeldet.
    if (String(url).startsWith("/api/sitzungen"))
      return json({ agents: { werkstatt: { sitzungen: [
        { projekt: "/home/u/zeitalter", modell: "claude-opus-5-5", effort: "high" },
      ] } } });
    return json({});
  };
  function Stand() {
    const fenster = useTerminalFenster();
    return (
      <TerminalVorrat fenster={fenster}>
        <div className="flex h-dvh flex-col">
          <Workspace
            tab="terminal"
            viewMode="windows"
            panels={[
              { id: "dateien", title: "Dateien", body: platzhalter("Dateien") },
              { id: "chat", title: "Chat", body: platzhalter("Chat") },
              ...fenster.map((n) => ({
                id: panelId(n),
                title: n === 1 ? "Terminal" : `Terminal ${n}`,
                body: <TerminalPanel n={n} />,
              })),
              { id: "agenten", title: "Agenten", body: platzhalter("Agenten") },
            ]}
          />
        </div>
      </TerminalVorrat>
    );
  }
  createRoot(document.getElementById("root")).render(<Stand />);
} else if (welches === "fenster") {
  // Fenster ein-/ausblenden (Issue #50): Hakenmenü + Workspace wie in App.jsx,
  // Sichtbarkeit im localStorage. Jedes Panel zählt seine Mounts mit — der
  // Test weist damit nach, dass Ausblenden NICHT unmountet.
  window.__mounts = {};
  function Zaehler({ name }) {
    useEffectP(() => {
      window.__mounts[name] = (window.__mounts[name] || 0) + 1;
    }, []);
    return platzhalter(name);
  }
  function Stand() {
    const [versteckt, setVersteckt] = useStateP(() =>
      versteckteLesen(localStorage.getItem(LS_VERSTECKT)),
    );
    useEffectP(() => localStorage.setItem(LS_VERSTECKT, versteckteText(versteckt)), [versteckt]);
    const liste = panels.map((p) => ({ ...p, body: <Zaehler name={p.id} /> }));
    const ids = liste.map((p) => p.id);
    return (
      <div className="flex h-dvh flex-col">
        <div className="flex justify-end gap-2 border-b p-1">
          <button data-ansichten onClick={() => window.dispatchEvent(new Event("workspace:views"))}>
            Ansichten
          </button>
          <FensterMenue
            fenster={liste.map(({ id, title }) => ({ id, title }))}
            versteckt={versteckt}
            onUmschalten={(id) => setVersteckt((v) => umschalten(v, id, ids))}
          />
        </div>
        <Workspace
          tab="chat"
          viewMode="windows"
          panels={liste}
          versteckt={versteckt}
          onVerstecktSetzen={setVersteckt}
        />
      </div>
    );
  }
  createRoot(document.getElementById("root")).render(<Stand />);
} else if (welches === "container") {
  // Container-Fenster (Issue #49) gegen ein fetch-Doppel: zwei Rechner, auf
  // "server" Docker, auf "pve" Proxmox mit LXC + VM. Aufgerufene URLs landen
  // in window.__abrufe, "terminal:oeffnen" in window.__shells.
  window.__abrufe = [];
  window.__shells = [];
  window.addEventListener("terminal:oeffnen", (e) => window.__shells.push(e.detail));
  const antw = (d, status = 200) =>
    Promise.resolve(new Response(JSON.stringify(d), { status, headers: { "Content-Type": "application/json" } }));
  const LISTEN = {
    server: {
      container: [
        { quelle: "docker", id: "nginx", name: "nginx", image: "nginx:1.27", status: "Up 3 days", laeuft: true, ports: "0.0.0.0:80->80/tcp" },
        { quelle: "docker", id: "alt", name: "alt", image: "busybox", status: "Exited (0)", laeuft: false, ports: "" },
      ],
      fehler: {},
    },
    pve: {
      container: [
        { quelle: "lxc", id: "101", name: "pihole", image: "LXC 101", status: "running", laeuft: true },
        { quelle: "lxc", id: "102", name: "cloud", image: "LXC 102", status: "stopped", laeuft: false },
        { quelle: "vm", id: "200", name: "win11", image: "VM 8192 MB RAM", status: "running", laeuft: true, nur_ansicht: true },
      ],
      fehler: {},
    },
  };
  window.fetch = (url) => {
    const u = new URL(url, location.origin);
    window.__abrufe.push(u.pathname + u.search);
    const p = u.pathname;
    if (p === "/api/container")
      return antw({ schalter: { server: { docker: true, proxmox: false }, pve: { docker: false, proxmox: true } } });
    const m = p.match(/^\/api\/container\/([^/]+)(?:\/([^/]+)\/([^/]+)\/(\w+))?$/);
    if (!m) return antw({ detail: "unbekannt" }, 404);
    const [, rechner, , ziel, was] = m;
    if (!was) return antw({ verbindung: rechner, ...LISTEN[rechner] });
    if (was === "logs") {
      const z = Number(u.searchParams.get("zeilen"));
      return antw({ text: Array.from({ length: 3 }, (_, i) => `${ziel} zeile ${i + 1} von ${z}`).join("\n"), zeilen: z, herkunft: "docker logs" });
    }
    if (was === "dateien") {
      const pfad = u.searchParams.get("pfad");
      if (pfad === "/geheim") return antw({ detail: "Keine Berechtigung" }, 403);
      return antw({
        pfad,
        eintraege: pfad === "/"
          ? [{ name: "etc", typ: "dir", groesse: 4096 }, { name: "geheim", typ: "dir", groesse: 4096 }, { name: "readme.txt", typ: "file", groesse: 12 }]
          : [{ name: "nginx.conf", typ: "file", groesse: 30 }],
      });
    }
    if (was === "lesen") return antw({ pfad: u.searchParams.get("pfad"), text: "inhalt von " + u.searchParams.get("pfad"), gekuerzt: false });
    return antw({ detail: "?" }, 404);
  };
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <ContainerPanel />
    </div>,
  );
} else if (welches === "banner") {
  // Alle drei Banner übereinander (19.12.2026): am Handy eingeklappt, damit
  // vom Chat etwas bleibt; Antwort-Entwürfe überstehen das Ein-/Ausklappen.
  const lang = "ein ziemlich langer Text, der am Handy mehrere Zeilen braucht. ".repeat(3);
  const fragen = Array.from({ length: 4 }, (_, i) => ({
    id: `q${i}`, agent: "orchestrator", sender: `agent${i}`, fuer_mensch: true, text: `Frage ${i}: ${lang}`,
  }));
  const freigaben = Array.from({ length: 3 }, (_, i) => ({
    id: `f${i}`, agent: "werkstatt", tool: "Bash", task_id: `t${i}`, frist: Date.now() / 1000 + 600,
    text: `rm -rf /tmp/probe-${i} && ${lang}`, vorschlag: "Bash(rm:*)",
  }));
  const erinnerungen = Array.from({ length: 4 }, (_, i) => ({
    id: `erin-${i}`, agent: "werkstatt", von: "werkstatt", fuer: "mensch", zustand: "faellig",
    faellig: "2026-12-19T08:00", text: `Erinnerung ${i}: ${lang}`,
  }));
  window.fetch = (url) => {
    const json = (data) => Promise.resolve({ ok: true, status: 200, json: async () => data });
    url = String(url);
    if (url.startsWith("/api/questions")) return json({ questions: fragen });
    if (url.startsWith("/api/freigaben")) return json({ offen: freigaben });
    if (url.startsWith("/api/erinnerungen/mensch")) return json({ erinnerungen });
    return json({});
  };
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <QuestionsBanner refreshKey={0} />
      <FreigabenBanner />
      <div className="flex justify-end p-1 text-xs"><ErinnerungenAbzeichen /></div>
      <ErinnerungenBanner />
      <div data-arbeitsflaeche className="min-h-0 flex-1 p-4 text-sm text-slate-400">Chat</div>
      <DialogHost />
    </div>,
  );
} else if (welches === "erinnerungen") {
  // Erinnerungen an den Menschen (Issue #70): Banner + Liste, Backend als Doppel
  window.__posts = [];
  const jetztIso = (minuten) => new Date(Date.now() + minuten * 60000).toISOString().slice(0, 16);
  const eintraege = [
    { id: "erin-0000000001", agent: "zabbix", von: "zabbix", fuer: "mensch", zustand: "faellig",
      faellig: jetztIso(-30), text: "Zählerstand im Serverraum ablesen" },
    { id: "erin-0000000002", agent: "erp", von: "erp", zustand: "faellig", niemand: true,
      faellig: jetztIso(-10), text: "Nachtlauf nachkontrollieren" },
    { id: "erin-0000000003", agent: "zabbix", von: "zabbix", fuer: "mensch", zustand: "offen",
      faellig: jetztIso(3 * 1440), text: "Zertifikat läuft ab — verlängern" },
  ];
  // &viele: acht fällige mit langem Text (Banner am Handy, 19.12.2026)
  if (new URLSearchParams(location.search).has("viele"))
    for (let i = 4; i <= 9; i++)
      eintraege.push({ id: `erin-000000000${i}`, agent: "werkstatt", von: "werkstatt", fuer: "mensch",
        zustand: "faellig", faellig: jetztIso(-i),
        text: `Erinnerung ${i}: ` + "ein ziemlich langer Text, der am Handy mehrere Zeilen braucht. ".repeat(3) });
  window.fetch = (url, opt = {}) => {
    const json = (data) => Promise.resolve({ ok: true, status: 200, json: async () => data });
    if (opt.method === "POST") {
      const aktion = JSON.parse(opt.body || "{}").aktion;
      window.__posts.push(`${url} ${aktion}`);
      const e = eintraege.find((x) => url.endsWith(`/${x.agent}/${x.id}`));
      if (e && aktion === "erledigt") e.zustand = "erledigt";
      else if (e && e.zustand === "faellig") Object.assign(e, { zustand: "spaeter", mensch_wieder: jetztIso(60) });
      return json(e || {});
    }
    if (url.startsWith("/api/erinnerungen/mensch")) {
      const mit = url.includes("erledigte=1");
      const liste = eintraege.filter((e) => mit || e.zustand !== "erledigt");
      return json({ erinnerungen: liste.map((e) => ({ ...e })), push: { an: true, ohne: ["erp"] } });
    }
    return json({});
  };
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <div className="flex justify-end p-1 text-xs"><ErinnerungenAbzeichen /></div>
      <ErinnerungenBanner onNew={() => (window.__neu = (window.__neu || 0) + 1)} />
      <div className="flex-1 p-4 text-sm text-slate-400">Arbeitsfläche</div>
      <DialogHost />
    </div>,
  );
} else if (welches === "chat") {
  // Chat mit Modell + Reasoning je Unterhaltung (Issue #80): ein fetch-Doppel
  // mit zwei Unterhaltungen und einem SSE-Strom, der wie /api/chat/stream
  // start → tool → done liefert und die gewählten Werte an die Antwort hängt.
  const STANDARD = "kimi-k2.6:cloud";
  const st = {
    sessions: {
      alt: {
        title: "von früher",
        einstellung: { model: "", reasoning: "" },
        messages: [
          { role: "user", text: "von früher" },
          { role: "assistant", text: "Antwort von vor dem Umbau" },
          { role: "user", text: "und mit Stufe?" },
          { role: "assistant", text: "Antwort mit Angabe", modell: "stumm:latest", stufe: "high", stufe_ignoriert: true },
        ],
      },
    },
  };
  const stufenVon = (m) => (m.startsWith("stumm") ? [] : ["aus", "low", "medium", "high"]);
  // Leitstand (#80 B): mit &leitstand=1 ist einer eingerichtet (werkstatt)
  const LEIT = new URLSearchParams(location.search).get("leitstand") === "1";
  const leit = { an: LEIT, maschine: LEIT ? "werkstatt" : "", workdir: "/srv/leit" };
  if (LEIT)
    st.sessions.leit1 = {
      title: "Leitstand von gestern", art: "leitstand", einstellung: { model: "", reasoning: "" },
      messages: [
        { role: "user", text: "Wie steht es?" },
        { role: "assistant", text: "Alles ruhig.", modell: "claude-opus-5-5", stufe: "", maschine: "werkstatt", kosten: 0.01, sitzung: "aaaaaaaa-1111" },
        { role: "user", zustellung: true, text: "📬 Neue Post im Orchestrator-Postfach (1):\n- Ergebnis response-1 von erp: Bericht liegt im Ordner" },
        { role: "assistant", text: "erp hat den Bericht abgelegt.", modell: "claude-opus-5-5", stufe: "", maschine: "werkstatt", kosten: 0.02, sitzung: "aaaaaaaa-1111" },
      ],
    };
  st.leitPost = true;
  window.__st = st;
  // Der „Server" überlebt ein Neuladen der Seite (wie der echte): sein Stand
  // liegt im sessionStorage.
  try {
    const gemerkt = JSON.parse(sessionStorage.getItem("pruefstand-chat") || "null");
    if (gemerkt) st.sessions = gemerkt;
  } catch {
    /* frischer Stand */
  }
  const merke = () => sessionStorage.setItem("pruefstand-chat", JSON.stringify(st.sessions));
  window.__aufrufe = [];
  window.fetch = (url, opt = {}) => {
    const json = (data, status = 200) => {
      merke();
      // wie ein echter Server: jede Antwort ist eine frische Kopie
      const kopie = JSON.parse(JSON.stringify(data));
      return Promise.resolve({ ok: status < 400, status, json: async () => kopie });
    };
    const methode = opt.method || "GET";
    const body = opt.body && typeof opt.body === "string" ? JSON.parse(opt.body) : null;
    const [pfad, query] = String(url).split("?");
    const q = new URLSearchParams(query || "");
    window.__aufrufe.push({ url: String(url), pfad, methode, body });
    if (pfad === "/api/leitstand") return json({ ...leit, port: 9099, post: st.leitPost, kanal: 19101 });
    if (pfad === "/api/leitstand/post") {
      st.leitPost = body.an;
      return json({ ...leit, post: st.leitPost });
    }
    if (pfad === "/api/freigaben") return json({ offen: (st.freigaben || []).filter((f) => f.status === "offen") });
    if (pfad.startsWith("/api/freigaben/orchestrator/")) {
      const f = (st.freigaben || []).find((x) => pfad.endsWith(x.id));
      if (f) f.status = body.erlauben ? "erlaubt" : "abgelehnt";
      return json({ id: f?.id, status: f?.status });
    }
    if (pfad === "/api/chat/sessions")
      return json({ sessions: Object.entries(st.sessions).map(([id, x]) => ({ id, title: x.title, updated: 1, messages: x.messages.length, ...x.einstellung })) });
    if (pfad === "/api/chat/einstellung") {
      const sess = st.sessions[q.get("session_id")];
      const art = sess ? sess.art || "" : q.get("art") !== null ? q.get("art") : LEIT ? "leitstand" : "";
      if (art === "leitstand")
        return json({ art, art_fest: !!sess, leitstand: leit, provider: "claude-code", standard_modell: "",
          modelle: ["opus", "sonnet", "haiku"], model: sess?.einstellung.model || "", reasoning: sess?.einstellung.reasoning || "",
          wirksam: q.get("model") || "", stufen: ["low", "medium", "high", "xhigh", "max"], stufen_bekannt: true });
      const gemerkt = sess?.einstellung || { model: "", reasoning: "" };
      const wirksam = q.get("model") || gemerkt.model || STANDARD;
      return json({ art: "", art_fest: !!sess, leitstand: leit, provider: "ollama", standard_modell: STANDARD, modelle: ["glm-5.2:cloud", STANDARD, "kimi-k3:cloud", "stumm:latest"],
        ...gemerkt, wirksam, stufen: stufenVon(wirksam), stufen_bekannt: true });
    }
    if (pfad === "/api/chat/stream") {
      const id = body.session_id || `neu${Object.keys(st.sessions).filter((k) => k.startsWith("neu")).length + 1}`;
      const art = st.sessions[id] ? st.sessions[id].art || "" : body.art ?? (LEIT ? "leitstand" : "");
      const leitAntwort = art === "leitstand";
      const modell = leitAntwort ? "claude-" + (body.model || "opus") + "-5-5" : body.model || STANDARD;
      const antwort = { role: "assistant", text: `Antwort von ${modell}`, toolCalls: [{ name: leitAntwort ? "send_task" : "inbox" }], modell, stufe: body.reasoning || "",
        ...(leitAntwort ? { maschine: "werkstatt", kosten: 0.0312, sitzung: "9a2d20b8-b893-43c0-8867-a80963446b17" } : {}) };
      st.sessions[id] = st.sessions[id] || { title: body.message.slice(0, 40), messages: [], einstellung: { model: "", reasoning: "" }, art };
      st.sessions[id].messages.push({ role: "user", text: body.message }, antwort);
      st.sessions[id].einstellung = { model: body.model || "", reasoning: body.reasoning || "" };
      merke();
      const ereignisse = [
        { type: "start", stream_id: "strom1", session_id: id },
        { type: "tool", name: "inbox" },
        { type: "done", session_id: id, reply: antwort.text, tool_calls: [{ name: antwort.toolCalls[0].name, input: {} }], modell, stufe: antwort.stufe, stufe_ignoriert: false,
          maschine: antwort.maschine, kosten: antwort.kosten, sitzung: antwort.sitzung },
      ];
      const kodierer = new TextEncoder();
      // Leitstand braucht eine Freigabe: der Strom wartet, bis sie entschieden ist
      const brauchtFreigabe = leitAntwort && body.message.includes("freigabe");
      if (brauchtFreigabe)
        st.freigaben = [{ id: "frei-000000000001", agent: "orchestrator", tool: "Bash", text: "echo hallo > probe.txt", status: "offen" }];
      const strom = new ReadableStream({
        async start(c) {
          c.enqueue(kodierer.encode(`data: ${JSON.stringify(ereignisse[0])}\n\n`));
          while (brauchtFreigabe && st.freigaben.some((f) => f.status === "offen"))
            await new Promise((r) => setTimeout(r, 100));
          if (brauchtFreigabe) ereignisse[2].reply = `Freigabe ${st.freigaben[0].status}`;
          for (const e of ereignisse.slice(1)) c.enqueue(kodierer.encode(`data: ${JSON.stringify(e)}\n\n`));
          c.close();
        },
      });
      return Promise.resolve({ ok: true, status: 200, body: strom, json: async () => ({}) });
    }
    const m = pfad.match(/^\/api\/chat\/([^/]+)(\/einstellung)?$/);
    if (m && m[2] && methode === "PUT") {
      const x = st.sessions[m[1]];
      if (x) x.einstellung = { ...x.einstellung, ...Object.fromEntries(Object.entries(body).filter(([, v]) => v !== null && v !== undefined)) };
      return json({ gespeichert: !!x, ...(x?.einstellung || { model: "", reasoning: "" }) });
    }
    if (m && !m[2] && methode === "GET") {
      const x = st.sessions[m[1]];
      return x ? json({ session_id: m[1], messages: x.messages, einstellung: { ...x.einstellung, art: x.art || "" } }) : json({ detail: "gibt es nicht" }, 404);
    }
    return json({});
  };
  const Huelle = () => {
    const [sid, setSid] = useStateP(null);
    return (
      <div className="flex h-dvh flex-col" data-session={sid || ""}>
        <Chat sessionId={sid} setSessionId={setSid} onActivity={() => {}} onDone={() => {}} />
        <DialogHost />
      </div>
    );
  };
  createRoot(document.getElementById("root")).render(<Huelle />);
} else if (welches === "einrichtung") {
  // Einrichtungs-Assistent (Issue #79): der Verbindungen-Dialog gegen ein
  // fetch-Doppel, das eine Maschine Schritt für Schritt „einrichtet" — erster
  // Aufruf zeigt, was fehlt, der zweite den guten Zustand (so sieht man beide).
  const st = {
    verbindungen: [
      { name: "werkstatt", host: "192.0.2.10", port: 22, user: "dev", source: "yaml", typ: "ssh" },
      { name: "umgezogen", host: "192.0.2.11", port: 22, user: "dev", source: "ui", typ: "ssh" },
      { name: "laptop", source: "ui", typ: "token" },
    ],
    bestaetigt: { werkstatt: true },
    zaehler: {},
    austausch: {},
    container: {},
    probe: {},
  };
  const mal = (k) => (st.zaehler[k] = (st.zaehler[k] || 0) + 1);
  window.__aufrufe = [];
  window.fetch = (url, opt = {}) => {
    const json = (data, status = 200) => Promise.resolve({ ok: status < 400, status, json: async () => data });
    const methode = opt.method || "GET";
    const body = opt.body ? JSON.parse(opt.body) : null;
    const pfad = String(url).split("?")[0];
    window.__aufrufe.push({ url: pfad, methode, body });
    const m = pfad.match(/^\/api\/einrichtung\/([^/]+)(\/.*)?$/);
    const befehl = (n) => `mkdir -p ~/.ssh && chmod 700 ~/.ssh && echo 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPruefstandPruefstandPruefstandPruefstand0000 agent-dashboard:${n}' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys`;
    if (pfad === "/api/connections" && methode === "GET") return json({ connections: st.verbindungen });
    if (pfad === "/api/connections" && methode === "POST") {
      if (st.verbindungen.some((v) => v.name === body.name)) return json({ detail: `Verbindung '${body.name}' existiert schon` }, 400);
      st.verbindungen.push({ name: body.name, host: body.host, port: body.port, user: body.user, source: "ui", typ: "ssh" });
      return json({ name: body.name, public_key: "ssh-ed25519 AAAA…", setup_command: befehl(body.name) });
    }
    if (pfad === "/api/einrichtung/token") {
      st.verbindungen.push({ name: body.name, source: "ui", typ: "token" });
      const adresse = `https://dash.example/mcp/${body.name}`;
      return json({ name: body.name, url: adresse, token: "tok-NurJetztSichtbar-0123456789abcdefghijklmnop",
        claude_code: `claude mcp add --scope user --transport http dashboard ${adresse} --header "Authorization: Bearer tok-NurJetztSichtbar-0123456789abcdefghijklmnop"`, hinweis: "" });
    }
    if (m && !m[2]) {
      const v = st.verbindungen.find((x) => x.name === m[1]);
      if (v.typ === "token")
        return json({ verbindung: { name: v.name, typ: "token", ok: true, quelle: "ui" }, hinweise: [], probe: { zustand: "keine" },
          anleitung: { url: `https://dash.example/mcp/${v.name}`, token: "<Token dieser Maschine>",
            claude_code: `claude mcp add --scope user --transport http dashboard https://dash.example/mcp/${v.name} --header "Authorization: Bearer <Token dieser Maschine>"` } });
      return json({
        verbindung: { name: v.name, typ: "ssh", quelle: v.source, host: v.host, port: v.port, user: v.user, mcp_port: 9000, schluessel: true, ok: true,
          setup_befehl: v.source === "ui" ? befehl(v.name) : undefined, kanal: 9101 },
        letzter_befund: { erreichbar: true, os: "Linux", python: "3.12.3", claude: { pfad: "/usr/bin/claude", version: "2.1.337" },
          auth: { angemeldet: true, abo: "max" }, tmux: true, tunnel: "ok", geprueft: new Date().toISOString() },
        hinweise: [], probe: { zustand: "keine" }, liest: { wer: "sitzung" }, wache_im_dashboard: true });
    }
    if (m && m[2] === "/hostkey" && methode === "GET") {
      const geaendert = m[1] === "umgezogen" && !st.bestaetigt[m[1]];
      return json({ host: m[1] === "werkstatt" ? "192.0.2.10" : "192.0.2.77", art: "ssh-ed25519",
        fingerabdruck: "SHA256:Pr7uefStandFingerAbdruck0123456789abcdefghijk",
        zustand: st.bestaetigt[m[1]] ? "bestaetigt" : geaendert ? "geaendert" : "neu", ok: !!st.bestaetigt[m[1]],
        gemerkt: geaendert ? "SHA256:AlterSchluesselAlterSchluesselAlterSchluessel00" : null,
        vergleich_befehl: 'for f in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf "$f"; done' });
    }
    if (m && m[2] === "/hostkey") {
      if (m[1] === "umgezogen" && !body.ersetzen) return json({ detail: "Für diesen Rechner ist ein ANDERER Host-Key gemerkt." }, 400);
      st.bestaetigt[m[1]] = true;
      return json({ zustand: "bestaetigt", geaendert: true, ok: true });
    }
    if (m && m[2] === "/pruefungen") {
      const erster = m[1] !== "werkstatt" && mal("pruef:" + m[1]) === 1;
      const befund = { erreichbar: true, os: "Linux", python: "3.12.3", claude: { pfad: "/home/dev/.local/bin/claude", version: "2.1.337" },
        auth: { angemeldet: !erster, abo: erster ? null : "max" }, tmux: !erster, geprueft: new Date().toISOString() };
      const hinweise = erster ? [{ was: "Claude Code ist nicht angemeldet.", befehl: "claude auth login" },
        { was: "tmux fehlt — Projekt-Terminals laufen dann ohne Dauerhaftigkeit.", befehl: "sudo apt install -y tmux" }] : [];
      return json({ befund, hinweise, ok: !erster });
    }
    if (m && m[2] === "/mcp") {
      const erster = mal("mcp:" + m[1]) === 1;
      return json(erster
        ? { ok: false, url: "http://127.0.0.1:9000/mcp", port: 9000, registriert: true, geaendert: true, vorher: null,
            skills: ["dateiaustausch", "inbox-wache"], tunnel: "zu", kanal: null, ausgabe: "",
            hinweis: "Der Kanal dieser Maschine im Dashboard entsteht gerade (dauert bis zu 20 Sekunden). Der Tunnel auf Port 9000 steht (noch) nicht." }
        : { ok: true, url: "http://127.0.0.1:9000/mcp", port: 9000, registriert: true, geaendert: false, vorher: "http://127.0.0.1:9000/mcp",
            skills: [], tunnel: "ok", kanal: 9103, ausgabe: "" });
    }
    if (m && m[2] === "/mcp-port") return json({ port: body.port });
    // F14: Konten auf der Maschine — erst nichts, nach „einrichten" alles außer
    // der Anmeldung; nach dem Öffnen des Anmelde-Terminals gilt es als angemeldet
    if (m && m[2] === "/konten") {
      const k = { ...(st.konto2 || {}), angemeldet: !!window.__pruefstand_konto2_angemeldet };
      const eingerichtet = !!k.eingerichtet;
      return json({ soll_url: "http://127.0.0.1:9103/mcp", konten: [{
        konto: { id: "konto2", name: "Konto 2", verzeichnis: "~/.claude-zweit", farbe: "lila" },
        ordner: eingerichtet, links: eingerichtet ? { projects: "link", skills: "eigen" } : {},
        links_fehlen: [], eigene: eingerichtet ? ["skills"] : [], mcp: eingerichtet,
        login: eingerichtet ? !!k.angemeldet : null, abo: k.angemeldet ? "pro" : "",
        bereit: eingerichtet && !!k.angemeldet }] });
    }
    if (m && m[2] === "/konten/konto2" && methode === "POST") {
      st.konto2 = { eingerichtet: true };
      return json({ ok: true, neu_verlinkt: ["projects"], mcp_geaendert: true, login_sid: "k:konto2" });
    }
    if (m && m[2] === "/inbox-wache")
      return json({ ok: true, geaendert: mal("wache:" + m[1]) === 1, skills: [], pfad: "~/.agent-dashboard/inbox_wache.py",
        start: "In einer Claude-Code-Sitzung auf der Maschine sagen: „Starte die Inbox-Wache“." });
    if (m && m[2] === "/probe" && methode === "POST") {
      st.probe[m[1]] = 0;
      return json({ zustand: "wartet", ok: false, code: "a1b2c3", liest: "niemand",
        hinweis: "Auf der Maschine liest gerade niemand das Postfach. Dort in einer Claude-Code-Sitzung „rufe inbox auf“ sagen oder die Inbox-Wache starten." });
    }
    if (m && m[2] === "/probe")
      return json(++st.probe[m[1]] >= 2 ? { zustand: "beantwortet", ok: true, code: "a1b2c3" } : { zustand: "wartet", ok: false, code: "a1b2c3", liest: "sitzung" });
    if (pfad.endsWith("/verbrauchsmeldung/einrichten")) return json({ pfad: "~/.claude/settings.json", unveraendert: false, an: true });
    if (pfad.endsWith("/profil/schreiben")) return json({ pfad: "~/.claude/settings.json", geschrieben: { "permissions.deny": ["Agent(Explore)"] } });
    if (pfad.endsWith("/einstellungen")) return json({ felder: { subagenten: { wert: "frei" } } });
    if (pfad === "/api/austausch")
      return json({ maschinen: st.verbindungen.map((v) => ({ name: v.name, moeglich: v.typ === "ssh", aktiv: !!st.austausch[v.name],
        ordner: st.austausch[v.name] || null, pfad: st.austausch[v.name] ? `/home/dev/${st.austausch[v.name]}` : null })), standard_ordner: "austausch" });
    if (pfad.startsWith("/api/austausch/")) {
      const n = pfad.split("/").pop();
      if (methode === "DELETE") delete st.austausch[n];
      else st.austausch[n] = body.ordner;
      return json({ name: n, ordner: body?.ordner });
    }
    if (pfad === "/api/container") return json({ schalter: st.container });
    if (pfad.startsWith("/api/container/")) {
      const n = pfad.split("/")[3];
      st.container[n] = { docker: false, proxmox: false, ...(st.container[n] || {}), ...body };
      return json(st.container[n]);
    }
    if (pfad === "/api/projekte") return json({ projekte: {} });
    return json({});
  };
  const Huelle = () => {
    const [offen, setOffen] = useStateP(true);
    return (
      <div className="flex h-dvh flex-col">
        <button id="oeffnen" onClick={() => setOffen(true)}>Verbindungen</button>
        {offen && <ConnectionsModal onClose={() => setOffen(false)} />}
        <DialogHost />
      </div>
    );
  };
  createRoot(document.getElementById("root")).render(<Huelle />);
} else if (welches === "agenten") {
  window.fetch = fetchDoppel;
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <AgentsPanel refreshKey={0} sichtbar={true} />
      {/* wie in App.jsx als LETZTES Kind — ohne ihn fiele `bestaetigen` auf
          window.confirm zurück und der Browser-Test bliebe daran hängen */}
      <DialogHost />
    </div>,
  );
} else if (welches === "wachhalten") {
  // Bildschirm wachhalten: navigator.wakeLock nachgebaut (Headless-Chrome
  // lehnt echte Sperren ohne sichtbares Fenster ab). Der Test zählt
  // Anforderungen/Freigaben, schaltet die Sichtbarkeit und lässt den
  // Browser ablehnen (?ablehnen).
  const q = new URLSearchParams(location.search);
  window.__wl = { angefordert: 0, frei: 0, offen: [] };
  window.__ablehnen = q.has("ablehnen");
  if (!q.has("ohne")) {
    Object.defineProperty(navigator, "wakeLock", {
      configurable: true,
      value: {
        request: async () => {
          if (window.__ablehnen) throw Object.assign(new Error("nein"), { name: "NotAllowedError" });
          window.__wl.angefordert++;
          const ziel = new EventTarget();
          ziel.released = false;
          ziel.release = async () => {
            if (ziel.released) return;
            ziel.released = true;
            window.__wl.frei++;
            ziel.dispatchEvent(new Event("release"));
          };
          window.__wl.offen.push(ziel);
          return ziel;
        },
      },
    });
  } else {
    Object.defineProperty(navigator, "wakeLock", { configurable: true, value: undefined });
  }
  let sichtbar = "visible";
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => sichtbar });
  window.__sichtbar = (ja) => {
    sichtbar = ja ? "visible" : "hidden";
    // wie der echte Browser: verborgen → Sperre wird freigegeben
    if (!ja) window.__wl.offen.forEach((s) => s.release());
    document.dispatchEvent(new Event("visibilitychange"));
  };
  starteWachhalten();
  createRoot(document.getElementById("root")).render(
    <div className="flex flex-col gap-4 p-4">
      <WachhaltenKnopf />
      <WachhaltenEinstellung />
    </div>,
  );
} else if (welches === "lagebild") {
  // Lagebild (20.12.2026): fetch-Doppel mit Stand von der Maschine. Merkt
  // sich jeden Aufruf (window.__lb); ein Lauf „läuft“ für genau eine Abfrage.
  const st = {
    einstellungen: { an: false, verbindung: "server", uhrzeit: "03:00", konto: "konto2", modell: "haiku",
      vorhaben: [{ name: "Mein Vorhaben", ziel: "", mitglieder: ["app-eins", "podcast"], unterwegs: "konto1" }],
      abhaengigkeiten: [{ id: "d1", von: "app-eins", braucht_von: "firma", was: "Gewerbe angemeldet", status: "offen" }] },
    verbindungen: ["server", "werkstatt"],
    konten: [{ id: "konto1", name: "Firma", farbe: "gelb" }, { id: "konto2", name: "Privat", farbe: "lila" }],
    modelle: ["haiku", "sonnet"],
    stand: {
      lauf: { laeuft: false, start: "2026-12-21T03:00:00", ende: "2026-12-21T03:04:00", schritt: "fertig",
        erneuert: ["app-eins"], fehler: [{ wo: "podcast", text: "Zeit überschritten" }], kosten: 0.0123 },
      projekte: [
        { name: "firma", kurz: "Gewerbe ist angemeldet.", zeit: "2026-12-21T03:01:00", fehler: "", unterwegs: "", sperre: [] },
        { name: "podcast", kurz: "Folge 5 wartet auf die Abnahme.", zeit: "2026-12-20T03:01:00", fehler: "Zeit überschritten", unterwegs: "", sperre: ["folgen/*.yaml"] },
        { name: "app-eins", kurz: "Die App ist im Store-Test.", zeit: "2026-12-21T03:02:00", fehler: "", unterwegs: "konto1", sperre: [] },
      ],
      vorhaben: [{ name: "Mein Vorhaben", kurz: "Engpass ist die Steuernummer.", zeit: "2026-12-21T03:03:00", fehler: "", datei: "vorhaben/mein-vorhaben" }],
      vorschlaege: [{ von: "podcast", braucht_von: "app-eins", was: "Link zur App", quelle: "podcast" }],
      unterwegs: [{ id: "aaaaaaaaaaaa", zeit: "2026-12-20T21:07:00", konto: "konto1", text: "Nachtmodus für die App", projekt: "app-eins" }],
      docs: { konto1: { link: "https://claude.ai/artifact/ABCdef1234567890", geschrieben: "2026-12-21T03:04:00" } },
    },
  };
  let laeuftNoch = 0;
  window.__lb = [];
  window.fetch = (url, opt = {}) => {
    const json = (data, status = 200) => Promise.resolve({ ok: status < 400, status, json: async () => data });
    const methode = opt.method || "GET";
    const body = opt.body ? JSON.parse(opt.body) : null;
    const pfad = String(url).split("?")[0];
    window.__lb.push({ url: String(url), methode, body });
    if (pfad === "/api/lagebild" && methode === "GET") {
      const kopie = structuredClone(st);
      if (laeuftNoch > 0) { laeuftNoch--; kopie.stand.lauf = { ...kopie.stand.lauf, laeuft: true, schritt: "Projekt app-eins" }; }
      return json(kopie);
    }
    if (pfad === "/api/lagebild" && methode === "PUT") {
      Object.assign(st.einstellungen, { an: body.an, uhrzeit: body.uhrzeit, konto: body.konto, modell: body.modell, vorhaben: body.vorhaben });
      if (body.projekte) for (const p of st.stand.projekte) {
        const e = body.projekte[p.name] || {};
        p.unterwegs = e.unterwegs || "";
        p.sperre = String(e.sperre || "").split(",").map((x) => x.trim()).filter(Boolean);
      }
      return json(structuredClone(st));
    }
    if (pfad === "/api/lagebild/lauf") { laeuftNoch = 1; return json({ gestartet: "jetzt" }); }
    if (pfad === "/api/lagebild/seite") {
      const name = new URL(url, location.href).searchParams.get("name");
      return json({ name, text: `# ${name}\nKurz: Seite von ${name}.\n\n## Stand\nAlles gut.` });
    }
    if (pfad === "/api/lagebild/abhaengigkeit") {
      if (body.aktion === "bestaetigen" || body.aktion === "streichen") {
        st.stand.vorschlaege = st.stand.vorschlaege.filter((v) => v.was !== body.was);
        if (body.aktion === "bestaetigen") st.einstellungen.abhaengigkeiten.push({ id: "d2", von: body.von, braucht_von: body.braucht_von, was: body.was, status: "offen" });
      }
      if (body.aktion === "status") st.einstellungen.abhaengigkeiten.find((d) => d.id === body.id).status = body.status;
      return json({ ok: true });
    }
    if (pfad.startsWith("/api/lagebild/unterwegs/")) {
      st.stand.unterwegs = st.stand.unterwegs.filter((e) => !pfad.endsWith(e.id));
      return json({ ok: true });
    }
    return json({ detail: "unbekannt" }, 404);
  };
  createRoot(document.getElementById("root")).render(
    <div className="p-4"><LagebildKnopf /></div>,
  );
} else if (welches === "gast") {
  // Gast-Ansicht (25.12.2026): zwei freigegebene Projekte, Terminal (nachgebauter
  // WebSocket, merkt sich jede URL in window.__wsUrls) und Dateien ab dem
  // Projektordner. window.__gast merkt jeden fetch.
  const wurzel = { fotobuch: "/home/ich/fotobuch", karten: "/home/ich/karten" };
  const eigene = [];
  window.__gast = [];
  window.__wsUrls = [];
  window.fetch = (url, opt = {}) => {
    const json = (data, status = 200) => Promise.resolve({ ok: status < 400, status, json: async () => data });
    const u = new URL(url, location.href);
    window.__gast.push({ url: u.pathname + u.search, methode: opt.method || "GET" });
    if (u.pathname === "/api/ich")
      return json({ rolle: "gast", name: "erika", verbindung: "gast-erika",
        projekte: [...Object.entries(wurzel).map(([name, pfad]) => ({ name, pfad, eigen: false })),
          ...eigene.map((name) => ({ name, pfad: "/home/erika/" + name, eigen: true }))] });
    if (u.pathname === "/api/ich/projekte" && opt.method === "POST") {
      const name = JSON.parse(opt.body).name;
      if (!/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}$/.test(name) || eigene.includes(name) || wurzel[name])
        return json({ detail: `„${name}“ gibt es schon` }, 400);
      eigene.push(name);
      return json({ name, pfad: "/home/erika/" + name });
    }
    if (u.pathname.startsWith("/api/ich/projekte/") && opt.method === "DELETE") {
      const name = decodeURIComponent(u.pathname.split("/").pop());
      eigene.splice(eigene.indexOf(name), 1);
      return json({ entfernt: name });
    }
    if (u.pathname === "/api/remote/gast-erika/files") {
      const p = u.searchParams.get("path");
      const projekt = [...Object.values(wurzel), ...eigene.map((n) => "/home/erika/" + n)]
        .find((w) => p === w || p.startsWith(w + "/"));
      if (!projekt) return json({ detail: "Pfad liegt außerhalb des freigegebenen Projekts" }, 403);
      const unten = p !== projekt;
      return json({ path: p, parent: p.split("/").slice(0, -1).join("/") || "/",
        entries: unten ? [{ name: "notiz.txt", path: p + "/notiz.txt", type: "file", size: 3 }]
          : [{ name: "arbeit", path: p + "/arbeit", type: "dir" }, { name: "README.md", path: p + "/README.md", type: "file", size: 10 }] });
    }
    return json({ detail: "für Gäste nicht freigegeben" }, 403);
  };
  class GastWS {
    constructor(url) {
      this.readyState = 0;
      window.__wsUrls.push(String(url));
      setTimeout(() => {
        this.readyState = 1;
        this.onopen?.();
        this.onmessage?.({ data: `Willkommen in ${new URL(url).searchParams.get("sid")}\r\n> ` });
      }, 30);
    }
    send() {}
    close() { this.readyState = 3; }
  }
  GastWS.OPEN = 1;
  window.WebSocket = GastWS;
  createRoot(document.getElementById("root")).render(
    <GastAnsicht onLogout={() => (window.__abgemeldet = true)} theme="light" onToggleTheme={() => {}} />,
  );
} else if (welches === "benutzer") {
  // Benutzer-Verwaltung (25.12.2026): fetch-Doppel mit einer Quelle, Gast
  // anlegen → Projekte anhaken → Einrichtungs-Zeile erscheint.
  const st = { benutzer: [], quellen: [{ name: "server", projekte: ["fotobuch", "karten"] }],
    konten: [{ id: "konto1", name: "Firma" }, { id: "konto2", name: "Privat" }] };
  window.__bn = [];
  window.fetch = (url, opt = {}) => {
    const json = (data, status = 200) => Promise.resolve({ ok: status < 400, status, json: async () => data });
    const methode = opt.method || "GET";
    const body = opt.body ? JSON.parse(opt.body) : null;
    const pfad = String(url).split("?")[0];
    window.__bn.push({ pfad, methode, body });
    const befehl = (b) => b.projekte.length ? `sudo bash ~/.agent-dashboard/gast_einrichten.sh ${b.linux} .claude-zweit 'ssh-ed25519 AAAA' ${b.projekte.map((p) => "/home/ich/" + p).join(" ")}` : "";
    if (pfad === "/api/benutzer" && methode === "GET") return json(structuredClone(st));
    if (pfad === "/api/benutzer" && methode === "POST") {
      if (body.passwort.length < 8) return json({ detail: "Passwort: mindestens 8 Zeichen" }, 400);
      const b = { name: body.name, an: true, verbindung: "gast-" + body.name, projekte: [], quelle: body.quelle,
        konto: body.konto, linux: body.name, hat_passwort: true };
      b.befehl = befehl(b);
      st.benutzer.push(b);
      return json(b);
    }
    const m = pfad.match(/^\/api\/benutzer\/(.+)$/);
    if (m) {
      const b = st.benutzer.find((x) => x.name === decodeURIComponent(m[1]));
      if (methode === "DELETE") { st.benutzer = st.benutzer.filter((x) => x !== b); return json({ deleted: b.name }); }
      if (body.projekte) b.projekte = body.projekte;
      if (body.an !== undefined && body.an !== null) b.an = body.an;
      b.befehl = befehl(b);
      return json(b);
    }
    return json({ detail: "unbekannt" }, 404);
  };
  window.addEventListener("terminal:oeffnen", (e) => (window.__terminal = e.detail));
  createRoot(document.getElementById("root")).render(
    <div className="p-4 text-sm"><BenutzerEinstellung /><DialogHost /></div>,
  );
} else if (welches === "leisten") {
  // Aufgeräumte Kopfleiste (☰-Menü, ⏳ n warten) und der Teilen-Dialog
  // (27.12.2026) gegen ein fetch-/XHR-Doppel. Ereignisse landen in
  // window.__ereignisse, Uploads in window.__uploads; der Test legt das
  // Geteilte selbst in den Cache „geteilt“ und öffnet dann ?teilen=<id>.
  window.__ereignisse = [];
  window.__uploads = [];
  window.__abholen = teilenAbholen;
  for (const ev of ["projekte:waehler", "sammelstelle:auf", "terminal:oeffnen", "terminal:einfuegen", "dashboard:zeige", "workspace:reset"])
    window.addEventListener(ev, (e) => window.__ereignisse.push({ typ: ev, detail: e.detail ?? null }));
  window.fetch = (url) => {
    const json = (data) => Promise.resolve({ ok: true, status: 200, json: async () => data });
    const u = String(url);
    if (u.startsWith("/api/projektstatus"))
      return json({ status: { werkstatt: { bot: { zustand: "wartet", text: "Tee?", seit: 1 } }, server: { bot: { zustand: "wartet", text: "Tee?", seit: 1 }, wiki: { zustand: "wartet", text: "Freigabe?", seit: 2 } } } });
    if (u.startsWith("/api/projekte"))
      return json({ projekte: { werkstatt: [{ name: "bot", pfad: "/h/bot" }, { name: "zeitalter", pfad: "/h/z" }], server: [{ name: "wiki", pfad: "/h/w" }] } });
    if (u.startsWith("/api/upload/grenze")) return json({ max_mb: 100 });
    return json({});
  };
  class XhrDoppel {
    constructor() { this.upload = {}; this.status = 0; this.responseText = ""; }
    open(m, url) { this.url = url; }
    setRequestHeader() {}
    abort() { this.onabort?.(); }
    send(datei) {
      const q = new URL(this.url, location.origin).searchParams;
      window.__uploads.push({ url: this.url, datei: q.get("datei"), size: datei.size });
      setTimeout(() => {
        this.status = 200;
        this.responseText = JSON.stringify({ saved: [{ path: `/home/u/eingang/heute/${q.get("datei")}`, size: datei.size, name: q.get("datei") }], uebersprungen: [] });
        this.onload?.();
      }, 5);
    }
  }
  window.XMLHttpRequest = XhrDoppel;
  function Stand() {
    const [theme, setTheme] = useStateP("light");
    const [versteckt, setVersteckt] = useStateP(new Set());
    return (
      <div className="flex h-dvh flex-col">
        <TeilenDialog />
        <TopBar
          sessionId="abcdef123456"
          onOpenSettings={() => window.__ereignisse.push({ typ: "einstellungen" })}
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          viewMode="tabs"
          onToggleViewMode={() => window.__ereignisse.push({ typ: "ansicht" })}
          onLogout={() => window.__ereignisse.push({ typ: "abmelden" })}
          fenster={[{ id: "chat", title: "Chat" }, { id: "terminal", title: "Terminal" }]}
          versteckt={versteckt}
          onFensterUmschalten={(id) => setVersteckt((v) => { const n = new Set(v); n.has(id) ? n.delete(id) : n.add(id); return n; })}
        />
        <div data-theme={theme} className="flex-1" />
      </div>
    );
  }
  createRoot(document.getElementById("root")).render(<Stand />);
} else if (welches === "skills") {
  // Skill-Bibliothek (Stufe B) gegen ein fetch-Doppel mit Gedächtnis:
  // window.__aufrufe schneidet jede Anfrage mit (Methode, URL, Rumpf).
  window.__aufrufe = [];
  const bib = {
    "rueckfragen-buendeln": { "SKILL.md": "---\nname: rueckfragen-buendeln\ndescription: Regeln für Rückfragen\n---\n", "CLAUDE-md-block.md": "## Regeln\n" },
  };
  const eintrag = (n, quelle = "bibliothek") => ({ name: n, description: quelle === "dashboard" ? "Dateien austauschen" : "Regeln für Rückfragen", quelle,
    dateien: Object.keys(bib[n] || { "SKILL.md": 1 }).sort(), block: !!(bib[n] || {})["CLAUDE-md-block.md"], groesse: 10, hash: "h" });
  window.fetch = async (url, opt = {}) => {
    const json = (data, status = 200) => ({ ok: status < 400, status, json: async () => data });
    const u = new URL(String(url), location.origin);
    const methode = opt.method || "GET";
    const rumpf = typeof opt.body === "string" ? JSON.parse(opt.body) : opt.body ? "(datei)" : null;
    window.__aufrufe.push({ methode, url: u.pathname + u.search, rumpf });
    const teile = u.pathname.split("/").map(decodeURIComponent);
    if (u.pathname === "/api/skills" && methode === "GET")
      return json({ skills: [eintrag("dateiaustausch", "dashboard"), ...Object.keys(bib).sort().map((n) => eintrag(n))],
        maschinen: [{ name: "server", namen: ["server", "werkstatt"] }, { name: "laptop", namen: ["laptop"] }],
        stand: { server: { ok: true, konflikte: [], fehler: [] }, laptop: { ok: false, konflikte: ["rueckfragen-buendeln"], fehler: [] } } });
    if (u.pathname === "/api/skills" && methode === "POST") {
      bib[rumpf.name] = { "SKILL.md": `---\nname: ${rumpf.name}\ndescription: ${rumpf.beschreibung}\n---\n` };
      return json(eintrag(rumpf.name));
    }
    if (teile[3] && teile[4] === "datei" && methode === "GET") {
      const quelle = bib[teile[3]] || { "SKILL.md": "---\nname: dateiaustausch\n---\n" };
      return json({ pfad: u.searchParams.get("pfad"), text: quelle[u.searchParams.get("pfad")] ?? "" });
    }
    if (teile[3] && teile[4] === "datei" && methode === "PUT") {
      bib[teile[3]][rumpf.pfad] = rumpf.text;
      return json(eintrag(teile[3]));
    }
    if (u.pathname === "/api/skills/import") return json({ error: 1, detail: "Skill „x“ gibt es schon — „ersetzen“ wählen, um ihn zu überschreiben." }, u.searchParams.get("ersetzen") ? 200 : 400);
    if (u.pathname.startsWith("/api/skills/fremde/")) return json({ skills: [{ name: "bug-hunt", description: "Fehlerjagd" }] });
    if (u.pathname === "/api/skills/uebernehmen") { bib["bug-hunt"] = { "SKILL.md": "x" }; return json({ skills: [] }); }
    if (u.pathname === "/api/projekte") return json({ projekte: { werkstatt: [{ name: "bot", pfad: "/h/bot" }] } });
    if (teile[4] === "in-projekt") return json({ ziel: "/h/bot/.claude/skills/" + teile[3], dateien: [] });
    if (u.pathname === "/api/skills/abgleich") return json({ stand: {} });
    if (methode === "DELETE") { delete bib[teile[3]]; return json({ ok: true }); }
    return json({});
  };
  createRoot(document.getElementById("root")).render(
    <div className="max-w-xl p-4 text-sm"><SkillsEinstellung /><DialogHost /></div>,
  );
} else if (welches === "sammelstelle") {
  // Sammelstelle (Stufe B): ein Terminal wartet, zwei Agenten fragen (einer
  // dringend), zwei Einträge seit der letzten Runde. Antworten/Abhaken landen
  // in window.__aufrufe; Öffnen eines Terminals in window.__ereignisse.
  window.__aufrufe = [];
  window.__ereignisse = [];
  window.addEventListener("terminal:oeffnen", (e) => window.__ereignisse.push(e.detail));
  let fragen = [
    { id: "q1", agent: "orchestrator", sender: "frontend", text: "Blau oder grün?", options: ["blau", "grün"], fuer_mensch: true },
    { id: "q2", agent: "orchestrator", sender: "frontend", text: "Darf ich die Tabelle umbenennen?", options: [], fuer_mensch: true },
    { id: "q3", agent: "orchestrator", sender: "backend", text: "Live-System antwortet nicht — neu starten?", options: [], fuer_mensch: true, dringend: true },
    { id: "q4", agent: "erp", sender: "deverp", text: "unter Agenten", options: [], fuer_mensch: false },
  ];
  let runde = { gesammelt: [{ id: "r2", titel: "Task fertig: backend", text: "Migration durch", art: "antwort", zeit: 1766840000 }],
    verlauf: [{ id: "r1", titel: "✓ fallakte ist fertig (5 min)", text: "", art: "fertig", zeit: 1766830000 }], naechste: 1766841800 };
  window.fetch = async (url, opt = {}) => {
    const json = (data) => ({ ok: true, status: 200, json: async () => data });
    const u = String(url);
    const rumpf = typeof opt.body === "string" ? JSON.parse(opt.body) : null;
    if (opt.method) window.__aufrufe.push({ methode: opt.method, url: u, rumpf });
    if (u.startsWith("/api/projektstatus")) return json({ status: { werkstatt: { bot: { zustand: "wartet", text: "Tee oder Kaffee?", seit: 1 } } } });
    if (u.startsWith("/api/questions/") && u.endsWith("/answer")) {
      const qid = u.split("/")[4];
      fragen = fragen.filter((q) => q.id !== qid);
      return json({ ok: true });
    }
    if (u.startsWith("/api/questions")) return json({ questions: fragen });
    if (u === "/api/runde/abhaken") {
      const ids = rumpf.ids;
      runde = { ...runde, gesammelt: ids ? runde.gesammelt.filter((x) => !ids.includes(x.id)) : [],
        verlauf: ids ? runde.verlauf.filter((x) => !ids.includes(x.id)) : [] };
      return json({ ok: true });
    }
    if (u.startsWith("/api/runde")) return json(runde);
    return json({});
  };
  function Stand() {
    const [settings, setSettings] = useStateP({ meldungen: {} });
    window.__settings = settings;
    return (
      <div className="p-4 text-sm">
        <button data-oeffnen onClick={() => window.dispatchEvent(new Event("sammelstelle:auf"))}>Sammelstelle</button>
        <RundenEinstellung settings={settings} update={(k, v) => setSettings((s) => ({ ...s, [k]: v }))} />
        <Sammelstelle />
      </div>
    );
  }
  createRoot(document.getElementById("root")).render(<Stand />);
} else if (welches === "wissen") {
  // Wissensspeicher gegen ein fetch-Doppel; window.__aufrufe schneidet mit.
  window.__aufrufe = [];
  const gast = new URLSearchParams(location.search).get("gast") === "1";
  let eintraege = [
    { id: "20261227-sftp-ab12", titel: "Windows-SFTP kann kein chmod", text: "Rechte mit icacls setzen.", art: "fakt",
      projekt: "server/fallakte", bereich: "privat", quelle: "server/fallakte", erstellt: "2026-12-27T10:00:00", bestaetigt: "2026-12-27T10:00:00" },
    { id: "20250101-alt-cd34", titel: "Backup um 3 Uhr", text: "Der Server sichert nachts.", art: "entscheidung",
      projekt: "", bereich: "firma", quelle: "mensch", erstellt: "2025-01-01T10:00:00", bestaetigt: "2025-01-01T10:00:00", veraltet: true },
  ];
  let vorschlaege = [
    { id: "v1", titel: "Erika mag es kurz", text: "Kurze Antworten.", art: "fakt", projekt: "", bereich: "privat", herkunft: "fotobuch" },
    { id: "v2", titel: "Kunde will PDF", text: "Rechnungen als PDF.", art: "fakt", projekt: "server/erp", bereich: "firma", herkunft: "erp" },
  ];
  const projekte = [{ schluessel: "server/fallakte", name: "fallakte", verbindung: "server", bereich: "privat" },
    { schluessel: "server/erp", name: "erp", verbindung: "server", bereich: "firma" }];
  window.fetch = async (url, opt = {}) => {
    const json = (data, status = 200) => ({ ok: status < 400, status, json: async () => data });
    const u = new URL(String(url), location.origin);
    const methode = opt.method || "GET";
    const rumpf = typeof opt.body === "string" ? JSON.parse(opt.body) : null;
    window.__aufrufe.push({ methode, url: u.pathname + u.search, rumpf });
    if (u.pathname === "/api/wissen" && methode === "GET") {
      const q = u.searchParams.get("q") || "";
      let es = eintraege.filter((e) => !q || (e.titel + e.text).toLowerCase().includes(q.toLowerCase()));
      if (u.searchParams.get("filter") === "veraltet") es = es.filter((e) => e.veraltet);
      if (u.searchParams.get("projekt") === "global") es = es.filter((e) => !e.projekt);
      if (gast) return json({ eintraege: es.filter((e) => e.projekt === "server/fallakte"), projekte: projekte.slice(0, 1), gast: true });
      return json({ eintraege: es, projekte, gesamt: eintraege.length, einstellung: { bereiche: { "server/erp": "firma" }, konten: {}, unterwegs: true },
        spiegel: { zeit: "2026-12-27T12:00:00", fehler: null }, maschine: "server" });
    }
    if (u.pathname === "/api/wissen" && methode === "POST") {
      if ((rumpf.text || "").includes("token:")) return json({ detail: "Sieht nach einem Geheimnis aus (Passwort/Token)" }, 400);
      const e = { ...rumpf, id: "20261227-neu-ef56", quelle: "mensch", erstellt: "2026-12-27T13:00:00", bestaetigt: "2026-12-27T13:00:00",
        bereich: rumpf.bereich || "privat", schlagworte: [] };
      eintraege = [e, ...eintraege];
      return json(e);
    }
    if (u.pathname === "/api/konten") return json({ konten: [{ id: "konto1", name: "Firma" }, { id: "konto2", name: "Privat" }] });
    if (u.pathname === "/api/wissen/einstellung") return json(rumpf);
    if (u.pathname === "/api/wissen/vorschlaege") return json({ status: { ende: "2026-12-27T11:00:00", fehler: [], kosten: 0.42 }, vorschlaege });
    if (u.pathname === "/api/wissen/vorschlaege/start") return json({ gestartet: true });
    if (u.pathname === "/api/wissen/vorschlaege/erledigen") {
      vorschlaege = vorschlaege.filter((v) => !rumpf.uebernehmen.includes(v.id) && !rumpf.verwerfen.includes(v.id));
      return json({ angelegt: rumpf.uebernehmen, fehler: [] });
    }
    const m = u.pathname.match(/^\/api\/wissen\/([^/]+)(\/bestaetigen)?$/);
    if (m) {
      const e = eintraege.find((x) => x.id === m[1]);
      if (methode === "DELETE") { eintraege = eintraege.filter((x) => x.id !== m[1]); return json({ ok: true }); }
      if (methode === "PUT") { Object.assign(e, rumpf); return json(e); }
      if (m[2]) { e.bestaetigt = "2026-12-27T14:00:00"; delete e.veraltet; return json(e); }
      return json(e);
    }
    return json({});
  };
  createRoot(document.getElementById("root")).render(
    <div className="p-4 text-sm">
      <button data-oeffnen onClick={() => window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: "wissen" }))}>Wissen</button>
      <button data-teilen-wissen onClick={() => window.dispatchEvent(new CustomEvent("wissen:neu", { detail: { text: "Geteilter Text" } }))}>teilen</button>
      <Wissen />
      <DialogHost />
    </div>,
  );
} else {
  createRoot(document.getElementById("root")).render(
    <div className="flex h-dvh flex-col">
      <Workspace tab="chat" viewMode="windows" panels={panels} />
    </div>,
  );
}
