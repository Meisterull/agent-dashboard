import { t } from "../sprache";
import FensterMenue from "./FensterAuswahl";
import { WachhaltenKnopf } from "./Wachhalten";
import { LagebildKnopf } from "./Lagebild";
import { ErinnerungenAbzeichen } from "./MeineErinnerungen";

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
  // Mobil ist die Leiste eng: Session-Kennung ausblenden, Einstellungen/
  // Abmelden als Icon — sonst schiebt sich die Knopfreihe aus dem Bild.
  // pt-[max(…)] hält sie unter Notch/Statusleiste (viewport-fit=cover).
  return (
    <header className="flex items-center justify-between border-b bg-white px-3 pb-2.5 pt-[max(0.625rem,env(safe-area-inset-top))] sm:px-4 dark:border-slate-700 dark:bg-slate-900">
      {/* Titel gibt nach, wenn die Knöpfe (⏰-Abzeichen dazu) den Platz brauchen */}
      <h1 className="mr-2 min-w-0 truncate font-semibold text-slate-800 dark:text-slate-100">
        agent-dashboard
      </h1>
      <div className="flex shrink-0 items-center gap-2 text-xs text-slate-500 sm:gap-3 dark:text-slate-400">
        <span className="hidden sm:inline">{sessionId ? t("Session {0}…", sessionId.slice(0, 8)) : t("neue Session")}</span>
        <button
          onClick={onToggleViewMode}
          title={
            viewMode === "windows"
              ? t("Ein Panel vollflächig, Wechsel über Tabs unten")
              : t("Frei verschiebbare Fenster")
          }
          className="hidden rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 md:block dark:border-slate-600 dark:hover:bg-slate-800"
        >
          {viewMode === "windows" ? t("Tab-Modus") : t("Fenster-Modus")}
        </button>
        {viewMode === "windows" && (
          <>
            <button
              onClick={() => window.dispatchEvent(new Event("workspace:reset"))}
              title={t("Fensteranordnung auf Standard zurücksetzen")}
              className="hidden rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 md:block dark:border-slate-600 dark:hover:bg-slate-800"
            >
              {t("Fenster anordnen")}
            </button>
            <button
              onClick={() => window.dispatchEvent(new Event("workspace:views"))}
              title={t("Eigene Fensteranordnungen speichern und laden")}
              className="hidden rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 md:block dark:border-slate-600 dark:hover:bg-slate-800"
            >
              {t("Ansichten")}
            </button>
          </>
        )}
        {fenster.length > 1 && (
          <FensterMenue fenster={fenster} versteckt={versteckt} onUmschalten={onFensterUmschalten} />
        )}
        <ErinnerungenAbzeichen />
        <LagebildKnopf />
        <WachhaltenKnopf />
        <button
          onClick={onToggleTheme}
          title={theme === "dark" ? t("Hell-Modus") : t("Dunkel-Modus")}
          className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 dark:border-slate-600 dark:hover:bg-slate-800"
        >
          {theme === "dark" ? "☀️" : "🌙"}
        </button>
        <button
          onClick={onOpenSettings}
          title={t("Einstellungen")}
          className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 dark:border-slate-600 dark:hover:bg-slate-800"
        >
          <span className="sm:hidden">⚙️</span>
          <span className="hidden sm:inline">{t("Einstellungen")}</span>
        </button>
        <button
          onClick={onLogout}
          title={t("Session-Cookie löschen und zum Login zurück")}
          className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 dark:border-slate-600 dark:hover:bg-slate-800"
        >
          <span className="sm:hidden">🚪</span>
          <span className="hidden sm:inline">{t("Abmelden")}</span>
        </button>
      </div>
    </header>
  );
}
