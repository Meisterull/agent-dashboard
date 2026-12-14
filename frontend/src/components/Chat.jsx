import { lsGet, lsSet, lsDel } from "../speicher";
import { memo, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  uploadFiles,
  pruefeVorhanden,
  streamChat,
  cancelChatStream,
  getChatSessions,
  getChatHistory,
  deleteChatSession,
  getChatEinstellung,
  setChatEinstellung,
  getFreigaben,
  entscheideFreigabe,
  getLeitstand,
  setLeitstandPost,
} from "../api";
import { bestaetigen } from "./Dialog";
import { t } from "../sprache";
import { alsEintraege, ausDrop, ausInput, freierName, obersteOrdner, umbenennen } from "../ordnerUpload";

// Orchestrator-Antworten rendern Markdown (Sessions liegen serverseitig in
// SQLite); die zuletzt aktive Session wird nach Reload/App-Neustart über
// localStorage wiedergefunden, ältere über das Auswahlmenü im Kopf.
// memo: ReactMarkdown parst sonst bei JEDEM Re-Render (z. B. jedem
// Tool-Event während des Streamings) den kompletten Verlauf neu — auf dem
// Handy ruckelt davon das Scrollen. Die msg-Objekte sind unveränderlich
// (Verlauf wird nur angehängt), der Identitätsvergleich trägt also.
const Message = memo(function Message({ msg }) {
  const isUser = msg.role === "user";
  // vom Dashboard zugestellte Post (#80 B): keine Sprechblase des Menschen
  if (isUser && msg.zustellung)
    return (
      <div className="flex justify-center" data-zustellung>
        <div className="max-w-[90%] whitespace-pre-wrap rounded border border-dashed border-slate-300 px-3 py-1.5 text-xs text-slate-500 dark:border-slate-600 dark:text-slate-400">
          {msg.text}
        </div>
      </div>
    );
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
          isUser
            ? "whitespace-pre-wrap bg-blue-600 text-white"
            : "md bg-white text-slate-800 shadow dark:bg-slate-800 dark:text-slate-100"
        }`}
      >
        {isUser ? (
          msg.text
        ) : msg.text ? (
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.text}</ReactMarkdown>
        ) : (
          <span className="italic opacity-60">{t("(keine Textantwort)")}</span>
        )}
        {msg.toolCalls?.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1">
            {msg.toolCalls.map((c, i) => (
              <span
                key={i}
                className="rounded bg-slate-200 px-2 py-0.5 font-mono text-xs text-slate-700 dark:bg-slate-700 dark:text-slate-300"
              >
                {c.name}
              </span>
            ))}
          </div>
        )}
        {/* womit die Antwort entstand (Issue #80) — ältere Antworten tragen nichts */}
        {!isUser && msg.modell && (
          <div className="mt-1.5 flex flex-wrap items-center gap-x-1 text-[10px] text-slate-400 dark:text-slate-500" data-herkunft>
            {msg.maschine ? <span>🖥 {msg.maschine} ·</span> : null}
            <span>
              {msg.modell} · {stufenText(msg.stufe)}
              {msg.stufe_ignoriert ? ` (${t("vom Modell nicht unterstützt")})` : ""}
              {typeof msg.kosten === "number" ? ` · ${msg.kosten.toFixed(2)} $` : ""}
            </span>
            {msg.sitzung && (
              <Uebernehmen sitzung={msg.sitzung} />
            )}
          </div>
        )}
      </div>
    </div>
  );
});

// Leitstand (#80 B): Will die Sitzung schreiben oder einen Befehl ausführen,
// wartet sie auf eine Freigabe — die steht hier direkt an der laufenden
// Antwort (dieselbe Anfrage zeigt auch das Banner oben; wer zuerst
// entscheidet, gilt).
function LeitstandFreigaben() {
  const [offen, setOffen] = useState([]);
  const [fehler, setFehler] = useState(null);
  useEffect(() => {
    const laden = () =>
      getFreigaben()
        .then((d) => setOffen((d.offen || []).filter((a) => a.agent === "orchestrator")))
        .catch(() => {});
    laden();
    const takt = setInterval(() => !document.hidden && laden(), 2000);
    return () => clearInterval(takt);
  }, []);
  const entscheide = async (a, erlauben) => {
    setFehler(null);
    try {
      await entscheideFreigabe(a.agent, a.id, erlauben);
    } catch (e) {
      setFehler(String(e.message || e)); // z. B. schon im Banner entschieden
    }
    setOffen((o) => o.filter((x) => x.id !== a.id));
  };
  if (!offen.length && !fehler) return null;
  return (
    <div className="w-full space-y-1.5" data-chat-freigaben>
      {offen.map((a) => (
        <div key={a.id} className="rounded border border-amber-300 bg-amber-50 p-2 text-xs not-italic text-slate-700 dark:border-amber-800 dark:bg-amber-950 dark:text-slate-200" data-chat-freigabe={a.id}>
          <div className="mb-1 font-medium">{t("Der Leitstand möchte ausführen:")} <span className="font-mono">{a.tool}</span></div>
          <pre className="mb-1.5 max-h-24 overflow-auto whitespace-pre-wrap break-all rounded bg-white p-1.5 font-mono text-[11px] dark:bg-slate-900">{a.text}</pre>
          <div className="flex gap-2">
            <button onClick={() => entscheide(a, true)} className="rounded bg-green-600 px-3 py-1 font-medium text-white">
              {t("Erlauben")}
            </button>
            <button onClick={() => entscheide(a, false)} className="rounded border border-slate-300 px-3 py-1 dark:border-slate-600">
              {t("Ablehnen")}
            </button>
          </div>
        </div>
      ))}
      {fehler && <div className="text-xs text-red-600 dark:text-red-400">{fehler}</div>}
    </div>
  );
}

// Leitstand (#80 B): die Sitzung im Terminal der Maschine übernehmen.
function Uebernehmen({ sitzung }) {
  const [kopiert, setKopiert] = useState(false);
  const befehl = `claude --resume ${sitzung}`;
  return (
    <button
      type="button"
      data-uebernehmen
      title={t("Im Terminal der Leitstand-Maschine (im Arbeitsverzeichnis) fortsetzen: {0}", befehl)}
      onClick={() =>
        navigator.clipboard
          ?.writeText(befehl)
          .then(() => {
            setKopiert(true);
            setTimeout(() => setKopiert(false), 1500);
          })
          .catch(() => {})
      }
      className="rounded px-1 hover:bg-slate-100 dark:hover:bg-slate-700"
    >
      {kopiert ? t("✓ kopiert") : `⧉ ${t("Sitzung übernehmen")}`}
    </button>
  );
}

// Reasoning-Stufen heißen wie beim Provider (low … max); nur die beiden
// Sonderfälle sind Wörter.
const stufenText = (stufe) => (!stufe ? t("Standard") : stufe === "aus" ? t("aus") : stufe);
// Modellname für den Knopf im Kopf: ohne Registry-Pfad, sonst unverändert.
const kurzModell = (name) => (name || "").split("/").pop();

// Grobzeiger = Finger statt Maus. Trifft Handys und Tablets, nicht den
// Desktop — dort bleibt Enter zum Senden.
const grobZeiger =
  typeof window !== "undefined" &&
  window.matchMedia("(pointer: coarse)").matches;

export default function Chat({ sessionId, setSessionId, onActivity, onDone }) {
  const [messages, setMessages] = useState([]);
  const [sessions, setSessions] = useState([]);
  // Eingabe bewusst UNcontrolled (ref statt value-Prop): kontrollierte
  // Inputs bringen die Wortvorschläge der Handy-Tastatur (GBoard/Samsung)
  // aus dem Takt — ein angetippter Vorschlag fügt dann den ganzen Text
  // doppelt ein. canSend spiegelt nur den Leer-Zustand für den Button.
  const inputRef = useRef(null);
  const [canSend, setCanSend] = useState(false);
  const [zeilen, setZeilen] = useState(2);
  // Anhänge, die mit der nächsten Nachricht hochgeladen werden (Issue #29).
  const [anhaenge, setAnhaenge] = useState([]);
  const [loading, setLoading] = useState(false);
  // Streaming-Fortschritt (F3): stream_id fürs Abbrechen + bisherige Tool-Calls
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState(null);
  // Modell + Reasoning-Stufe dieser Unterhaltung (Issue #80): "" = Standard.
  // `optionen` = was der Provider anbietet (Modelle, Stufen des wirksamen Modells).
  const [wahl, setWahl] = useState({ model: "", reasoning: "", art: null });
  const [optionen, setOptionen] = useState(null);
  const [wahlOffen, setWahlOffen] = useState(false);
  // Leitstand (#80 B): neue Post wird von selbst zugestellt (Schalter 📬)
  const [post, setPost] = useState(null);
  const scrollRef = useRef(null);
  // Zähler des angezeigten Verlaufs: jeder Session-Wechsel (auch "Neu")
  // erhöht ihn. Eine noch laufende Antwort wird beim Eintreffen dagegen
  // geprüft und verworfen, statt sie in den inzwischen offenen Verlauf zu
  // mischen (der bleibt sonst dauerhaft falsch, weil er so gespeichert wird).
  const viewRef = useRef(0);

  // Nur ans Ende springen, wenn der Leser eh (fast) unten steht — wer im
  // Verlauf hochgescrollt liest, würde sonst von jeder neuen Nachricht
  // heruntergerissen. Eigene Aktionen (Senden, Session-Wechsel) setzen das
  // Flag explizit, damit sie immer unten landen.
  const amBodenRef = useRef(true);
  // Hochgescrollt? Dann schwebt unten rechts ein ↓-Knopf zum Ende des
  // Verlaufs (auf dem Handy ist die Strecke sonst viel Gewische). Gleiche
  // Werte lösen in React kein Re-Render aus — der Scroll-Handler ist billig.
  const [zeigeSprung, setZeigeSprung] = useState(false);
  const merkeScrollLage = () => {
    const el = scrollRef.current;
    if (!el) return;
    const unten = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    amBodenRef.current = unten;
    setZeigeSprung(!unten);
  };
  const springeAnsEnde = () => {
    amBodenRef.current = true;
    setZeigeSprung(false);
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  };
  useEffect(() => {
    if (amBodenRef.current)
      scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages, loading]);

  const refreshSessions = () =>
    getChatSessions()
      .then((d) => setSessions(d.sessions))
      .catch(() => setSessions([]));

  // Leitstand (#80 B): zugestellte Post und die Antwort darauf entstehen ohne
  // eigenes Senden — offene Leitstand-Unterhaltung darum leise nachladen.
  const leitstandOffen = optionen?.art === "leitstand" && !!sessionId;
  useEffect(() => {
    if (!leitstandOffen || loading) return undefined;
    const view = viewRef.current;
    const takt = setInterval(() => {
      if (document.hidden) return;
      getChatHistory(sessionId)
        .then((d) => {
          if (viewRef.current !== view) return;
          setMessages((m) => {
            if (d.messages.length === m.length) return m;
            if (d.messages.length > m.length) onDone?.();
            return d.messages;
          });
        })
        .catch(() => {});
    }, 10000);
    return () => clearInterval(takt);
  }, [leitstandOffen, loading, sessionId]);
  useEffect(() => {
    if (optionen?.leitstand?.an && post === null)
      getLeitstand().then((d) => setPost(d.post)).catch(() => {});
  }, [optionen?.leitstand?.an]);

  // Was der Provider anbietet — für das gewählte (oder das Standard-)Modell.
  // `sid` = bestehende Unterhaltung (dort steht fest, wer antwortet);
  // `art` = Wahl für eine neue (#80 B), null = Vorgabe des Servers.
  const ladeOptionen = (modell, sid = null, art = null) =>
    getChatEinstellung(sid, modell || "", sid ? null : art)
      .then((d) => {
        setOptionen(d);
        return d;
      })
      .catch(() => null);

  // Beim Start: Session-Liste laden + letzte Session wiederherstellen
  useEffect(() => {
    refreshSessions();
    const last = lsGet("chat-session");
    if (last) openSession(last);
    else ladeOptionen("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function openSession(id) {
    getChatHistory(id)
      .then((d) => {
        viewRef.current += 1;
        amBodenRef.current = true; // frisch geöffneter Verlauf: unten anfangen
        setMessages(d.messages);
        setError(null);
        setSessionId(id);
        lsSet("chat-session", id);
        const e = d.einstellung || { model: "", reasoning: "", art: "" };
        setWahl({ art: "", ...e });
        ladeOptionen(e.model, id);
      })
      .catch(() => {
        lsDel("chat-session");
      });
  }

  function newSession() {
    viewRef.current += 1;
    setSessionId(null);
    setMessages([]);
    setError(null);
    lsDel("chat-session");
    // neue Unterhaltung: wieder der Standard (wer antwortet: Vorgabe des Servers)
    setWahl({ model: "", reasoning: "", art: null });
    ladeOptionen("");
  }

  // Wahl ändern (Issue #80): gilt ab der nächsten Nachricht. An einer
  // bestehenden Unterhaltung wird sie sofort gemerkt; eine noch nicht
  // begonnene bekommt sie mit der ersten Nachricht.
  async function waehle(aenderung) {
    let neu = { ...wahl, ...aenderung };
    if ("art" in aenderung) {
      // anderer Gesprächspartner: Modell und Stufe gehören zu ihm → Standard
      neu = { art: aenderung.art, model: "", reasoning: "" };
      await ladeOptionen("", null, aenderung.art);
      setWahl(neu);
      return;
    }
    if ("model" in aenderung) {
      const d = await ladeOptionen(neu.model, sessionId, sessionId ? null : neu.art);
      // die Stufe mitnehmen, wenn das neue Modell sie kennt — sonst Standard
      if (d && neu.reasoning && !d.stufen.includes(neu.reasoning)) neu = { ...neu, reasoning: "" };
    }
    setWahl(neu);
    if (sessionId) setChatEinstellung(sessionId, neu).catch((e) => setError(String(e.message || e)));
  }

  // Verlauf löschen (Endpunkt gibt es seit jeher, nur den Knopf nicht).
  async function removeSession() {
    if (!sessionId) return;
    const s = sessions.find((x) => x.id === sessionId);
    if (
      !(await bestaetigen({
        title: t("Verlauf löschen"),
        text: t(
          "Verlauf „{0}“ endgültig löschen?",
          s?.title || sessionId.slice(0, 8),
        ),
        ok: t("Löschen"),
        danger: true,
      }))
    )
      return;
    try {
      await deleteChatSession(sessionId);
      newSession();
      refreshSessions();
    } catch (e) {
      setError(t("Löschen fehlgeschlagen: {0}", e.message || e));
    }
  }

  // Vom Teilen-Menü des Handys übergebener Entwurf (Issue #29): Der Service
  // Worker hat die Dateien bereits abgelegt und schickt Text plus Pfade als
  // Parameter mit. Er landet im Eingabefeld, nicht direkt im Versand — der
  // Nutzer will ja noch schreiben, worum es geht.
  useEffect(() => {
    const parameter = new URLSearchParams(window.location.search);
    const entwurf = parameter.get("entwurf");
    const teilenFehler = parameter.get("teilen_fehler");
    if (!entwurf && !teilenFehler) return;
    // Review P2: der Service Worker verschluckte Upload-Fehler beim Teilen —
    // man glaubte, die Datei sei angehängt. Er meldet sie jetzt per Parameter.
    if (teilenFehler)
      setError(
        t(
          "Geteilte Dateien konnten nicht hochgeladen werden — bitte im Chat neu anhängen.",
        ),
      );
    if (entwurf && inputRef.current) {
      inputRef.current.value = entwurf;
      setCanSend(true);
      setZeilen(Math.min(6, Math.max(2, entwurf.split("\n").length + 1)));
      inputRef.current.focus();
    }
    // Parameter wieder aus der Adresse nehmen, sonst steht der Entwurf beim
    // nächsten Neuladen erneut da.
    parameter.delete("entwurf");
    parameter.delete("teilen_fehler");
    const rest = parameter.toString();
    window.history.replaceState(
      {},
      "",
      window.location.pathname + (rest ? `?${rest}` : ""),
    );
  }, []);

  // Anhänge sind Einträge {datei, relpath} (#84): ein Ordner erscheint als
  // EIN Chip und kommt samt Unterordnern an; der Orchestrator bekommt den
  // Ordnerpfad (deliver_upload stellt ihn als Ganzes zu).
  function anhaengen(liste) {
    const neu = alsEintraege(liste).filter((x) => x.datei);
    if (neu.length) setAnhaenge((a) => [...a, ...neu]);
  }

  const [ziehtChat, setZiehtChat] = useState(false);
  const chatDrop = {
    onDragOver: (e) => {
      if (!Array.from(e.dataTransfer?.types || []).includes("Files")) return;
      e.preventDefault();
      setZiehtChat(true);
    },
    onDragLeave: (e) => {
      if (!e.currentTarget.contains(e.relatedTarget)) setZiehtChat(false);
    },
    onDrop: (e) => {
      setZiehtChat(false);
      if (!Array.from(e.dataTransfer?.types || []).includes("Files")) return;
      e.preventDefault();
      ausDrop(e.dataTransfer).then(anhaengen, (err) => setError(String(err.message || err)));
    },
  };

  // Chips: lose Dateien einzeln, Ordner je einmal (mit Anzahl)
  const anhangChips = [];
  for (const [i, x] of anhaenge.entries()) {
    if (!x.relpath) {
      anhangChips.push({ key: `d${i}`, symbol: x.datei.type?.startsWith("image/") ? "🖼️" : "📄",
        name: x.datei.name, weg: (a) => a.filter((_, k) => k !== i) });
      continue;
    }
    const oben = x.relpath.split("/")[0];
    const chip = anhangChips.find((c) => c.ordner === oben);
    if (chip) chip.anzahl++;
    else anhangChips.push({ key: `o${oben}`, ordner: oben, anzahl: 1, symbol: "📁", name: oben,
      weg: (a) => a.filter((y) => !y.relpath || y.relpath.split("/")[0] !== oben) });
  }

  // Strg+V mit einem Screenshot in der Zwischenablage: am Desktop der
  // schnellste Weg, am Handy der einzige neben dem Teilen-Menü.
  function onPaste(e) {
    const dateien = Array.from(e.clipboardData?.files || []);
    if (dateien.length) {
      e.preventDefault();
      anhaengen(dateien);
    }
  }

  /** Lädt die Anhänge hoch und liefert ihre Pfade im Workspace. */
  async function anhaengeHochladen() {
    if (!anhaenge.length) return [];
    // Nach Tag sortiert ablegen, sonst wird der Ordner mit der Zeit unlesbar.
    const tag = new Date().toISOString().slice(0, 10);
    const ziel = `uploads/chat/${tag}`;
    // Ordner (#84) bekommen einen freien Namen im Tagesordner — ein Anhang
    // landet nie in einem älteren gleichnamigen.
    let liste = anhaenge;
    const tops = obersteOrdner(liste);
    const ordnerPfade = [];
    if (tops.length) {
      const belegt = new Set(await pruefeVorhanden("ws", ziel, tops));
      for (const top of tops) {
        const frei = freierName(top, belegt);
        belegt.add(frei);
        if (frei !== top) liste = umbenennen(liste, top, frei);
        ordnerPfade.push(`${ziel}/${frei}`);
      }
    }
    const antwort = await uploadFiles("ws", ziel, liste, { vorhanden: (x) => (x.relpath ? "behalten" : undefined) });
    if (antwort.fehler?.length)
      throw new Error(
        t("{0} von {1} Dateien fehlgeschlagen — {2}", antwort.fehler.length, liste.length,
          antwort.fehler.slice(0, 3).map((f) => `${f.datei}: ${f.fehler}`).join("; ")),
      );
    const lose = (antwort?.saved || [])
      .map((s) => (typeof s === "string" ? s : s.path))
      .filter((p) => !ordnerPfade.some((o) => p.startsWith(o + "/")));
    return [...lose, ...ordnerPfade];
  }

  async function send() {
    const text = (inputRef.current?.value || "").trim();
    if ((!text && !anhaenge.length) || loading) return;
    setError(null);
    setLoading(true);
    // Bug-Hunt M29: die Ansicht VOR dem Upload merken — wechselte der Mensch
    // währenddessen die Unterhaltung, landeten Frage und Antwort sonst im
    // Verlauf der neuen. Gesendet wird weiter an die ursprüngliche (sessionId
    // aus diesem Aufruf); dort steht beides beim Zurückwechseln.
    const view = viewRef.current;

    // Erst hochladen, dann senden: Der Orchestrator bekommt die Pfade als
    // Textzeile mit — Claude-Code-Agenten können Bilder unter diesem Pfad
    // selbst ansehen, ohne dass der Chat ein neues Datenformat braucht.
    let pfade = [];
    try {
      pfade = await anhaengeHochladen();
    } catch (e) {
      setError(t("Anhang fehlgeschlagen: {0}", e.message || e));
      setLoading(false);
      return;
    }
    const volltext = pfade.length
      ? `${text}${text ? "\n\n" : ""}${t("Anhänge: {0}", pfade.join(", "))}`
      : text;

    if (inputRef.current) inputRef.current.value = "";
    setZeilen(2);
    setCanSend(false);
    setAnhaenge([]);
    if (viewRef.current === view) {
      amBodenRef.current = true; // eigene Nachricht: immer zu ihr springen
      setMessages((m) => [...m, { role: "user", text: volltext }]);
    }
    try {
      // Streaming (F3): Tool-Calls kommen live als Events — sichtbar, was der
      // Orchestrator gerade tut, plus Abbrechen-Knopf statt Blackbox-POST.
      // Anhänge als Daten (Issue #53): der Server hängt sie strukturiert an
      // (Typ, Größe) — der Orchestrator kann sie mit deliver_upload zustellen.
      const data = await streamChat(text, sessionId, {
        files: pfade,
        model: wahl.model,
        reasoning: wahl.reasoning,
        // nur bei der ersten Nachricht von Belang; danach steht es fest
        art: sessionId ? undefined : (wahl.art ?? optionen?.art ?? undefined),
        onStart: (d) => {
          if (viewRef.current === view)
            setProgress({ streamId: d.stream_id, tools: [] });
        },
        onTool: (d) => {
          if (viewRef.current === view)
            setProgress((p) => (p ? { ...p, tools: [...p.tools, d.name] } : p));
        },
      });
      refreshSessions();
      onActivity?.(); // Mailboxes / Dateibaum können sich geändert haben
      // Der Verlauf ist serverseitig gespeichert — beim Zurückwechseln ist die
      // Antwort da; nur hineinmischen dürfen wir sie nicht.
      if (viewRef.current !== view) return;
      setSessionId(data.sessionId);
      lsSet("chat-session", data.sessionId);
      if (data.aborted) {
        // Abgebrochen: die reparierte Wahrheit (inkl. bereits ausgeführter
        // Tools) liegt serverseitig — neu laden statt raten.
        openSession(data.sessionId);
        return;
      }
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: data.reply,
          toolCalls: data.toolCalls,
          modell: data.modell,
          stufe: data.stufe,
          stufe_ignoriert: data.stufeIgnoriert,
          maschine: data.maschine,
          kosten: data.kosten,
          sitzung: data.sitzung,
        },
      ]);
      // jetzt steht fest, wer antwortet — der Knopf zeigt es
      if (!sessionId) ladeOptionen(wahl.model, data.sessionId);
      onDone?.(); // Antwort fertig → Chat-Reiter blinkt, bis reingeklickt wird
    } catch (e) {
      if (viewRef.current !== view) return;
      setError(String(e.message || e));
      // Die eigene Zeile wieder zurück in die Eingabe, statt sie mit dem
      // Fehler verschwinden zu lassen — aber nur, wenn der Nutzer nicht
      // inzwischen schon etwas Neues getippt hat.
      setMessages((m) =>
        m.length && m[m.length - 1].role === "user" ? m.slice(0, -1) : m,
      );
      if (inputRef.current && !inputRef.current.value) {
        // volltext statt text (Review P2): die Anhänge sind zu diesem
        // Zeitpunkt schon hochgeladen — ohne die "Anhänge:"-Zeile wären
        // ihre Pfade beim erneuten Senden verloren.
        inputRef.current.value = volltext;
        setZeilen(Math.min(6, Math.max(2, volltext.split("\n").length)));
        setCanSend(true);
      }
    } finally {
      setLoading(false);
      setProgress(null);
    }
  }

  // Enter sendet — außer auf Touch-Geräten (Issue #28). Bildschirmtastaturen
  // haben kein Shift+Enter, der Umbruch wäre dort also unerreichbar und jeder
  // Absatz schickte den halben Text ab. Gesendet wird mobil über den Knopf,
  // den es ohnehin gibt.
  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey && !grobZeiger) {
      e.preventDefault();
      send();
    }
  }

  // Das Feld wächst mit dem Text, sonst sieht man mobil nur die letzten zwei
  // Zeilen dessen, was man geschrieben oder diktiert hat.
  function onEingabe(e) {
    const wert = e.target.value;
    setCanSend(wert.trim().length > 0);
    setZeilen(Math.min(6, Math.max(2, wert.split("\n").length)));
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="relative flex items-center gap-2 border-b bg-slate-50 px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900">
        {/* am Handy weicht der Titel dem Modell-Knopf — der Platz reicht nicht für beide */}
        <span className="hidden shrink-0 font-semibold text-slate-500 sm:inline dark:text-slate-400">
          {t("Chat mit Orchestrator")}
        </span>
        {/* Modell + Reasoning dieser Unterhaltung (Issue #80): EIN kompakter Knopf */}
        <button
          onClick={() => setWahlOffen((v) => !v)}
          data-chat-wahl
          title={t("Modell und Reasoning-Stufe dieser Unterhaltung")}
          className={`flex max-w-[45%] shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 ${
            wahl.model || wahl.reasoning
              ? "border-blue-400 text-blue-700 dark:text-blue-300"
              : "border-slate-300 text-slate-600 dark:border-slate-600 dark:text-slate-300"
          }`}
        >
          <span>{optionen?.art === "leitstand" ? "🖥" : "🧠"}</span>
          <span className="truncate font-mono">
            {optionen?.art === "leitstand"
              ? [optionen.leitstand?.maschine, wahl.model].filter(Boolean).join(" · ")
              : kurzModell(wahl.model || optionen?.standard_modell) || "…"}
            {wahl.reasoning ? ` · ${stufenText(wahl.reasoning)}` : ""}
          </span>
          <span className="text-slate-400">▾</span>
        </button>
        {wahlOffen && (
          <div
            data-chat-wahl-dialog
            className="absolute left-2 right-2 top-full z-20 mt-1 max-w-md space-y-2 rounded-lg border border-slate-200 bg-white p-3 shadow-lg dark:border-slate-700 dark:bg-slate-900"
          >
            {optionen?.leitstand?.an && (
              <div data-wahl-art>
                <div className="mb-1 font-semibold text-slate-500 dark:text-slate-400">{t("Wer antwortet")}</div>
                {optionen.art_fest ? (
                  <p className="text-slate-500" data-art-fest>
                    {optionen.art === "leitstand"
                      ? t("Leitstand auf {0} — steht für diese Unterhaltung fest.", optionen.leitstand.maschine)
                      : t("Eingebauter Orchestrator — steht für diese Unterhaltung fest.")}
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-1">
                    {[
                      ["leitstand", t("Leitstand ({0})", optionen.leitstand.maschine)],
                      ["", t("Eingebauter Orchestrator")],
                    ].map(([a, text]) => (
                      <button
                        key={a || "eingebaut"}
                        onClick={() => waehle({ art: a })}
                        data-art={a || "eingebaut"}
                        className={`rounded border px-2 py-1 ${
                          optionen.art === a
                            ? "border-blue-600 bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300"
                            : "border-slate-300 dark:border-slate-600"
                        }`}
                      >
                        {text}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            <div>
              <div className="mb-1 font-semibold text-slate-500 dark:text-slate-400">{t("Modell")}</div>
              <select
                value={wahl.model}
                onChange={(e) => waehle({ model: e.target.value })}
                data-wahl-modell
                className="w-full rounded border border-slate-300 bg-white px-1 py-1 text-xs dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200"
              >
                <option value="">
                  {optionen?.art === "leitstand"
                    ? t("Standard (Profil der Maschine)")
                    : `${t("Standard")}${optionen?.standard_modell ? ` (${optionen.standard_modell})` : ""}`}
                </option>
                {[...new Set([...(optionen?.modelle || []), ...(wahl.model ? [wahl.model] : [])])].map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <div className="mb-1 font-semibold text-slate-500 dark:text-slate-400">{t("Reasoning")}</div>
              {optionen && optionen.stufen.length === 0 ? (
                <p className="text-slate-400" data-keine-stufen>
                  {t("Dieses Modell kennt keine Denk-Stufen.")}
                </p>
              ) : (
                <div className="flex flex-wrap gap-1" data-wahl-stufen>
                  {["", ...(optionen?.stufen || [])].map((s) => (
                    <button
                      key={s || "standard"}
                      onClick={() => waehle({ reasoning: s })}
                      data-stufe={s || "standard"}
                      className={`rounded border px-2 py-1 ${
                        wahl.reasoning === s
                          ? "border-blue-600 bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300"
                          : "border-slate-300 dark:border-slate-600"
                      }`}
                    >
                      {stufenText(s)}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {optionen?.art === "leitstand" && post !== null && (
              <label className="flex items-center gap-2" data-wahl-post>
                <input
                  type="checkbox"
                  checked={post}
                  onChange={(e) => {
                    const an = e.target.checked;
                    setPost(an);
                    setLeitstandPost(an).catch((x) => setError(String(x.message || x)));
                  }}
                />
                📬 {t("Neue Post von selbst an die zuletzt benutzte Leitstand-Unterhaltung (höchstens 6× je Stunde)")}
              </label>
            )}
            <p className="text-[11px] text-slate-400">
              {t("Gilt für diese Unterhaltung, ab der nächsten Nachricht.")}{" "}
              {optionen?.provider === "ollama"
                ? t("„aus“ schaltet das Denken ab; ob ein Modell die Stufen unterscheidet, entscheidet es selbst.")
                : ""}
              {optionen && !optionen.stufen_bekannt ? ` ${t("Welche Stufen das Modell annimmt, hat der Anbieter nicht verraten.")}` : ""}
            </p>
            <div className="text-right">
              <button
                onClick={() => setWahlOffen(false)}
                className="rounded border border-slate-300 px-2 py-0.5 dark:border-slate-600"
              >
                {t("Schließen")}
              </button>
            </div>
          </div>
        )}
        <select
          value={sessionId || ""}
          onChange={(e) => e.target.value && openSession(e.target.value)}
          className="min-w-0 flex-1 truncate rounded border border-slate-300 bg-white px-1 py-0.5 text-xs dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200"
        >
          <option value="">{t("— Verlauf —")}</option>
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title || s.id.slice(0, 8)}
            </option>
          ))}
        </select>
        <button
          onClick={newSession}
          title={t("neue Session beginnen")}
          className="shrink-0 rounded border border-slate-300 px-2 py-0.5 text-slate-600 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800"
        >
          {t("Neu")}
        </button>
        <button
          onClick={removeSession}
          disabled={!sessionId || loading}
          title={t("diesen Verlauf löschen")}
          className="shrink-0 rounded border border-slate-300 px-2 py-0.5 text-slate-500 hover:bg-red-50 hover:text-red-600 disabled:opacity-30 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-red-950 dark:hover:text-red-400"
        >
          🗑
        </button>
      </div>
      <div className="relative min-h-0 flex-1">
        <div
          ref={scrollRef}
          onScroll={merkeScrollLage}
          className="h-full space-y-3 overflow-y-auto p-3"
        >
        {messages.length === 0 && (
          <p className="text-sm text-slate-400 dark:text-slate-500">
            {t(
              "Chatte mit dem Orchestrator — z.B. „Lege dem frontend-Agent eine Aufgabe an: erstelle login.html“.",
            )}
          </p>
        )}
        {messages.map((m, i) => (
          <Message key={i} msg={m} />
        ))}
        {loading && (
          <div className="flex flex-wrap items-center gap-2 text-sm text-slate-400">
            <span className="italic">
              {optionen?.art === "leitstand"
                ? t("Leitstand auf {0} arbeitet…", optionen.leitstand?.maschine || "")
                : t("Orchestrator denkt…")}
            </span>
            {progress?.tools?.length > 0 &&
              progress.tools.map((n, i) => (
                <span
                  key={i}
                  className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-slate-700 dark:text-slate-300"
                >
                  {n}
                </span>
              ))}
            {progress && (
              <button
                onClick={() => cancelChatStream(progress.streamId).catch(() => {})}
                title={t(
                  "Nach dem laufenden Schritt anhalten — bereits ausgeführte Tool-Aufrufe bleiben wirksam",
                )}
                className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-500 hover:bg-red-50 hover:text-red-600 dark:border-slate-600 dark:hover:bg-red-950 dark:hover:text-red-400"
              >
                {t("Abbrechen")}
              </button>
            )}
            {optionen?.art === "leitstand" && <LeitstandFreigaben />}
          </div>
        )}
        {error && (
          <div className="rounded bg-red-100 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">
            {error}
          </div>
        )}
        </div>
        {/* bewusst ohne backdrop-blur: der kostet auf Handy-GPUs beim
            Scrollen genau die Frames, um die es hier geht */}
        {zeigeSprung && (
          <button
            onClick={springeAnsEnde}
            title={t("zum Ende des Verlaufs springen")}
            className="absolute bottom-3 right-4 z-10 flex h-9 w-9 items-center justify-center rounded-full bg-slate-700/90 text-lg text-white shadow-lg hover:bg-slate-600 dark:bg-slate-600/90 dark:hover:bg-slate-500"
          >
            ↓
          </button>
        )}
      </div>
      <div
        data-chat-eingabe
        className={`border-t bg-white p-2 dark:border-slate-700 dark:bg-slate-900 ${ziehtChat ? "outline-dashed outline-2 -outline-offset-4 outline-sky-400" : ""}`}
        {...chatDrop}
      >
        {anhaenge.length > 0 && (
          <div className="mb-1.5 flex flex-wrap gap-1">
            {anhangChips.map((c) => (
              <span
                key={c.key}
                data-anhang={c.name}
                className="flex max-w-[14rem] items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800"
              >
                <span className="truncate" title={c.name}>
                  {c.symbol} {c.name}
                  {c.ordner ? ` (${t("{0} Dateien", c.anzahl)})` : ""}
                </span>
                <button
                  onClick={() => setAnhaenge(c.weg)}
                  title={t("Anhang entfernen")}
                  className="shrink-0 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                >
                  ✕
                </button>
              </span>
            ))}
          </div>
        )}
        <div className="flex gap-2">
          <textarea
            ref={inputRef}
            onPaste={onPaste}
            onChange={onEingabe}
            onKeyDown={onKeyDown}
            rows={zeilen}
            // Die Handy-Tastatur zeigt sonst "Senden" und verspricht damit
            // ein Verhalten, das es hier nicht mehr gibt.
            enterKeyHint={grobZeiger ? "enter" : "send"}
            placeholder={t("Nachricht an den Orchestrator…")}
            className="flex-1 resize-none rounded border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100 dark:placeholder-slate-500"
          />
          {/* Büroklammer: am Handy bietet der Browser darüber direkt Kamera,
              Fotos und Dateien an — der Weg über Datei-App und Dateibaum
              entfällt (Issue #29). */}
          <label
            title={t("Datei anhängen")}
            className="self-end cursor-pointer rounded border border-slate-300 px-3 py-2 text-sm text-slate-600 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            📎
            <input
              type="file"
              multiple
              accept="image/*,.pdf,.txt,.md,.log,.json,.csv"
              onChange={(e) => {
                anhaengen(ausInput(e.target.files));
                e.target.value = ""; // dieselbe Datei soll erneut wählbar sein
              }}
              className="hidden"
            />
          </label>
          <button
            onClick={send}
            disabled={loading || (!canSend && anhaenge.length === 0)}
            className="self-end rounded bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40"
          >
            {t("Senden")}
          </button>
        </div>
      </div>
    </div>
  );
}
