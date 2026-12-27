import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { answerQuestion, getRunde, rundeAbhaken } from "../api";
import { t } from "../sprache";
import { useProjektStatus, wartende } from "../projektStatus";
import { fragenLaden, useOffeneFragen } from "../offeneFragen";
import { StatusPunkt } from "./ProjektWaehler";

// Sammelstelle (27.12.2026, Stufe B): alles, was auf dich wartet, an EINER
// Stelle und am Stück abzuarbeiten — wartende Terminals, Rückfragen der
// Agenten (direkt hier beantworten), und was seit der letzten Runde neu ist
// (Fertig-Meldungen, Nachrichten) zum Abhaken. Geöffnet von der Runden-
// Meldung (?zeige=sammelstelle) und vom ⏳-Abzeichen der Kopfleiste.

function uhr(ts) {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function Sammelstelle() {
  const [auf, setAuf] = useState(() => new URLSearchParams(window.location.search).get("zeige") === "sammelstelle");
  const [runde, setRunde] = useState(null);
  const status = useProjektStatus();
  const { fragen } = useOffeneFragen();
  const inputs = useRef({});

  useEffect(() => {
    const oeffne = () => setAuf(true);
    const zeige = (e) => e.detail === "sammelstelle" && setAuf(true);
    window.addEventListener("sammelstelle:auf", oeffne);
    window.addEventListener("dashboard:zeige", zeige);
    return () => {
      window.removeEventListener("sammelstelle:auf", oeffne);
      window.removeEventListener("dashboard:zeige", zeige);
    };
  }, []);
  const ladeRunde = () => getRunde().then(setRunde).catch(() => setRunde({ gesammelt: [], verlauf: [] }));
  useEffect(() => {
    if (!auf) return undefined;
    ladeRunde();
    fragenLaden();
    const esc = (e) => e.key === "Escape" && setAuf(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [auf]);
  if (!auf) return null;

  const zu = () => {
    setAuf(false);
    const p = new URLSearchParams(window.location.search);
    if (p.get("zeige") === "sammelstelle") {
      p.delete("zeige");
      window.history.replaceState({}, "", window.location.pathname + (p.toString() ? `?${p}` : ""));
    }
  };
  const antworten = async (q, vorgabe) => {
    const el = inputs.current[q.id];
    const text = vorgabe || (el?.value || "").trim();
    if (!text) return;
    try {
      await answerQuestion(q.agent, q.id, text);
      if (el) el.value = "";
      fragenLaden();
    } catch {
      /* bleibt stehen, nächster Versuch */
    }
  };
  const abhaken = async (ids) => {
    await rundeAbhaken(ids).catch(() => {});
    ladeRunde();
  };
  const oeffneTerminal = (w) => {
    window.dispatchEvent(new CustomEvent("terminal:oeffnen", { detail: { name: w.verbindung, sid: `p:${w.projekt}` } }));
    zu();
  };

  const warten = wartende(status);
  const neu = runde ? [...runde.verlauf, ...runde.gesammelt].sort((a, b) => b.zeit - a.zeit) : [];
  // Rückfragen nach Absender gruppiert — ein Agent mit drei Fragen = ein Block
  const gruppen = {};
  for (const q of [...fragen].sort((a, b) => (b.dringend ? 1 : 0) - (a.dringend ? 1 : 0)))
    (gruppen[q.sender] ||= []).push(q);
  const leer = !warten.length && !fragen.length && !neu.length;
  const ueber = "mb-1 mt-3 px-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400";

  return createPortal(
    <div
      data-sammelstelle
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 md:items-start md:pt-12"
      onPointerDown={(e) => e.target === e.currentTarget && zu()}
    >
      <div className="flex max-h-[90dvh] w-full flex-col rounded-t-xl bg-white shadow-xl md:max-w-xl md:rounded-xl dark:bg-slate-800">
        <div className="flex items-center gap-2 border-b px-3 py-2 dark:border-slate-700">
          <span className="flex-1 font-semibold text-slate-800 dark:text-slate-100">🔔 {t("Sammelstelle")}</span>
          {runde?.naechste && (
            <span className="text-xs text-slate-400" data-naechste-runde>{t("nächste Runde {0}", uhr(runde.naechste))}</span>
          )}
          <button onClick={zu} title={t("Schließen")} className="rounded px-2 py-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-700">✕</button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 pb-3">
          {leer && <p className="px-1 py-6 text-center text-sm text-slate-400">{t("Nichts wartet auf dich. 🎉")}</p>}

          {warten.length > 0 && (
            <>
              <div className={`${ueber} text-rose-500`}>{t("Wartet im Terminal ({0})", warten.length)}</div>
              {warten.map((w) => (
                <button key={`${w.verbindung}/${w.projekt}`} data-sammel-terminal={w.projekt} onClick={() => oeffneTerminal(w)}
                  className="mb-1 flex w-full flex-col rounded border border-rose-200 px-2 py-1.5 text-left hover:bg-slate-50 dark:border-rose-900 dark:hover:bg-slate-700">
                  <span className="flex items-center gap-2 text-sm">
                    <StatusPunkt zustand="wartet" />
                    <span className="font-medium">{w.projekt}</span>
                    <span className="text-xs text-slate-400">{w.verbindung}</span>
                  </span>
                  {w.text && (
                    <pre className="mt-1 max-h-20 overflow-hidden whitespace-pre-wrap break-words font-mono text-[11px] leading-snug text-slate-600 dark:text-slate-300">{w.text}</pre>
                  )}
                </button>
              ))}
            </>
          )}

          {fragen.length > 0 && (
            <>
              <div className={ueber}>{t("Rückfragen ({0})", fragen.length)}</div>
              {Object.entries(gruppen).map(([sender, qs]) => (
                <div key={sender} data-sammel-absender={sender} className="mb-2 rounded border border-slate-200 px-2 py-1.5 dark:border-slate-700">
                  <div className="mb-1 font-mono text-xs text-slate-500">{sender}</div>
                  {qs.map((q) => (
                    <div key={`${q.agent}/${q.id}`} data-sammel-frage={q.id} className="mb-2 text-sm last:mb-0">
                      <div className="whitespace-pre-wrap text-slate-700 dark:text-slate-200">
                        {q.dringend && <span className="mr-1 rounded bg-rose-600 px-1 text-[10px] font-semibold text-white">{t("dringend")}</span>}
                        {q.text}
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1">
                        {(q.options || []).map((o) => (
                          <button key={o} onClick={() => antworten(q, o)} className="rounded bg-sky-600 px-2 py-1 text-xs text-white hover:bg-sky-700">{o}</button>
                        ))}
                        <input
                          ref={(el) => { inputs.current[q.id] = el; }}
                          placeholder={t("Antwort …")}
                          onKeyDown={(e) => e.key === "Enter" && antworten(q)}
                          className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-900"
                        />
                        <button onClick={() => antworten(q)} className="rounded border border-slate-300 px-2 py-1 text-xs dark:border-slate-600">{t("Senden")}</button>
                      </div>
                    </div>
                  ))}
                </div>
              ))}
            </>
          )}

          {neu.length > 0 && (
            <>
              <div className={`${ueber} flex items-center`}>
                <span className="flex-1">{t("Neu ({0})", neu.length)}</span>
                <button onClick={() => abhaken(null)} data-alle-abhaken className="normal-case text-sky-600 hover:underline">{t("alle abhaken")}</button>
              </div>
              {neu.map((e) => (
                <div key={e.id} data-sammel-neu={e.id} className="mb-1 flex items-start gap-2 rounded px-1 py-1 text-sm hover:bg-slate-50 dark:hover:bg-slate-700">
                  <span className="w-10 shrink-0 pt-0.5 text-[11px] text-slate-400">{uhr(e.zeit)}</span>
                  <span className={`min-w-0 flex-1 ${e.art === "wissen" ? "cursor-pointer" : ""}`} data-sammel-oeffnen={e.art === "wissen" ? "wissen" : undefined}
                    onClick={() => {
                      if (e.art !== "wissen") return;
                      const id = new URLSearchParams((e.url || "").split("?")[1] || "").get("eintrag");
                      window.dispatchEvent(new CustomEvent("wissen:eintrag", { detail: id }));
                      zu();
                    }}>
                    <span className="block truncate font-medium text-slate-700 dark:text-slate-200">{e.titel}</span>
                    {e.text && e.text !== e.titel && <span className="line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{e.text}</span>}
                  </span>
                  <button onClick={() => abhaken([e.id])} title={t("Abhaken")} className="shrink-0 rounded px-2 py-0.5 text-slate-400 hover:bg-slate-200 hover:text-emerald-600 dark:hover:bg-slate-600">✓</button>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
