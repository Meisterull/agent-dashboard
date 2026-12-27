import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { t } from "../sprache";
import { istProjektSid, keyOf, tabLabel } from "../terminalFenster";
import { STATUS_FARBE, STATUS_TEXT, statusVon, useProjektStatus, wartende } from "../projektStatus";

// Projekt-Wähler (27.12.2026): eine Liste statt einer langen Tab-Reihe —
// am Handy DER Weg zu den Terminals, am PC über das Abzeichen „n warten“.
// Oben die Sammelstelle „Wartet auf dich“ (mit der Frage selbst), dann die
// offenen Terminals dieses Fensters, dann je Verbindung Shell + Projekte mit
// Status. Ein Tipp öffnet, die Liste geht zu.

export function StatusPunkt({ zustand, className = "" }) {
  if (!zustand) return null;
  return (
    <span
      data-status={zustand}
      title={t(STATUS_TEXT[zustand] || zustand)}
      className={`inline-block h-2 w-2 shrink-0 rounded-full ${STATUS_FARBE[zustand] || "bg-slate-400"} ${className}`}
    />
  );
}

/** Zustand eines Tabs: Projekt-Tabs aus dem Status, sonst nichts. */
export function tabZustand(s, tab) {
  return istProjektSid(tab.sid) ? statusVon(s, tab.name, String(tab.sid).slice(2))?.zustand : null;
}

function Vorschau({ text }) {
  if (!text) return null;
  return (
    <pre className="mt-1 max-h-24 overflow-hidden whitespace-pre-wrap break-words rounded bg-slate-100 px-2 py-1 font-mono text-[11px] leading-snug text-slate-600 dark:bg-slate-900 dark:text-slate-300">
      {text}
    </pre>
  );
}

export default function ProjektWaehler({
  open, active, connections, projekte, running,
  onAktiv, onProjekt, onShell, onExtra, onClose, onEnde, onVerwalten, onZu,
}) {
  const s = useProjektStatus();
  const [filter, setFilter] = useState("");
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onZu();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onZu]);

  const warten = wartende(s);
  const f = filter.trim().toLowerCase();
  const passt = (name) => !f || name.toLowerCase().includes(f);
  const zeile = "flex w-full items-center gap-2 rounded px-2 py-2 text-left text-sm hover:bg-slate-100 dark:hover:bg-slate-700";
  const ueberschrift = "mb-1 mt-3 px-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400";
  const knopf = "shrink-0 rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-200 dark:text-slate-400 dark:hover:bg-slate-600";
  const wahl = (fn) => (...a) => {
    fn(...a);
    onZu();
  };

  return createPortal(
    <div
      data-projektwaehler
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 md:items-start md:pt-16"
      onPointerDown={(e) => e.target === e.currentTarget && onZu()}
    >
      <div className="flex max-h-[85dvh] w-full flex-col rounded-t-xl bg-white shadow-xl md:max-w-lg md:rounded-xl dark:bg-slate-800">
        <div className="flex items-center gap-2 border-b px-3 py-2 dark:border-slate-700">
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t("Projekt suchen …")}
            data-waehler-suche
            className="min-w-0 flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-900"
          />
          <button onClick={onZu} className={knopf} title={t("Schließen")}>✕</button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-1 pb-3 [touch-action:pan-y]">
          {warten.length > 0 && !f && (
            <>
              <div className={`${ueberschrift} text-rose-500`}>
                {t("Wartet auf dich ({0})", warten.length)}
              </div>
              {warten.map((w) => (
                <button
                  key={`${w.verbindung}/${w.projekt}`}
                  data-wartet={w.projekt}
                  onClick={wahl(() => onProjekt(w.verbindung, w.projekt))}
                  className={`${zeile} flex-col !items-stretch border border-rose-200 dark:border-rose-900`}
                >
                  <span className="flex items-center gap-2">
                    <StatusPunkt zustand="wartet" />
                    <span className="font-medium">{w.projekt}</span>
                    <span className="text-xs text-slate-400">{w.verbindung}</span>
                  </span>
                  <Vorschau text={w.text} />
                </button>
              ))}
            </>
          )}

          {open.length > 0 && !f && (
            <>
              <div className={ueberschrift}>{t("Offen")}</div>
              {open.map((tab) => {
                const k = keyOf(tab);
                const z = istProjektSid(tab.sid)
                  ? statusVon(s, tab.name, String(tab.sid).slice(2))?.zustand
                  : running.some((r) => keyOf(r) === k) ? "frei" : null;
                return (
                  <div key={k} className="flex items-center" data-offen={k}>
                    <button
                      onClick={wahl(() => onAktiv(k))}
                      className={`${zeile} ${active === k ? "bg-slate-100 font-semibold dark:bg-slate-700" : ""}`}
                    >
                      <StatusPunkt zustand={z} />
                      <span className="truncate">{tabLabel(tab.name, tab.sid)}</span>
                    </button>
                    <button onClick={() => onClose(tab)} className={knopf} title={t("Fenster schließen (Session läuft weiter)")}>×</button>
                    <button onClick={() => onEnde(tab)} className={`${knopf} hover:!text-red-600`} title={istProjektSid(tab.sid) ? t("Projekt-Terminal beenden") : t("Session beenden")}>⏻</button>
                  </div>
                );
              })}
            </>
          )}

          {connections.map((c) => {
            const liste = (projekte[c.name] || []).filter((p) => passt(p.name));
            if (f && !liste.length && !passt(c.name)) return null;
            return (
              <div key={c.name} data-verbindung={c.name}>
                <div className={`${ueberschrift} flex items-center gap-1 normal-case`}>
                  <span className="flex-1 truncate">{c.name}</span>
                  <button onClick={wahl(() => onShell(c.name))} className={`${knopf} normal-case`} title={`${c.user}@${c.host}`}>
                    {t("Shell")}
                  </button>
                  <button onClick={wahl(() => onExtra(c.name))} className={`${knopf} normal-case`} title={t("Weiteres Terminal auf dieser Verbindung öffnen")}>
                    {t("+ Terminal")}
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2">
                  {liste.map((p) => {
                    const st = statusVon(s, c.name, p.name);
                    return (
                      <button
                        key={p.name}
                        data-projekt-wahl={`${c.name}/${p.name}`}
                        onClick={wahl(() => onProjekt(c.name, p.name))}
                        title={p.pfad}
                        className={zeile}
                      >
                        <StatusPunkt zustand={st?.zustand || "aus"} className={st ? "" : "invisible"} />
                        <span className="min-w-0 flex-1 truncate">{p.name}</span>
                        {st && st.zustand !== "frei" && (
                          <span className="shrink-0 text-[11px] text-slate-400">{t(STATUS_TEXT[st.zustand])}</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
          <button onClick={wahl(onVerwalten)} className={`${zeile} mt-2 text-slate-500`}>
            ⚙ {t("Verbindungen und Projekte verwalten")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
