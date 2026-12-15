import { useEffect, useState } from "react";
import {
  EREIGNIS,
  HINWEIS_KURZ_MS,
  HINWEIS_STUFEN,
  hinweisStufe,
  mausStandard,
  setzeHinweisStufe,
  setzeMausStandard,
} from "../termMaus";
import { t } from "../sprache";
import { WISCH_TEMPI, WISCH_TEMPO_EREIGNIS, setzeWischTempo, wischTempo } from "../termScroll";

// Hinweis oben rechts im Terminal (Issue #68). Bisher stand „App steuert die
// Maus …" dauerhaft da, sobald eine TUI Maus-Reporting einschaltete — in
// Projekt-Terminals (tmux mit `mouse on`) also immer, und am Handy über bis
// zu 90 % der Breite, mitten auf der Statuszeile von Claude Code.
// Jetzt je Gerät: aus | kurz (Standard: 4 s beim Einschalten) | immer.
//   captured  xterm meldet Maus-Ereignisse an die App (Klasse enable-mouse-events)
//   appWill   die App hat Maus-Reporting angefordert (auch wenn zurückgehalten)
//   modus     "app" | "markieren" — Schalter 🖱/✂ in der Tastenleiste
//   verdeckt  Kopier-Modus liegt darüber
export default function MausHinweis({ captured, appWill, modus, verdeckt }) {
  const [stufe, setStufe] = useState(hinweisStufe);
  const [kurz, setKurz] = useState(false); // Stufe „kurz": gerade eingeblendet
  const [rueckweg, setRueckweg] = useState(false); // nach ✕: wo man es wieder einschaltet

  useEffect(() => {
    const neu = () => setStufe(hinweisStufe());
    window.addEventListener(EREIGNIS, neu);
    return () => window.removeEventListener(EREIGNIS, neu);
  }, []);

  // Worüber es gerade etwas zu sagen gibt: im Modus „App", wenn die App die
  // Maus wirklich hat; im Modus „Markieren", wenn sie sie haben wollte.
  const anlass = modus === "markieren" ? appWill : captured;
  useEffect(() => {
    if (!anlass) {
      setKurz(false);
      return undefined;
    }
    setKurz(true);
    const timer = setTimeout(() => setKurz(false), HINWEIS_KURZ_MS);
    return () => clearTimeout(timer);
  }, [anlass, modus]);

  useEffect(() => {
    if (!rueckweg) return undefined;
    const timer = setTimeout(() => setRueckweg(false), HINWEIS_KURZ_MS);
    return () => clearTimeout(timer);
  }, [rueckweg]);

  const rahmen =
    "absolute right-2 top-1 z-10 max-w-[90%] rounded border border-slate-600 bg-slate-900/85 text-[10px] text-slate-300";
  if (verdeckt) return null;
  if (rueckweg)
    return (
      <div data-maus-hinweis="rueckweg" className={`pointer-events-none ${rahmen} px-2 py-0.5`}>
        {t("Hinweis aus — wieder einschalten: Einstellungen → Terminal")}
      </div>
    );
  if (!anlass || stufe === "aus" || (stufe === "kurz" && !kurz)) return null;
  return (
    <div
      data-maus-hinweis={modus}
      className={`pointer-events-none flex items-center gap-1 pl-2 ${rahmen}`}
    >
      <span className="py-0.5">
        {modus === "markieren"
          ? t("✂ Markieren — Maus für App: 🖱")
          : t("App steuert die Maus — Markieren: Shift+Ziehen (Mac: ⌥) · Touch: ⎘")}
      </span>
      <button
        // Nur dieser Knopf nimmt Zeiger an — der Rest des Hinweises lässt
        // Klicks zum Terminal durch. 32 px: am Handy treffbar.
        onPointerDown={(e) => e.preventDefault()}
        onClick={() => {
          setzeHinweisStufe("aus");
          setRueckweg(true);
        }}
        title={t("Hinweis nicht mehr zeigen")}
        className="pointer-events-auto flex h-8 w-8 shrink-0 items-center justify-center rounded text-sm text-slate-400 hover:bg-slate-700 hover:text-slate-100"
      >
        ✕
      </button>
    </div>
  );
}

function Wahl({ wert, werte, onWahl, name }) {
  return (
    <span className="inline-flex overflow-hidden rounded border border-slate-300 dark:border-slate-600" data-wahl={name}>
      {werte.map(([w, beschriftung]) => (
        <button
          key={w}
          type="button"
          aria-pressed={wert === w}
          onClick={() => onWahl(w)}
          className={`px-3 py-1.5 text-xs ${
            wert === w
              ? "bg-sky-600 text-white"
              : "bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
          }`}
        >
          {beschriftung}
        </button>
      ))}
    </span>
  );
}

// Abschnitt „Terminal" im Einstellungs-Dialog: wirkt sofort und nur auf
// diesem Gerät (wie „Fenster", #50) — nicht über „Speichern".
export function TerminalMausEinstellung() {
  const [stufe, setStufe] = useState(hinweisStufe);
  const [standard, setStandard] = useState(mausStandard);
  const [tempo, setTempo] = useState(wischTempo);
  useEffect(() => {
    const neu = () => {
      setStufe(hinweisStufe());
      setStandard(mausStandard());
      setTempo(wischTempo());
    };
    window.addEventListener(EREIGNIS, neu);
    window.addEventListener(WISCH_TEMPO_EREIGNIS, neu);
    return () => {
      window.removeEventListener(EREIGNIS, neu);
      window.removeEventListener(WISCH_TEMPO_EREIGNIS, neu);
    };
  }, []);
  const stufenName = { aus: t("aus"), kurz: t("kurz"), immer: t("immer") };
  return (
    <div data-einstellung-terminal>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">{t("Terminal")}</span>
      <p className="mb-2 text-xs text-slate-400">
        {t("Wirkt sofort und nur auf diesem Gerät.")}
      </p>
      <div className="space-y-2 text-xs text-slate-600 dark:text-slate-300">
        <label className="flex flex-wrap items-center gap-2">
          <span className="w-40">{t("Maus-Hinweis im Terminal")}</span>
          <Wahl
            name="hinweis"
            wert={stufe}
            werte={HINWEIS_STUFEN.map((s) => [s, stufenName[s]])}
            onWahl={setzeHinweisStufe}
          />
        </label>
        <label className="flex flex-wrap items-center gap-2">
          <span className="w-40">{t("Maus in neuen Terminals")}</span>
          <Wahl
            name="standard"
            wert={standard}
            werte={[
              ["app", t("🖱 für die App")],
              ["markieren", t("✂ zum Markieren")],
            ]}
            onWahl={setzeMausStandard}
          />
        </label>
        <label className="flex flex-wrap items-center gap-2">
          <span className="w-40">{t("Wisch-Tempo (Finger)")}</span>
          <Wahl
            name="wischtempo"
            wert={tempo}
            werte={WISCH_TEMPI.map((v) => [v, t(`${String(v).replace(".", ",")}×`)])}
            onWahl={setzeWischTempo}
          />
        </label>
        <p className="text-slate-400">
          {t("Wisch-Tempo: so viele Zeilen rollt der Verlauf je Zeile Fingerweg — der Schwung nach dem Loslassen wird mit schneller. 1× = genau mit dem Finger.")}
        </p>
        <p className="text-slate-400">
          {t("„kurz“ zeigt den Hinweis 4 s, wenn eine App die Maus übernimmt. „✂ zum Markieren“: Ziehen markiert wie gewohnt, Klicks und Mausrad erreichen tmux/Claude Code dann nicht — den Verlauf zeigt der Kopier-Modus (⎘). Je Terminal umschaltbar mit 🖱/✂ in der Tastenleiste.")}
        </p>
      </div>
    </div>
  );
}
