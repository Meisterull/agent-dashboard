import { useEffect, useRef, useState } from "react";
import {
  closeTask,
  requeueTask,
  getAgents,
  getAutomatik,
  getTasks,
  markEnvelopeRead,
  markInboxRead,
  setAutomatik,
  liegezeitAktion,
  setAutomatikWeckt,
  weckeAutomatik,
  setNotaus,
  getOutboxEintrag,
  getInboxTask,
  getAgentArchiv,
} from "../api";
import { bestaetigen, melden } from "./Dialog";
import FreigabenDialog from "./FreigabenDialog";
import GeheimnisseAbschnitt from "./GeheimnisseAbschnitt";
import Erinnerungen from "./Erinnerungen";
import VorgaengeDialog from "./VorgaengeDialog";
import PaketeDialog from "./PaketeDialog";
import TagesberichtDialog from "./TagesberichtDialog";
import AgentEinstellungen from "./AgentEinstellungen";
import GesundheitDialog from "./GesundheitDialog";
import Sitzungsverbrauch from "./Sitzungsverbrauch";
import KontoAbzeichen from "./KontoAbzeichen";
import { kennung } from "../sitzungKennung";
import RollenDialog from "./RollenDialog";
import ZeitplaeneDialog from "./ZeitplaeneDialog";
import { t } from "../sprache";
import Ereignisse from "./Ereignisse";

const STATUS_COLORS = {
  pending: "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
  running: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300",
  done: "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300",
  error: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
  needs_confirm:
    "bg-purple-100 text-purple-700 dark:bg-purple-950 dark:text-purple-300",
  gesperrt: "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300",
};

// So oft reiht die Pflege einen verstummten Watcher-Lauf zurück, bevor sie den
// Task aufgibt (Mailbox.requeue_stale, max_versuche).
const PFLEGE_MAX_VERSUCHE = 3;

function StatusBadge({ status }) {
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
        STATUS_COLORS[status] ||
        "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
      }`}
    >
      {t(status)}
    </span>
  );
}

// Lauf-Daten des Watchers (Issues #37–#39) sichtbar machen. „done" mit
// verweigerten Aufrufen sah bisher aus wie ein glatter Erfolg — der Grund
// stand nur im log-Feld, am Handy praktisch unsichtbar. Ebenso der Timeout:
// „error" sagte nicht, dass die Arbeit fortsetzbar in einer Sitzung liegt.
function LaufAbzeichen({ lauf }) {
  if (!lauf) return null;
  const gelb =
    "rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 dark:bg-amber-900/50 dark:text-amber-200";
  return (
    <>
      {lauf.timeout && (
        <span className={gelb} title={lauf.timeout}>
          ⏱ {lauf.fortsetzbar ? t("abgebrochen · fortsetzbar") : t("abgebrochen")}
        </span>
      )}
      {/* Issue #76: am Kostendeckel angehalten — kein Fehlschlag */}
      {lauf.budget_erreicht && (
        <span className={gelb} title={t("Kostendeckel erreicht — der Lauf wurde angehalten")}>
          💰 {lauf.fortsetzbar ? t("angehalten · fortsetzbar") : t("angehalten")}
        </span>
      )}
      {lauf.verweigert?.length > 0 && (
        <span className={gelb} title={t("einzelne Werkzeug-Aufrufe wurden verweigert")}>
          ⚠ {t("mit Einschränkungen")}
        </span>
      )}
      {lauf.sitzung === "fortgesetzt" && (
        <span
          className="rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-medium text-sky-800 dark:bg-sky-900/50 dark:text-sky-200"
          title={
            t("Lauf hat die vorherige Claude-Sitzung fortgesetzt") +
            (lauf.sitzung_grund ? ` (${lauf.sitzung_grund})` : "")
          }
        >
          ↻
        </span>
      )}
    </>
  );
}

// Aufgeklappte Einzelheiten eines Laufs: was verweigert wurde, warum
// abgebrochen wurde, und die Sitzung zum Übernehmen im Terminal.
// Claude-Konto (F14) zu einer Kennung aus Ergebnis/Verbrauch; unbekannte
// Kennung (Konto inzwischen gelöscht) erscheint grau mit ihrem Namen.
export function kontoVon(id, konten) {
  const kennung = id || "konto1";
  return (konten || []).find((k) => k.id === kennung) || { id: kennung, name: kennung, farbe: "grau" };
}

function LaufDetails({ lauf, log, verbrauch, konten }) {
  if (!lauf && !log) return null;
  return (
    <div
      className="mt-1 space-y-1 border-t border-slate-200 pt-1 text-[11px] text-slate-500 dark:border-slate-700 dark:text-slate-400"
      onClick={(e) => e.stopPropagation()}
    >
      {lauf?.timeout && <div>⏱ {lauf.timeout}</div>}
      {lauf?.budget_erreicht && (
        <div>
          💰 {lauf.budget ? t("Kostendeckel {0} $ erreicht", Number(lauf.budget).toFixed(2)) : t("Kostendeckel erreicht")}
          {" — "}
          {t("bei Abo-Anmeldung ist der Betrag eine Schätzung von Claude Code")}
        </div>
      )}
      {/* Issue #78: Subagenten dieses Laufs — gestartet, gesperrt, was sie kosteten */}
      {lauf?.subagenten?.gestartet > 0 && (
        <div>
          🤖 {t("{0} Subagent(en)", lauf.subagenten.gestartet)}
          {Object.keys(lauf.subagenten.typen || {}).length > 0
            ? `: ${Object.entries(lauf.subagenten.typen).map(([typ, n]) => `${typ} ×${n}`).join(", ")}`
            : ""}
        </div>
      )}
      {lauf?.subagenten_modus === "aus" && <div>🤖 {t("Subagenten waren für diesen Lauf gesperrt")}</div>}
      {lauf?.subagenten_modus === "bibliothek" && <div>🤖 {t("Subagenten: nur die Bibliothek des Dashboards")}</div>}
      {/* F14: mit welchem Claude-Konto der Lauf lief (ohne Angabe = Konto 1) */}
      {verbrauch && (
        <div>
          {t("Konto:")} <KontoAbzeichen konto={kontoVon(verbrauch.konto, konten)} />
        </div>
      )}
      {verbrauch?.modelle && (
        <div className="font-mono">
          {Object.entries(verbrauch.modelle).map(([m, k]) => `${m}: ${Number(k).toFixed(2)} $`).join(" · ")}
        </div>
      )}
      {lauf?.budget_ignoriert && (
        <div className="text-amber-600 dark:text-amber-400">
          💰 {t("Kostendeckel ignoriert — Claude Code auf dieser Maschine kennt --max-budget-usd noch nicht")}
        </div>
      )}
      {/* Issue #72: Reasoning-Stufe des Laufs und woher sie kam */}
      {lauf?.effort && (
        <div>
          🧠 {t("Reasoning {0}", lauf.effort)}
          {lauf.effort_quelle ? ` (${t("aus: {0}", lauf.effort_quelle)})` : ""}
        </div>
      )}
      {lauf?.effort_ignoriert && (
        <div className="text-amber-600 dark:text-amber-400">
          🧠 {t("Reasoning-Stufe ignoriert — Claude Code auf dieser Maschine kennt --effort noch nicht")}
        </div>
      )}
      {(lauf?.verweigert || []).map((v, i) => (
        <div key={i} className="break-all">
          ⚠ {t("verweigert")}: <span className="font-mono">{v.tool}</span>
          {v.eingabe ? <span className="font-mono"> · {v.eingabe}</span> : null}
        </div>
      ))}
      {lauf?.session_id && (
        <div className="break-all">
          {t("Sitzung übernehmen")}:{" "}
          <span className="select-all font-mono">claude --resume {lauf.session_id}</span>
          {lauf.kontext ? ` · ${t("Kontext {0}", fmtTok(lauf.kontext))}` : ""}
          {lauf.modell ? ` · ${lauf.modell}` : ""}
          {lauf.thread ? ` · ${t("Vorgang {0}", lauf.thread)}` : ""}
        </div>
      )}
      {/* Issue #44: warum die Sitzung neu begann (oder fortgesetzt wurde) —
          sonst merkt niemand, dass das Gedächtnis nie greift. */}
      {lauf?.sitzung && (
        <div className="break-all">
          {lauf.sitzung === "fortgesetzt" ? "↻ " : "🆕 "}
          {lauf.sitzung === "fortgesetzt" ? t("Sitzung fortgesetzt") : t("neue Sitzung")}
          {lauf.sitzung_grund ? `: ${lauf.sitzung_grund}` : ""}
        </div>
      )}
      {log && <pre className="whitespace-pre-wrap break-all font-mono text-[10px]">{log}</pre>}
    </div>
  );
}

// Automatikmodus (Issue #12): Punkt-Farbe = ECHTER Watcher-Zustand des Agenten.
const AUTO_DOT = {
  an: "bg-green-500",
  startet: "bg-amber-400 animate-pulse",
  stoppt: "bg-amber-400 animate-pulse",
  fehler: "bg-red-500",
  // Review N: der Zustand existierte im Backend (rc=1-Sperre), war im
  // Panel aber unsichtbar — der Toggle wirkte einfach "kaputt".
  gesperrt: "bg-red-700",
};

// Pollt alle 8 s die Mailboxen ALLER Agenten (nicht nur des angezeigten):
// die Anzeige aktualisiert sich so von selbst, und Statuswechsel auf
// done/error/needs_confirm melden sich über onAttention nach oben (App lässt
// dann den Agenten-Reiter rot blinken). Der erste Durchlauf ist nur Basis —
// alte fertige Tasks sollen beim Laden der Seite nicht blinken.
const ALERT_STATUS = ["done", "error", "needs_confirm", "neu"];

// Nicht-Task-Eingänge (Issue #33): die lagen zwar immer in der Inbox, waren am
// Dashboard aber unsichtbar — nur die MCP-Tools kamen dran. Deutsche Etiketten,
// weil die Karte sonst "message"/"response" zeigt und niemand den Unterschied
// zwischen Antwort (auf meine Rückfrage) und Ergebnis (eines Tasks) kennt.
const KIND_LABEL = {
  message: "Nachricht",
  answer: "Antwort",
  response: "Ergebnis",
  question: "Rückfrage",
};

function kurzZeit(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const heute = new Date().toDateString() === d.toDateString();
  return heute
    ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString([], { day: "2-digit", month: "2-digit" });
}

// Tokenzahlen kompakt (Verbrauchszähler, St.3): 1234 → "1 k", 2500000 → "2.5 M".
// Grenze 999 500 statt 1e6 (Bug-Hunt N10): 999 999 rundete sonst zu „1000 k"
const fmtTok = (n) =>
  n >= 999500
    ? (n / 1e6).toFixed(1) + " M"
    : n >= 1e3
      ? Math.round(n / 1e3) + " k"
      : String(n || 0);

// Verdecktes Panel (Handy-Tab/Tab-Modus): so lange darf der letzte Stand alt
// sein, bevor der 8-s-Takt wieder lädt — das Blinken kommt dann etwas später,
// dafür ruckelt das sichtbare Panel beim Scrollen nicht von fremden Salven.
const VERDECKT_MS = 30000;

// Liegezeit eines wartenden Tasks in Minuten (Issue #59)
const wartetMin = (tk) => {
  const seit = Date.parse(tk.created_at || "");
  return Number.isFinite(seit) ? Math.max(0, Math.floor((Date.now() - seit) / 60000)) : 0;
};
const dauerKurz = (min) =>
  min >= 2880 ? `${Math.round(min / 1440)} d` : min >= 120 ? `${Math.round(min / 60)} h` : `${min} min`;
// Issue #69: wie lange hat sich der Bearbeiter eines beanspruchten Tasks nicht
// mehr gemeldet? Maßgeblich ist der jüngere Stempel — wie in der Pflege.
const stillMin = (tk) => {
  const zeiten = [tk.zuletzt_aktiv, tk.claimed_at]
    .map((z) => Date.parse(z || ""))
    .filter(Number.isFinite);
  return zeiten.length ? Math.max(0, Math.floor((Date.now() - Math.max(...zeiten)) / 60000)) : 0;
};
// Ab hier ist die Stille auffällig: ein Watcher meldet sich alle 10 min, eine
// Sitzung baut auch mal zwei Stunden ohne Dashboard-Kontakt.
const STILL_AUFFAELLIG = { watcher: 30, sitzung: 120 };

const fmtBytes = (n) =>
  n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(0, Math.round((n || 0) / 1024))} KB`;

export default function AgentsPanel({ refreshKey, sichtbar = true, onAttention }) {
  const [agents, setAgents] = useState([]);
  const [selected, setSelected] = useState(null);
  const [tasksByAgent, setTasksByAgent] = useState({});
  const [auto, setAuto] = useState({ notaus: false, agents: {} });
  const [localKey, setLocalKey] = useState(0); // ↻-Button
  const [offline, setOffline] = useState(false); // letzter Poll fehlgeschlagen
  const [logOffen, setLogOffen] = useState(false); // Automatik-Log aufgeklappt
  const [rollenOffen, setRollenOffen] = useState(false); // Rollen-Dialog (St.1)
  const [plaeneOffen, setPlaeneOffen] = useState(false); // Zeitpläne-Dialog (St.2)
  const [verbrauchOffen, setVerbrauchOffen] = useState(false); // Tages-Aufriss (St.3)
  const [raeumt, setRaeumt] = useState(false); // "alles gelesen" läuft gerade
  // Monatsarchiv (Issue #60): { agent, eintraege, speicher } — nur auf Knopfdruck
  const [archiv, setArchiv] = useState(null);
  const [freigabenOffen, setFreigabenOffen] = useState(false); // Dialog (Issue #56)
  const [vorgaengeOffen, setVorgaengeOffen] = useState(null); // null | {start} (Issue #58)
  const [paketeOffen, setPaketeOffen] = useState(false); // Deploy-Panel (Issue #61)
  const [einstellungenOffen, setEinstellungenOffen] = useState(false); // Agent bearbeiten (#73)
  const [sitzOffen, setSitzOffen] = useState(false); // Einzelheiten „was läuft" (#75)
  // Gesundheit der Maschinen (Issue #77) — auch per Push-Tipp (?zeige=gesundheit)
  const [gesundheitOffen, setGesundheitOffen] = useState(
    () => new URLSearchParams(window.location.search).get("zeige") === "gesundheit",
  );
  useEffect(() => {
    const zeige = (e) => e.detail === "gesundheit" && setGesundheitOffen(true);
    window.addEventListener("dashboard:zeige", zeige);
    return () => window.removeEventListener("dashboard:zeige", zeige);
  }, []);
  // Tagesbericht (Issue #63) — auch per Push-Tipp: /?zeige=bericht beim Start
  // bzw. das Ereignis dashboard:zeige in der schon laufenden App.
  const [berichtOffen, setBerichtOffen] = useState(
    () => new URLSearchParams(window.location.search).get("zeige") === "bericht",
  );
  useEffect(() => {
    const zeige = (e) => e.detail === "bericht" && setBerichtOffen(true);
    window.addEventListener("dashboard:zeige", zeige);
    return () => window.removeEventListener("dashboard:zeige", zeige);
  }, []);
  // Antippen klappt eine Task-Karte auf (F1 light): Instruction/Ergebnis
  // sind sonst auf eine truncate-Zeile gestutzt und der Volltext war gar
  // nicht erreichbar — auf dem Handy gibt es auch keine Tooltips.
  const [offen, setOffen] = useState(() => new Set()); // "box/task_id"
  // Ungekürzte Antworten, beim Aufklappen nachgeladen (Issue #41).
  const [voll, setVoll] = useState({}); // "agent/task_id" -> Response
  const toggleOffen = (key) =>
    setOffen((s) => {
      const n = new Set(s);
      if (n.has(key)) n.delete(key);
      else n.add(key);
      return n;
    });
  const prevRef = useRef(null); // "agent/box/task_id" -> status
  const tasksRef = useRef({}); // letzter bekannter Stand je Agent
  const onAttentionRef = useRef(onAttention);
  onAttentionRef.current = onAttention;
  const sichtbarRef = useRef(sichtbar);
  sichtbarRef.current = sichtbar;
  const letzterLoadRef = useRef(0);
  const loadRef = useRef(null);

  useEffect(() => {
    let stale = false;
    const load = async () => {
      letzterLoadRef.current = Date.now();
      try {
        getAutomatik()
          .then((a) => !stale && setAuto(a))
          .catch(() => {});
        const d = await getAgents();
        if (stale) return;
        setAgents(d.agents);
        // Verschwundener Agent (Verbindung gelöscht) → Auswahl zurücksetzen
        // (Review N: das Panel zeigte sonst dauerhaft einen Geist).
        setSelected((s) =>
          s && d.agents.includes(s) ? s : d.agents[0] || null,
        );
        const pairs = await Promise.all(
          d.agents.map((a) =>
            getTasks(a)
              .then((t) => [a, t])
              .catch(() => null),
          ),
        );
        if (stale) return;
        const byAgent = Object.fromEntries(pairs.filter(Boolean));
        // Agenten, deren Task-Abruf gescheitert ist, behalten ihren letzten
        // Stand — sonst verschwinden ihre Aufgaben kurz aus dem Panel und
        // blinken beim nächsten erfolgreichen Poll als „neu" wieder auf.
        const merged = Object.fromEntries(
          d.agents.map((a) => [a, byAgent[a] || tasksRef.current[a]]),
        );
        tasksRef.current = merged;
        setOffline(pairs.some((p) => !p));
        setTasksByAgent(merged);
        const snap = {};
        for (const [a, t] of Object.entries(merged)) {
          for (const box of ["inbox", "outbox"])
            for (const task of t?.[box] || [])
              snap[`${a}/${box}/${task.task_id}`] = task.status;
          // Eine neue Nachricht soll genauso auffallen wie ein fertiger Task
          // (Issue #33): unbekannter Schlüssel + Status "neu" -> Reiter blinkt.
          for (const m of t?.messages || []) snap[`${a}/msg/${m.id}`] = "neu";
        }
        // Bug-Hunt N8: nur Agenten vergleichen, für die es schon einen Stand
        // gab — scheiterte ihr erster Abruf, blinkte der Reiter sonst beim
        // ersten erfolgreichen für längst erledigte Tasks.
        const prev = prevRef.current;
        const kannteSchon = prev?.gesehen || new Set();
        if (
          prev &&
          Object.entries(snap).some(
            ([k, st]) =>
              ALERT_STATUS.includes(st) &&
              kannteSchon.has(k.split("/")[0]) &&
              prev.stand[k] !== st,
          )
        )
          onAttentionRef.current?.();
        prevRef.current = {
          stand: snap,
          gesehen: new Set(Object.entries(merged).filter(([, t]) => t).map(([a]) => a)),
        };
      } catch {
        // Letzten bekannten Stand STEHEN lassen — ein einzelner
        // fehlgeschlagener Poll (Reload des Containers, kurzer Netzhänger)
        // darf das Panel nicht leerräumen; nur der Hinweis geht an.
        if (!stale) setOffline(true);
      }
    };
    loadRef.current = load;
    load();
    // Im Hintergrund-Tab nicht pollen (7 Requests alle 8 s); beim
    // Zurückkommen sofort einmal laden statt bis zum nächsten Takt zu warten.
    // Verdeckt (anderer Panel-Tab offen) reicht der gestreckte Takt.
    const t = setInterval(() => {
      if (document.hidden) return;
      if (!sichtbarRef.current && Date.now() - letzterLoadRef.current < VERDECKT_MS)
        return;
      load();
    }, 8000);
    const onVisible = () => {
      if (!document.hidden) load();
    };
    document.addEventListener("visibilitychange", onVisible);
    // Live-Events (F4): Mailbox-Änderung → sofort nachladen statt bis zum
    // nächsten 8-s-Poll zu warten; das Polling bleibt Fallback. Verdeckt
    // NICHT sofort laden — während eines Agenten-Laufs käme sonst alle paar
    // Sekunden eine Salve, die das sichtbare Panel beim Scrollen ruckeln
    // lässt; der gestreckte Takt holt den Stand (und das Blinken) nach.
    const onLive = () => {
      if (!document.hidden && sichtbarRef.current) load();
    };
    window.addEventListener("live:mailbox", onLive);
    return () => {
      stale = true;
      clearInterval(t);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("live:mailbox", onLive);
    };
  }, [refreshKey, localKey]);

  // Beim Aufdecken sofort aktualisieren — der gestreckte Verdeckt-Takt darf
  // bis zu 30 s alten Stand zeigen, der Blick aufs Panel aber nicht.
  const warSichtbarRef = useRef(sichtbar);
  useEffect(() => {
    if (sichtbar && !warSichtbarRef.current) loadRef.current?.();
    warSichtbarRef.current = sichtbar;
  }, [sichtbar]);

  const tasks = selected ? tasksByAgent[selected] : null;
  const autoInfo = selected ? auto.agents?.[selected] : null;
  // Aufklappbares Fortschritts-Log (Watcher-Ausgabe, Issue #18): nur beim
  // Dazukommen neuer Zeilen ans Ende scrollen — sonst würde der 8-s-Poll den
  // Leser alle paar Sekunden nach unten reißen.
  const logText = (autoInfo?.log || []).join("\n");
  const logRef = useRef(null);
  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [logText, logOffen]);
  const autoAktiv = Object.values(auto.agents || {}).some((a) =>
    ["an", "startet", "stoppt"].includes(a.status),
  );

  // Hängengebliebenen Task von Hand abschließen (Agent antwortet nicht mehr).
  const forceClose = async (taskId) => {
    if (
      !(await bestaetigen({
        title: t("Task schließen"),
        text: t("Task {0} ohne Ergebnis schließen?", taskId),
        ok: t("Schließen"),
        danger: true,
      }))
    )
      return;
    try {
      await closeTask(selected, taskId);
      setLocalKey((k) => k + 1);
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Schließen fehlgeschlagen: {0}", e.message) });
    }
  };

  // Beanspruchten Task zurück in die Inbox (Issue #69): sein Bearbeiter ist
  // weg (Watcher beendet, Sitzung geschlossen) — sonst hinge er ewig „in Arbeit".
  const zurueckreihen = async (taskId) => {
    if (
      !(await bestaetigen({
        title: t("Zurück in die Inbox"),
        text: t(
          "Task {0} zurück in die Inbox reihen?\nArbeitet doch noch jemand daran, läuft er womöglich doppelt.",
          taskId,
        ),
        ok: t("Zurückreihen"),
      }))
    )
      return;
    try {
      await requeueTask(selected, taskId);
      setLocalKey((k) => k + 1);
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Zurückreihen fehlgeschlagen: {0}", e.message) });
    }
  };

  // Inbox aufräumen (Issue #21): Antworten stapeln sich, wenn hier jemand nur
  // beauftragt und mitliest — mark_read ruft dann nie einer. Ein Klick statt
  // 70. Offene Tasks und Rückfragen fasst der Server dabei nicht an.
  const inboxLeeren = async () => {
    if (
      !(await bestaetigen({
        title: t("Inbox aufräumen"),
        text: t(
          "Alle erledigten Eingänge von '{0}' ins Archiv legen?\nOffene Tasks und Rückfragen bleiben liegen.",
          selected,
        ),
        ok: t("Archivieren"),
      }))
    )
      return;
    setRaeumt(true);
    try {
      const { archiviert } = await markInboxRead(selected);
      setLocalKey((k) => k + 1);
      if (!archiviert)
        melden({ title: t("Inbox"), text: t("Nichts zu archivieren — die Inbox ist schon sauber.") });
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Aufräumen fehlgeschlagen: {0}", e.message) });
    } finally {
      setRaeumt(false);
    }
  };

  // Eine gelesene Nachricht wegräumen (Issue #33). Offene Rückfragen bleiben
  // davon ausgenommen: sie hier zu archivieren nähme sie aus dem Banner,
  // ohne dass jemand geantwortet hätte — dafür gibt es das ✕ dort (#23).
  const nachrichtArchivieren = async (id) => {
    try {
      await markEnvelopeRead(selected, id);
      setLocalKey((k) => k + 1);
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Archivieren fehlgeschlagen: {0}", e.message) });
    }
  };

  // Automatikmodus: Watcher auf dem Agenten-PC per Klick an/aus (Issue #12).
  const toggleAutomatik = async () => {
    const ziel = !autoInfo.gewuenscht;
    // Issue #65: was außer Tasks weckt, wird beim Einschalten SICHTBAR gewählt
    // statt versteckt in agents.yaml — sonst bleibt Post still liegen.
    const wecktSchon = (autoInfo.weckt || []).some((a) => a !== "task");
    let weckt;
    if (ziel) {
      const wahl = await bestaetigen({
        title: t("Automatik einschalten"),
        text: t(
          "Automatik für '{0}' einschalten?\nClaude Code arbeitet dann UNBEAUFSICHTIGT Tasks aus der Inbox ab.",
          selected,
        ),
        ok: t("Einschalten"),
        haken: {
          label: t(
            "Auch Nachrichten, Ergebnisse und Rückfragen wecken die Automatik (kostet je Weckruf einen Lauf). Ohne Haken bleibt solche Post liegen.",
          ),
          initial: wecktSchon,
        },
      });
      if (!wahl) return;
      if (wahl.haken !== wecktSchon)
        weckt = wahl.haken ? ["message", "response", "question"] : [];
    }
    try {
      setAuto(await setAutomatik(selected, ziel, weckt));
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Umschalten fehlgeschlagen: {0}", e.message) });
    }
  };

  // Issue #65: liegende Post, auf die die Automatik nicht reagiert.
  const jetztWecken = async () => {
    try {
      const antwort = await weckeAutomatik(selected);
      setAuto(antwort);
      if (!antwort.geweckt?.length)
        melden({
          title: t("Weckruf"),
          text: antwort.gebremst?.length
            ? t("Schleifenschutz: von {0} kamen in der letzten Stunde schon zu viele Weckrufe.", antwort.gebremst.join(", "))
            : t("Nichts zu wecken — die Einträge wurden schon einmal als Weckruf eingestellt."),
        });
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Weckruf fehlgeschlagen: {0}", e.message) });
    }
  };
  const immerWecken = async () => {
    try {
      setAuto(await setAutomatikWeckt(selected, ["message", "response", "question"]));
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Umschalten fehlgeschlagen: {0}", e.message) });
    }
  };

  const toggleNotaus = async () => {
    if (
      !auto.notaus &&
      !(await bestaetigen({
        title: t("Not-Aus"),
        text: t("Not-Aus: ALLE Automatiken sofort hart stoppen?"),
        ok: t("Stoppen"),
        danger: true,
      }))
    )
      return;
    try {
      setAuto(await setNotaus(!auto.notaus));
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Not-Aus fehlgeschlagen: {0}", e.message) });
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* flex-wrap: mit ⚙ und 🔔 passt die Knopfreihe am Handy nicht mehr in
          eine Zeile — sie bricht um, statt die Seite waagerecht zu dehnen */}
      <div className="flex flex-wrap items-center gap-1 border-b bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400">
        <span className="min-w-[8rem] flex-1">{t("MCP-Monitor · Aufgaben")}</span>
        {offline && (
          <span
            title={t("Letzte Aktualisierung fehlgeschlagen — angezeigt wird der letzte bekannte Stand.")}
            className="rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-700 dark:bg-amber-950 dark:text-amber-300"
          >
            {t("Verbindung gestört")}
          </span>
        )}
        {(autoAktiv || auto.notaus) && (
          <button
            onClick={toggleNotaus}
            title={
              auto.notaus
                ? t("Not-Aus lösen — eingeschaltete Automatiken starten wieder")
                : t("Not-Aus: alle Automatiken sofort hart stoppen")
            }
            className={`rounded px-1.5 py-0.5 font-semibold ${
              auto.notaus
                ? "bg-red-600 text-white"
                : "text-red-600 hover:bg-red-100 dark:text-red-400 dark:hover:bg-red-950"
            }`}
          >
            ⏻ {auto.notaus ? t("Not-Aus aktiv") : t("Not-Aus")}
          </button>
        )}
        <button
          onClick={() => setPlaeneOffen(true)}
          title={t("Zeitpläne — Tasks zur Uhrzeit, einmalig oder wiederkehrend")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          ⏰
        </button>
        <button
          onClick={() => setBerichtOffen(true)}
          title={t("Tagesbericht — erledigt, Kosten, Offenes je Agent")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          📋
        </button>
        <button
          onClick={() => setGesundheitOffen(true)}
          title={t("Gesundheit — Claude Code, Anmeldung, MCP-Kanal, wer das Postfach liest, offene Post")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          🩺
        </button>
        <button
          // Issue #70: die Liste gehört dem Banner (MeineErinnerungen.jsx) —
          // dasselbe Ereignis wie der Push-Tipp öffnet sie.
          onClick={() => window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: "erinnerungen" }))}
          title={t("Meine Erinnerungen — was Agenten mir hinterlegt haben")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          🔔
        </button>
        <button
          onClick={() => setPaketeOffen(true)}
          title={t("Deploy-Pakete — was steht an, was ist live")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          📦
        </button>
        <button
          onClick={() => setVorgaengeOffen({ start: null })}
          title={t("Vorgänge — einen Auftrag über alle Agenten verfolgen")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          {t("Vorgänge")}
        </button>
        {selected && (
          <button
            onClick={() => setEinstellungenOffen(true)}
            title={t("Agent bearbeiten — Modell, Rechte, Automatik, Kosten")}
            className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
          >
            ⚙
          </button>
        )}
        {selected && (
          <button
            onClick={() => setFreigabenOffen(true)}
            title={t("Freigaben und Geheimnisse dieses Agenten")}
            className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
          >
            🔐
          </button>
        )}
        <button
          onClick={() => setRollenOffen(true)}
          title={t("Rollen verwalten — Prompt und Rechte je Task-Lauf")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          {t("Rollen")}
        </button>
        <button
          onClick={() => setLocalKey((k) => k + 1)}
          title={t("jetzt aktualisieren")}
          className="rounded px-1.5 py-0.5 hover:bg-slate-200 dark:hover:bg-slate-800"
        >
          ↻
        </button>
      </div>
      <div className="flex flex-wrap gap-1 border-b p-2 dark:border-slate-700">
        {agents.length === 0 && (
          <span className="text-xs text-slate-400">{t("keine Agenten")}</span>
        )}
        {agents.map((a) => {
          const st = auto.agents?.[a];
          // Ungelesene Nachrichten am Kopf (Issue #33): am Handy sieht man so
          // ohne Aufklappen, bei WEM etwas liegt.
          const post = (tasksByAgent[a]?.messages || []).length;
          return (
            <button
              key={a}
              onClick={() => setSelected(a)}
              className={`rounded px-2 py-0.5 font-mono text-xs ${
                selected === a
                  ? "bg-blue-600 text-white"
                  : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
              }`}
            >
              {a}
              {post > 0 && (
                <span
                  title={t("{0} ungelesene Nachricht(en)", post)}
                  className={`ml-1 rounded-full px-1 text-[10px] font-semibold ${
                    selected === a
                      ? "bg-white/25 text-white"
                      : "bg-sky-600 text-white"
                  }`}
                >
                  {post}
                </span>
              )}
              {st && (st.status !== "aus" || st.gewuenscht) && (
                <span
                  title={t("Automatik: {0}", t(st.status))}
                  className={`ml-1 inline-block h-1.5 w-1.5 rounded-full align-middle ${
                    AUTO_DOT[st.status] || "bg-slate-400"
                  }`}
                />
              )}
            </button>
          );
        })}
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto p-3 text-xs">
        {/* Was läuft (Issue #75): von der Sitzung selbst gemeldet — sonst
            „unbekannt", nie eine Vermutung. Antippen zeigt die Einzelheiten. */}
        {selected && tasks && (
          <div data-sitzungen className="rounded bg-slate-50 px-1.5 py-1 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
            <button
              onClick={() => setSitzOffen((v) => !v)}
              className="flex w-full flex-wrap items-center gap-1 text-left"
            >
              <span>{t("Sitzung:")}</span>
              {(tasks.sitzungen || []).filter(kennung).length === 0 ? (
                <span className="text-slate-400">{t("unbekannt")}</span>
              ) : (
                (tasks.sitzungen || []).filter(kennung).slice(0, 3).map((s) => (
                  <span
                    key={s.projekt || "-"}
                    className="rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-[10px] text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
                  >
                    {kennung(s)}
                  </span>
                ))
              )}
              {kennung({ modell: tasks.profil?.model, effort: tasks.profil?.effort }) && (
                <span className="text-slate-400">
                  · {t("eingestellt: {0}", kennung({ modell: tasks.profil?.model, effort: tasks.profil?.effort }))}
                </span>
              )}
              {/* F14: eingestelltes Claude-Konto dieses Agenten */}
              {tasks.konto && (
                <KontoAbzeichen
                  konto={tasks.konto}
                  title={tasks.konto.fehler || t("Claude-Konto dieses Agenten (Agent bearbeiten → Allgemein)")}
                  className="ml-auto"
                />
              )}
            </button>
            {sitzOffen && (
              <div className="mt-1 space-y-0.5 text-[11px]">
                {(tasks.sitzungen || []).length === 0 && (
                  <div>{t("Keine Sitzung hat sich gemeldet. Eine Sitzung meldet Modell und Reasoning-Stufe mit dem Tool session_status (die Inbox-Wache tut das beim Start).")}</div>
                )}
                {(tasks.sitzungen || []).map((s) => (
                  <div key={s.projekt || "-"} className="break-words">
                    <span className="font-mono">{s.modell || "?"}</span>
                    {s.effort ? ` · ${s.effort}` : ""}
                    {s.projekt ? ` · ${s.projekt}` : ""} · {t("gemeldet vor {0}", dauerKurz(s.minuten))}
                    {s.quelle === "telemetrie" ? ` · ${t("aus der Verbrauchsmeldung")}` : ""}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        {/* Verbrauch der Sitzungen von Hand (Issue #74) */}
        {selected && tasks?.sitzungsverbrauch && <Sitzungsverbrauch daten={tasks.sitzungsverbrauch} konten={tasks.konten} />}
        {autoInfo && (
          <div className="rounded bg-slate-50 p-1.5 dark:bg-slate-800">
            <div className="flex items-center gap-2">
              <button
                onClick={toggleAutomatik}
                disabled={auto.notaus || (!autoInfo.gewuenscht && !autoInfo.startbar)}
                title={
                  auto.notaus
                    ? t("Not-Aus aktiv — erst lösen")
                    : autoInfo.gewuenscht
                      ? t("Automatik ausschalten (laufender Task darf fertig werden)")
                      : autoInfo.startbar
                        ? t("Automatik einschalten: Inbox selbständig abarbeiten")
                        : t("keine nutzbare SSH-Verbindung (key_file fehlt?)")
                }
                className={`rounded px-2 py-0.5 font-semibold disabled:opacity-40 ${
                  autoInfo.gewuenscht
                    ? "bg-sky-500 text-white"
                    : "bg-slate-200 text-slate-700 hover:bg-slate-300 dark:bg-slate-700 dark:text-slate-200 dark:hover:bg-slate-600"
                }`}
              >
                ▶ {t("Automatik")}
              </button>
              <StatusBadge
                status={
                  { an: "running", fehler: "error" }[autoInfo.status] || autoInfo.status
                }
              />
              <span className="flex-1 truncate text-slate-500 dark:text-slate-400">
                {auto.notaus ? t("Not-Aus aktiv") : autoInfo.detail}
              </span>
              {/* Fortschritts-Log aufklappbar statt nur als Hover-Tooltip —
                  auf dem Handy war der Verlauf sonst gar nicht erreichbar. */}
              {logText && (
                <button
                  onClick={() => setLogOffen((v) => !v)}
                  title={logOffen ? t("Log einklappen") : t("Fortschritts-Log anzeigen")}
                  className="shrink-0 rounded px-1 text-slate-400 hover:bg-slate-200 hover:text-slate-600 dark:hover:bg-slate-700 dark:hover:text-slate-300"
                >
                  {logOffen ? "▾" : "▸"} {t("Roh-Log ({0})", autoInfo.log.length)}
                </button>
              )}
            </div>
            {/* Issue #36: die Automatik führt von sich aus nur Tasks aus. Liegt
                Post, auf die sie nicht reagiert, sagt das Panel es — sonst
                wartet man am Handy auf eine Reaktion, die nie kommt. */}
            {autoInfo.gewuenscht && autoInfo.ungeweckt > 0 && (
              <div className="mt-1 text-[11px] text-amber-700 dark:text-amber-300">
                ✉ {t("{0} ungelesene Einträge — die Automatik reagiert darauf nicht", autoInfo.ungeweckt)}{" "}
                <span className="text-slate-400">
                  ({t("reagiert auf: {0}", (autoInfo.weckt || ["task"]).join(", "))})
                </span>{" "}
                <button
                  onClick={jetztWecken}
                  className="rounded border border-amber-400 px-1.5 py-0.5 hover:bg-amber-100 dark:hover:bg-amber-900/40"
                >
                  {t("Jetzt wecken")}
                </button>{" "}
                <button
                  onClick={immerWecken}
                  className="rounded border border-amber-400 px-1.5 py-0.5 hover:bg-amber-100 dark:hover:bg-amber-900/40"
                >
                  {t("Künftig immer wecken")}
                </button>
              </div>
            )}
            {/* Issue #59: Handbetrieb und Tasks liegen über der Schwelle —
                gleich hier abarbeiten lassen oder die Meldung zurückstellen. */}
            {!autoInfo.gewuenscht &&
              tasks?.liegezeit_schwelle > 0 &&
              (tasks.inbox || []).some(
                (tk) => tk.status === "pending" && wartetMin(tk) >= tasks.liegezeit_schwelle,
              ) && (
                <div className="mt-1 text-[11px] text-amber-700 dark:text-amber-300">
                  ⏳ {t("Tasks warten — die Automatik ist aus.")}{" "}
                  {autoInfo.startbar && (
                    <button
                      onClick={() =>
                        liegezeitAktion(selected, "automatik")
                          .then(() => setLocalKey((k) => k + 1))
                          .catch((e) => melden({ title: t("Fehler"), text: String(e.message || e) }))
                      }
                      title={t("Automatik einschalten, die liegenden Tasks abarbeiten lassen und danach wieder ausschalten")}
                      className="rounded border border-amber-400 px-1.5 py-0.5 hover:bg-amber-100 dark:hover:bg-amber-900/40"
                    >
                      {t("Per Automatik abarbeiten")}
                    </button>
                  )}{" "}
                  <button
                    onClick={() => liegezeitAktion(selected, "spaeter").catch(() => {})}
                    className="rounded border border-amber-400 px-1.5 py-0.5 hover:bg-amber-100 dark:hover:bg-amber-900/40"
                  >
                    {t("Später erinnern")}
                  </button>
                </div>
              )}
            {autoInfo.einmal && autoInfo.gewuenscht && (
              <div className="mt-1 text-[11px] text-slate-400">
                {t("Einmal-Lauf: die Automatik schaltet sich ab, sobald nichts mehr zu tun ist.")}
              </div>
            )}
            {/* Issue #55: Kostendeckel — Tagessumme und, wenn erreicht, der Halt */}
            {autoInfo.kosten && (
              <div
                className={`mt-1 text-[11px] ${
                  autoInfo.kosten.gesperrt
                    ? "font-medium text-red-600 dark:text-red-400"
                    : "text-slate-400"
                }`}
              >
                {autoInfo.kosten.gesperrt
                  ? t(
                      "⛔ Tagesgrenze erreicht ({0} $ von {1} $) — Automatik wartet auf deine Antwort im Rückfragen-Banner",
                      autoInfo.kosten.heute.toFixed(2),
                      autoInfo.kosten.grenze.toFixed(2),
                    )
                  : autoInfo.kosten.grenze > 0
                    ? t(
                        "Kosten heute {0} $ von {1} $",
                        autoInfo.kosten.heute.toFixed(2),
                        autoInfo.kosten.grenze.toFixed(2),
                      )
                    : null}
              </div>
            )}
            {logOffen && logText && (
              <pre
                ref={logRef}
                className="mt-1.5 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded bg-white p-1.5 font-mono text-[10px] leading-snug text-slate-600 dark:bg-slate-900 dark:text-slate-300"
              >
                {logText}
              </pre>
            )}
          </div>
        )}
        {/* Issue #57: Dateien im Zwischenspeicher, die diese Maschine noch
            nicht abgeholt hat (Token-Maschinen holen per fetch_file). */}
        {tasks?.abzuholen?.length > 0 && (
          <div className="rounded bg-slate-50 p-1.5 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-300">
            📥 {t("{0} Datei(en) warten auf Abholung", tasks.abzuholen.length)}:{" "}
            <span className="text-slate-400">
              {tasks.abzuholen
                .map((d) => `${d.name}${d.abgeholt ? " ✓" : ""} (${t("von {0}", d.von)})`)
                .join(", ")}
            </span>
          </div>
        )}
        <Erinnerungen agent={selected} refreshKey={localKey} />
        {/* Ereignis-Zeitleiste (Beobachtbarkeit): Läufe, Sitzungen,
            Verweigerungen, Fehlserien — dauerhaft, nicht nur der Roh-Log. */}
        <Ereignisse
          agent={selected}
          onTask={(id) => {
            setOffen((s) => {
              const n = new Set(s);
              n.add(`outbox/${id}`);
              return n;
            });
            const tk = (tasks?.outbox || []).find((x) => x.task_id === id);
            if (tk?.gekuerzt && !voll[`${selected}/${id}`])
              getOutboxEintrag(selected, id)
                .then((r) => setVoll((v) => ({ ...v, [`${selected}/${id}`]: r })))
                .catch(() => {});
          }}
        />
        {/* Verbrauchszähler (St.3): aus den result-Events der Läufe, vom
            Server aus der Outbox aggregiert. Antippen zeigt die letzten
            7 Tage. Rot = selbst gesetzte 5-h-Schwelle erreicht (Settings) —
            der Planer pausiert dann geplante Tasks dieses Agenten. */}
        {tasks?.verbrauch &&
          (tasks.verbrauch.heute.tasks > 0 ||
            tasks.verbrauch.fenster5h.tasks > 0 ||
            tasks.verbrauch.ueber_schwelle) && (
            <div
              onClick={() => setVerbrauchOffen((v) => !v)}
              className="cursor-pointer rounded bg-slate-50 p-1.5 dark:bg-slate-800"
            >
              <div
                className={`flex flex-wrap items-center gap-x-3 gap-y-0.5 ${
                  tasks.verbrauch.ueber_schwelle
                    ? "font-semibold text-red-600 dark:text-red-400"
                    : "text-slate-500 dark:text-slate-400"
                }`}
              >
                <span>
                  ⚡{" "}
                  {t(
                    "heute: {0} Tasks · {1} Tok · {2} $",
                    tasks.verbrauch.heute.tasks,
                    fmtTok(tasks.verbrauch.heute.tokens),
                    tasks.verbrauch.heute.kosten.toFixed(2),
                  )}
                </span>
                <span>
                  {t("5 h: {0} Tok", fmtTok(tasks.verbrauch.fenster5h.tokens))}
                  {tasks.verbrauch.schwelle > 0
                    ? ` / ${fmtTok(tasks.verbrauch.schwelle)}`
                    : ""}
                </span>
                {tasks.verbrauch.ueber_schwelle && (
                  <span>{t("Schwelle erreicht — geplante Tasks pausieren")}</span>
                )}
              </div>
              {verbrauchOffen && (
                <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">
                  {tasks.verbrauch.tage.map((tag) => (
                    <div key={tag.datum}>
                      {tag.datum}: {tag.tasks} · {fmtTok(tag.tokens)} Tok ·{" "}
                      {tag.kosten.toFixed(2)} $
                    </div>
                  ))}
                  {/* Issue #62: was kostet welches Modell (7 Tage) */}
                  {(tasks.verbrauch.modelle || []).map((m) => (
                    <div key={m.modell} className="font-mono">
                      {m.modell}: {m.tasks} · {fmtTok(m.tokens)} Tok · {m.kosten.toFixed(2)} $
                    </div>
                  ))}
                  {/* F14: … und welches Claude-Konto — nur, wenn mehr als Konto 1 im Spiel ist */}
                  {(tasks.verbrauch.konten || []).some((k) => k.konto !== "konto1") &&
                    tasks.verbrauch.konten.map((k) => (
                      <div key={k.konto} data-verbrauch-konto={k.konto}>
                        <KontoAbzeichen konto={kontoVon(k.konto, tasks.konten)} /> {k.tasks} · {fmtTok(k.tokens)} Tok ·{" "}
                        {k.kosten.toFixed(2)} $
                      </div>
                    ))}
                  {/* Issue #72: … und welche Reasoning-Stufe */}
                  {(tasks.verbrauch.stufen || []).map((s) => (
                    <div key={s.effort} className="font-mono">
                      🧠 {s.effort}: {s.tasks} · {fmtTok(s.tokens)} Tok · {s.kosten.toFixed(2)} $
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        {tasks && (
          <>
            <div>
              <div className="mb-1 flex items-center gap-1 font-semibold text-slate-500 dark:text-slate-400">
                <span className="flex-1">{t("Inbox ({0})", tasks.inbox.length)}</span>
                <button
                  onClick={inboxLeeren}
                  disabled={raeumt}
                  title={t("Alle erledigten Eingänge (Antworten, Nachrichten) ins Archiv legen. Offene Tasks und Rückfragen bleiben liegen.")}
                  className="rounded px-1.5 py-0.5 text-[10px] font-medium text-slate-500 hover:bg-slate-200 hover:text-slate-700 disabled:opacity-50 dark:text-slate-400 dark:hover:bg-slate-700 dark:hover:text-slate-200"
                >
                  {raeumt ? "…" : t("✓ alles gelesen")}
                </button>
              </div>
              {tasks.inbox.length === 0 ? (
                <p className="text-slate-400">{t("leer")}</p>
              ) : (
                tasks.inbox.map((tk) => (
                  <div
                    key={tk.task_id}
                    onClick={() => {
                      toggleOffen(`inbox/${tk.task_id}`);
                      // Bug-Hunt N9: lange Anweisungen kommen gekürzt — beim
                      // Aufklappen die vollständige einmal nachladen
                      const k = `${selected}/inbox/${tk.task_id}`;
                      if (!offen.has(`inbox/${tk.task_id}`) && tk.gekuerzt && !voll[k])
                        getInboxTask(selected, tk.task_id)
                          .then((r) => setVoll((v) => ({ ...v, [k]: r })))
                          .catch(() => {});
                    }}
                    className="mb-1 cursor-pointer rounded bg-slate-50 p-1.5 dark:bg-slate-800"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="flex-1 truncate font-mono">{tk.task_id}</span>
                      {tk.rolle && (
                        <span
                          title={t("Rolle dieses Laufs")}
                          className="rounded bg-indigo-100 px-1 py-0.5 text-[10px] font-medium text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
                        >
                          {tk.rolle}
                        </span>
                      )}
                      {tk.requeues > 0 && (
                        // #47: sichtbar, BEVOR der letzte Versuch verbraucht ist —
                        // gezählt werden nur verstummte Watcher-Läufe (#46).
                        <span
                          title={t("{0}× von der Pflege zurückgereiht (Watcher-Lauf verstummt) — nach {1} wird der Task aufgegeben", tk.requeues, PFLEGE_MAX_VERSUCHE)}
                          className="rounded bg-amber-100 px-1 py-0.5 text-[10px] font-medium text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                        >
                          ↩ {tk.requeues}/{PFLEGE_MAX_VERSUCHE}
                        </span>
                      )}
                      {tk.nicht_vor && new Date(tk.nicht_vor) > new Date() && (
                        <span
                          title={t("geplant — läuft nicht vor {0}", new Date(tk.nicht_vor).toLocaleString())}
                          className="rounded bg-amber-100 px-1 py-0.5 text-[10px] font-medium text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                        >
                          ⏰ {kurzZeit(tk.nicht_vor)}
                        </span>
                      )}
                      {/* Issue #58: zum Vorgang dieses Tasks springen */}
                      {(tk.thread || tk.vorgang) && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setVorgaengeOffen({ start: tk.thread || tk.vorgang });
                          }}
                          title={t("Vorgang {0} öffnen", tk.thread || tk.vorgang)}
                          className="max-w-[9rem] truncate rounded bg-slate-200 px-1 py-0.5 text-[10px] text-slate-600 hover:bg-slate-300 dark:bg-slate-700 dark:text-slate-300"
                        >
                          ⛓ {tk.thread || tk.vorgang}
                        </button>
                      )}
                      {/* Issue #59: Liegezeit am wartenden Task, ab der Schwelle gelb */}
                      {tk.status === "pending" && wartetMin(tk) >= 5 &&
                        !(tk.nicht_vor && new Date(tk.nicht_vor) > new Date()) && (
                        <span
                          className={`rounded px-1 py-0.5 text-[10px] ${
                            tasks.liegezeit_schwelle > 0 && wartetMin(tk) >= tasks.liegezeit_schwelle
                              ? "bg-amber-100 font-medium text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                              : "text-slate-400"
                          }`}
                        >
                          {t("wartet seit {0}", dauerKurz(wartetMin(tk)))}
                        </span>
                      )}
                      {/* Issue #69: wer hat beansprucht, und seit wann ist es still? */}
                      {tk.status === "running" && (
                        <span
                          title={t("Beansprucht von {0} — letztes Lebenszeichen vor {1}",
                            tk.claim_von === "watcher" ? t("Watcher") : t("Sitzung"),
                            dauerKurz(stillMin(tk)))}
                          className={`rounded px-1 py-0.5 text-[10px] ${
                            stillMin(tk) >= (STILL_AUFFAELLIG[tk.claim_von] || STILL_AUFFAELLIG.sitzung)
                              ? "bg-amber-100 font-medium text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                              : "text-slate-400"
                          }`}
                        >
                          {tk.claim_von === "watcher" ? t("Watcher") : t("Sitzung")} · {dauerKurz(stillMin(tk))}
                        </span>
                      )}
                      <StatusBadge status={tk.status} />
                      {tk.status === "running" && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            zurueckreihen(tk.task_id);
                          }}
                          title={t("Zurück in die Inbox reihen (Bearbeiter ist weg)")}
                          className="mr-2 rounded px-1 text-slate-400 hover:bg-slate-200 hover:text-slate-600 dark:hover:bg-slate-700 dark:hover:text-slate-300"
                        >
                          ↩
                        </button>
                      )}
                      <button
                        onClick={(e) => {
                          e.stopPropagation(); // Karte nicht zusätzlich auf-/zuklappen
                          forceClose(tk.task_id);
                        }}
                        title={t("Task manuell schließen (ohne Ergebnis)")}
                        className="rounded px-1 text-slate-400 hover:bg-slate-200 hover:text-slate-600 dark:hover:bg-slate-700 dark:hover:text-slate-300"
                      >
                        ✕
                      </button>
                    </div>
                    <div
                      className={`${
                        offen.has(`inbox/${tk.task_id}`)
                          ? "whitespace-pre-wrap break-words"
                          : "truncate"
                      } text-slate-500 dark:text-slate-400`}
                    >
                      {offen.has(`inbox/${tk.task_id}`) && voll[`${selected}/inbox/${tk.task_id}`]
                        ? voll[`${selected}/inbox/${tk.task_id}`].instruction
                        : tk.instruction}
                      {tk.gekuerzt &&
                        !(offen.has(`inbox/${tk.task_id}`) && voll[`${selected}/inbox/${tk.task_id}`]) &&
                        t(" (gekürzt)")}
                    </div>
                  </div>
                ))
              )}
            </div>
            {/* Nachrichten (Issue #33): alles, was KEIN Task ist — Hinweise
                anderer Agenten, Antworten auf Rückfragen, Ergebnisse
                delegierter Tasks. Lag bisher unsichtbar in der Inbox. */}
            <div>
              <div className="mb-1 font-semibold text-slate-500 dark:text-slate-400">
                {t("Nachrichten ({0})", (tasks.messages || []).length)}
              </div>
              {(tasks.messages || []).length === 0 ? (
                <p className="text-slate-400">{t("leer")}</p>
              ) : (
                tasks.messages.map((m) => {
                  // Eine offene Rückfrage bekommt KEIN Archivieren-Kreuz: sie
                  // gehört ins Banner (#22/#23), und wegräumen ohne Antwort
                  // ließe den daran geparkten Task für immer warten (#17).
                  const offeneFrage =
                    m.kind === "question" && m.status === "needs_confirm";
                  const key = `msg/${m.id}`;
                  return (
                    <div
                      key={m.id}
                      onClick={() => toggleOffen(key)}
                      className="mb-1 cursor-pointer rounded bg-slate-50 p-1.5 dark:bg-slate-800"
                    >
                      <div className="flex flex-wrap items-center gap-1">
                        <span className="rounded bg-slate-200 px-1 py-0.5 text-[10px] font-medium text-slate-600 dark:bg-slate-700 dark:text-slate-300">
                          {t(KIND_LABEL[m.kind] || m.kind)}
                        </span>
                        <span className="min-w-0 flex-1 truncate font-mono">
                          {m.sender}
                        </span>
                        <span className="shrink-0 text-[10px] text-slate-400">
                          {kurzZeit(m.created_at)}
                        </span>
                        {offeneFrage ? (
                          <StatusBadge status={m.status} />
                        ) : (
                          <button
                            onClick={(e) => {
                              e.stopPropagation(); // Karte nicht auf-/zuklappen
                              nachrichtArchivieren(m.id);
                            }}
                            title={t("gelesen — ins Archiv legen")}
                            className="rounded px-1 text-slate-400 hover:bg-slate-200 hover:text-slate-600 dark:hover:bg-slate-700 dark:hover:text-slate-300"
                          >
                            ✓
                          </button>
                        )}
                      </div>
                      <div
                        className={`${
                          offen.has(key)
                            ? "whitespace-pre-wrap break-words"
                            : "truncate"
                        } text-slate-500 dark:text-slate-400`}
                      >
                        {m.text}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
            <div>
              <div className="mb-1 font-semibold text-slate-500 dark:text-slate-400">
                {t("Outbox ({0})", tasks.outbox.length)}
              </div>
              {tasks.outbox.length === 0 ? (
                <p className="text-slate-400">{t("leer")}</p>
              ) : (
                tasks.outbox.map((tk) => {
                  const istOffen = offen.has(`outbox/${tk.task_id}`);
                  const ganz = voll[`${selected}/${tk.task_id}`];
                  const zeige = istOffen && ganz ? ganz : tk;
                  return (
                    <div
                      key={tk.task_id}
                      onClick={() => {
                        toggleOffen(`outbox/${tk.task_id}`);
                        // Liste trägt lange Texte nur angeschnitten (Issue
                        // #41) — den vollen Eintrag einmal nachladen.
                        if (!istOffen && tk.gekuerzt && !ganz)
                          getOutboxEintrag(selected, tk.task_id)
                            .then((r) =>
                              setVoll((v) => ({ ...v, [`${selected}/${tk.task_id}`]: r })),
                            )
                            .catch(() => {});
                      }}
                      className="mb-1 cursor-pointer rounded bg-slate-50 p-1.5 dark:bg-slate-800"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="min-w-0 flex-1 truncate font-mono">{tk.task_id}</span>
                        <LaufAbzeichen lauf={tk.lauf} />
                        {tk.verbrauch?.konto && tk.verbrauch.konto !== "konto1" && (
                          <KontoAbzeichen konto={kontoVon(tk.verbrauch.konto, tasks.konten)} />
                        )}
                        <StatusBadge status={tk.status} />
                      </div>
                      <div
                        className={`${
                          istOffen ? "whitespace-pre-wrap break-words" : "truncate"
                        } text-slate-500 dark:text-slate-400`}
                      >
                        {zeige.result}
                      </div>
                      {istOffen && <LaufDetails lauf={zeige.lauf} log={zeige.log} verbrauch={zeige.verbrauch} konten={tasks.konten} />}
                    </div>
                  );
                })
              )}
              {/* Issue #60: Älteres als die Aufbewahrungsfrist liegt im
                  Monatsarchiv — nur auf Wunsch laden, nie im 8-s-Poll. */}
              <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-400">
                <button
                  onClick={() =>
                    archiv?.agent === selected
                      ? setArchiv(null)
                      : getAgentArchiv(selected)
                          .then(setArchiv)
                          .catch((e) =>
                            melden({ title: t("Fehler"), text: t("Archiv nicht lesbar: {0}", e.message) }),
                          )
                  }
                  className="rounded border border-slate-300 px-1.5 py-0.5 hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
                >
                  {archiv?.agent === selected ? t("Archiv ausblenden") : t("auch Archiv")}
                </button>
                {archiv?.agent === selected && (
                  <span>
                    {t(
                      "Mailbox {0} · Archiv {1}",
                      fmtBytes(archiv.speicher.aktiv),
                      fmtBytes(archiv.speicher.archiv),
                    )}
                  </span>
                )}
              </div>
              {archiv?.agent === selected &&
                (archiv.eintraege.length === 0 ? (
                  <p className="text-slate-400">{t("Archiv ist leer")}</p>
                ) : (
                  archiv.eintraege.map((tk, i) => {
                    const schluessel = `archiv/${tk.task_id || i}`;
                    const istOffen = offen.has(schluessel);
                    const ganz = voll[`${selected}/${tk.task_id}`];
                    const zeige = istOffen && ganz ? ganz : tk;
                    return (
                      <div
                        key={schluessel}
                        onClick={() => {
                          toggleOffen(schluessel);
                          if (!istOffen && tk.gekuerzt && !ganz && tk.task_id)
                            getOutboxEintrag(selected, tk.task_id)
                              .then((r) =>
                                setVoll((v) => ({ ...v, [`${selected}/${tk.task_id}`]: r })),
                              )
                              .catch(() => {});
                        }}
                        className="mb-1 cursor-pointer rounded border border-dashed border-slate-300 p-1.5 dark:border-slate-700"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="min-w-0 flex-1 truncate font-mono">{tk.task_id}</span>
                          <span className="text-slate-400">
                            {(tk.responded_at || "").slice(0, 10)}
                          </span>
                          <StatusBadge status={tk.status} />
                        </div>
                        <div
                          className={`${
                            istOffen ? "whitespace-pre-wrap break-words" : "truncate"
                          } text-slate-500 dark:text-slate-400`}
                        >
                          {zeige.result}
                        </div>
                      </div>
                    );
                  })
                ))}
            </div>
          </>
        )}
      </div>
      {rollenOffen && <RollenDialog onClose={() => setRollenOffen(false)} />}
      {berichtOffen && (
        <TagesberichtDialog
          onClose={() => setBerichtOffen(false)}
          onVorgang={(v) => {
            setBerichtOffen(false);
            setVorgaengeOffen({ start: v });
          }}
        />
      )}
      {paketeOffen && (
        <PaketeDialog
          onClose={() => setPaketeOffen(false)}
          onVorgang={(v) => {
            setPaketeOffen(false);
            setVorgaengeOffen({ start: v });
          }}
        />
      )}
      {vorgaengeOffen && (
        <VorgaengeDialog start={vorgaengeOffen.start} onClose={() => setVorgaengeOffen(null)} />
      )}
      {freigabenOffen && selected && (
        <FreigabenDialog agent={selected} onClose={() => setFreigabenOffen(false)}>
          <GeheimnisseAbschnitt agent={selected} />
        </FreigabenDialog>
      )}
      {plaeneOffen && (
        <ZeitplaeneDialog agents={agents} onClose={() => setPlaeneOffen(false)} />
      )}
      {gesundheitOffen && (
        <GesundheitDialog onClose={() => setGesundheitOffen(false)} onAgent={(a) => setSelected(a)} />
      )}
      {einstellungenOffen && selected && (
        <AgentEinstellungen agent={selected} onClose={() => setEinstellungenOffen(false)} />
      )}
    </div>
  );
}
