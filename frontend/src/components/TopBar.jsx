import { useEffect, useRef, useState } from "react";
import { t } from "../sprache";
import { FensterListe } from "./FensterAuswahl";
import { useWachhalten } from "./Wachhalten";
import { LagebildKnopf } from "./Lagebild";
import { ErinnerungenAbzeichen } from "./MeineErinnerungen";
import { setzeAn, unterstuetzt } from "../wachhalten";
import { useProjektStatus, wartende } from "../projektStatus";
import { useOffeneFragen } from "../offeneFragen";

// Kopfleiste (aufgeräumt 27.12.2026): sichtbar nur Titel, Abzeichen (⏰
// Erinnerungen, ⏳ wartende Projekte), ⚙ und ☰. Alles Seltene — Fenster,
// Lagebild, Wachhalten, Hell/Dunkel, Tab-/Fenster-Modus, Abmelden — steht im
// ☰-Menü. Gleich auf Handy und PC.

// ⏳ n = wartende Terminals + offene Rückfragen an dich; öffnet die
// Sammelstelle (Stufe B, 27.12.2026)
function WartenAbzeichen() {
  const s = useProjektStatus();
  const { fragen } = useOffeneFragen();
  const n = wartende(s).length + fragen.length;
  if (!n) return null;
  return (
    <button
      data-warten-abzeichen
      onClick={() => window.dispatchEvent(new Event("sammelstelle:auf"))}
      title={t("Wartet auf dich — Sammelstelle öffnen")}
      className="rounded border border-rose-400 bg-rose-100 px-2 py-1 font-semibold text-rose-700 dark:border-rose-700 dark:bg-rose-950 dark:text-rose-300"
    >
      ⏳ {n}
    </button>
  );
}

function Eintrag({ onClick, children, ...rest }) {
  return (
    <button
      onClick={onClick}
      className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-sm text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-700"
      {...rest}
    >
      {children}
    </button>
  );
}

function HauptMenue({ theme, onToggleTheme, viewMode, onToggleViewMode, onLogout, fenster, versteckt, onFensterUmschalten, sessionId }) {
  const [offen, setOffen] = useState(false);
  const [fensterAuf, setFensterAuf] = useState(false);
  const wurzel = useRef(null);
  const wach = useWachhalten();
  useEffect(() => {
    if (!offen) return undefined;
    const weg = (e) => !wurzel.current?.contains(e.target) && setOffen(false);
    const taste = (e) => e.key === "Escape" && setOffen(false);
    document.addEventListener("pointerdown", weg, true);
    document.addEventListener("keydown", taste);
    return () => {
      document.removeEventListener("pointerdown", weg, true);
      document.removeEventListener("keydown", taste);
    };
  }, [offen]);
  const zu = (fn) => () => {
    setOffen(false);
    fn();
  };
  return (
    <div ref={wurzel} className="relative">
      <button
        onClick={() => setOffen((o) => !o)}
        aria-expanded={offen}
        data-hauptmenue
        title={t("Menü")}
        className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 dark:border-slate-600 dark:hover:bg-slate-800"
      >
        ☰
      </button>
      {offen && (
        <div
          data-hauptmenue-liste
          className="absolute right-0 z-50 mt-1 max-h-[80dvh] w-64 overflow-y-auto rounded-lg border border-slate-200 bg-white p-1 shadow-xl dark:border-slate-700 dark:bg-slate-800"
        >
          <Eintrag data-menue="lagebild" onClick={zu(() => window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: "lagebild" })))}>
            📋 {t("Lagebild — Stand aller Projekte")}
          </Eintrag>
          <Eintrag data-menue="wissen" onClick={zu(() => window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: "wissen" })))}>
            🧠 {t("Wissen — Fakten und Entscheidungen")}
          </Eintrag>
          {fenster.length > 1 && (
            <>
              <Eintrag data-menue="fenster" onClick={() => setFensterAuf((a) => !a)} aria-expanded={fensterAuf}>
                ▦ {t("Fenster ein-/ausblenden")} <span className="ml-auto text-xs text-slate-400">{fensterAuf ? "▾" : "▸"}</span>
              </Eintrag>
              {fensterAuf && (
                <div className="px-3 pb-1">
                  <FensterListe fenster={fenster} versteckt={versteckt} onUmschalten={onFensterUmschalten} />
                </div>
              )}
            </>
          )}
          <div className="hidden md:block">
            <Eintrag data-menue="ansicht" onClick={zu(onToggleViewMode)}>
              {viewMode === "windows" ? "▭ " + t("Tab-Modus") : "⧉ " + t("Fenster-Modus")}
            </Eintrag>
            {viewMode === "windows" && (
              <>
                <Eintrag data-menue="anordnen" onClick={zu(() => window.dispatchEvent(new Event("workspace:reset")))}>
                  ⊞ {t("Fenster anordnen")}
                </Eintrag>
                <Eintrag data-menue="ansichten" onClick={zu(() => window.dispatchEvent(new Event("workspace:views")))}>
                  ★ {t("Ansichten")}
                </Eintrag>
              </>
            )}
          </div>
          {unterstuetzt() && (
            <Eintrag data-menue="wachhalten" aria-pressed={wach.an} onClick={() => setzeAn(!wach.an)}>
              {wach.an ? (wach.fehler ? "⚠️" : "👁") : "💤"} {t("Bildschirm wachhalten")}
              <span className="ml-auto text-xs text-slate-400">{wach.an ? t("an") : t("aus")}</span>
            </Eintrag>
          )}
          <Eintrag data-menue="farbe" onClick={onToggleTheme}>
            {theme === "dark" ? "☀️ " + t("Hell-Modus") : "🌙 " + t("Dunkel-Modus")}
          </Eintrag>
          <div className="my-1 border-t border-slate-200 dark:border-slate-700" />
          <Eintrag data-menue="abmelden" onClick={zu(onLogout)}>
            🚪 {t("Abmelden")}
          </Eintrag>
          <div className="px-3 py-1 text-[11px] text-slate-400">
            {sessionId ? t("Session {0}…", sessionId.slice(0, 8)) : t("neue Session")}
          </div>
        </div>
      )}
    </div>
  );
}

export default function TopBar({
  sessionId,
  onOpenSettings,
  theme,
  onToggleTheme,
  viewMode,
  onToggleViewMode,
  onLogout,
  fenster = [],
  versteckt,
  onFensterUmschalten,
}) {
  // pt-[max(…)] hält die Leiste unter Notch/Statusleiste (viewport-fit=cover).
  return (
    <header className="flex items-center justify-between border-b bg-white px-3 pb-2 pt-[max(0.5rem,env(safe-area-inset-top))] sm:px-4 dark:border-slate-700 dark:bg-slate-900">
      {/* Titel gibt nach, wenn die Knöpfe (Abzeichen) den Platz brauchen */}
      <h1 className="mr-2 min-w-0 truncate font-semibold text-slate-800 dark:text-slate-100">
        agent-dashboard
      </h1>
      <div className="flex shrink-0 items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <WartenAbzeichen />
        <ErinnerungenAbzeichen />
        <LagebildKnopf nurDialog />
        <button
          onClick={onOpenSettings}
          title={t("Einstellungen")}
          data-einstellungen-knopf
          className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 dark:border-slate-600 dark:hover:bg-slate-800"
        >
          ⚙️
        </button>
        <HauptMenue
          theme={theme}
          onToggleTheme={onToggleTheme}
          viewMode={viewMode}
          onToggleViewMode={onToggleViewMode}
          onLogout={onLogout}
          fenster={fenster}
          versteckt={versteckt}
          onFensterUmschalten={onFensterUmschalten}
          sessionId={sessionId}
        />
      </div>
    </header>
  );
}
