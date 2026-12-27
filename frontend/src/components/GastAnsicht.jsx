import { lazy, Suspense, useEffect, useState } from "react";
import { gastProjektNeu, gastProjektWeg, getIch } from "../api";
import { t } from "../sprache";
import Terminal from "./Terminal";
import FilesPanel from "./FilesPanel";
import Wissen from "./Wissen";
import { bestaetigen, DialogHost, melden, nachfragen } from "./Dialog";

const EditorModal = lazy(() => import("./EditorModal"));

// Gast-Ansicht (25.12.2026, app/benutzer.py): nur die freigegebenen Projekte,
// je Projekt Terminal + Dateien, sonst nichts. Handy zuerst: oben eine
// Zeile mit Projekt, Umschalter Terminal/Dateien und Abmelden.
//
// Alles bleibt gemountet (hidden statt aushängen) — sonst risse jeder
// Wechsel zu „Dateien“ die Terminal-Verbindung ab.
export default function GastAnsicht({ onLogout, theme, onToggleTheme }) {
  const [ich, setIch] = useState(null);
  const [fehler, setFehler] = useState(null);
  const [projekt, setProjekt] = useState(null);
  const [ansicht, setAnsicht] = useState("terminal");
  const [offen, setOffen] = useState(null); // Datei im Editor

  const laden = (waehle) =>
    getIch()
      .then((d) => {
        setIch(d);
        setProjekt((p) => {
          const namen = (d.projekte || []).map((x) => x.name);
          if (waehle && namen.includes(waehle)) return waehle;
          return namen.includes(p) ? p : namen[0] || null;
        });
      })
      .catch((e) => setFehler(String(e.message || e)));
  useEffect(() => {
    laden();
  }, []);

  // Eigenes Projekt: Ordner in ihrem Home, danach gleich dorthin
  const neuesProjekt = async () => {
    const name = await nachfragen({
      title: t("Neues Projekt"),
      text: t("Name des Projekts — daraus wird ein Ordner in deinem Home und ein eigenes Terminal."),
      label: t("Name"),
      ok: t("Anlegen"),
    });
    if (!name || !name.trim()) return;
    try {
      const erg = await gastProjektNeu(name.trim());
      await laden(erg.name);
      setAnsicht("terminal");
    } catch (e) {
      melden({ title: t("Projekt nicht angelegt"), text: String(e.message || e) });
    }
  };

  const entfernen = async (p) => {
    if (
      !(await bestaetigen({
        title: t("Projekt entfernen"),
        text: t("„{0}“ verschwindet aus der Liste, das Terminal wird beendet. Der Ordner {1} mit allen Dateien bleibt.", p.name, p.pfad),
        ok: t("Entfernen"),
        danger: true,
      }))
    )
      return;
    try {
      await gastProjektWeg(p.name);
      await laden();
    } catch (e) {
      melden({ title: t("Nicht entfernt"), text: String(e.message || e) });
    }
  };

  // Nach dem Umschalten neu fitten (Terminal.jsx hört auf resize)
  useEffect(() => {
    const id = setTimeout(() => window.dispatchEvent(new Event("resize")), 50);
    return () => clearTimeout(id);
  }, [projekt, ansicht]);

  const knopf = (an) =>
    `shrink-0 rounded px-2 py-1 text-xs ${
      an
        ? "bg-blue-600 text-white"
        : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
    }`;

  return (
    <div
      data-gast-ansicht
      className="flex h-[var(--app-h,100dvh)] flex-col bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-100"
    >
      <div className="flex items-center gap-1 overflow-x-auto border-b bg-white px-2 py-1 dark:border-slate-700 dark:bg-slate-900">
        {(ich?.projekte || []).map((p) => (
          <span key={p.name} className="flex shrink-0 items-center">
            <button
              data-projekt={p.name}
              onClick={() => setProjekt(p.name)}
              className={knopf(projekt === p.name)}
            >
              {p.name}
            </button>
            {p.eigen && projekt === p.name && (
              <button
                data-projekt-weg={p.name}
                onClick={() => entfernen(p)}
                title={t("Projekt aus der Liste nehmen (Ordner bleibt)")}
                className="ml-0.5 rounded px-1 py-1 text-xs text-slate-400 hover:bg-slate-100 hover:text-red-600 dark:hover:bg-slate-800"
              >
                ✕
              </button>
            )}
          </span>
        ))}
        {ich && (
          <button
            data-projekt-neu
            onClick={neuesProjekt}
            title={t("Eigenes Projekt anlegen")}
            className="shrink-0 rounded border border-dashed border-slate-300 px-2 py-1 text-xs text-slate-500 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-800"
          >
            + {t("Projekt")}
          </button>
        )}
        <span className="flex-1" />
        <button
          data-ansicht="terminal"
          onClick={() => setAnsicht("terminal")}
          className={knopf(ansicht === "terminal")}
          title={t("Terminal")}
        >
          ⌨ <span className="hidden sm:inline">{t("Terminal")}</span>
        </button>
        <button
          data-ansicht="dateien"
          onClick={() => setAnsicht("dateien")}
          className={knopf(ansicht === "dateien")}
          title={t("Dateien")}
        >
          📁 <span className="hidden sm:inline">{t("Dateien")}</span>
        </button>
        <button
          data-gast-wissen
          onClick={() => window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: "wissen" }))}
          title={t("Wissen zu deinen Projekten")}
          className="shrink-0 rounded px-1.5 py-1 text-xs text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
        >
          🧠
        </button>
        <button
          onClick={onToggleTheme}
          title={t("Hell/Dunkel umschalten")}
          className="shrink-0 rounded px-1.5 py-1 text-xs text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
        >
          {theme === "dark" ? "☀️" : "🌙"}
        </button>
        <button
          data-abmelden
          onClick={onLogout}
          title={ich ? t("{0} abmelden", ich.name) : t("Abmelden")}
          className="shrink-0 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800"
        >
          {t("Abmelden")}
        </button>
      </div>

      {fehler && <p className="p-4 text-sm text-red-600 dark:text-red-400">{fehler}</p>}
      {ich && !ich.projekte?.length && (
        <p data-keine-projekte className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">
          {t("Für dich ist noch kein Projekt freigegeben. Mit „+ Projekt“ legst du ein eigenes an.")}
        </p>
      )}

      <div className="relative min-h-0 flex-1">
        {(ich?.projekte || []).map((p) => (
          <div key={p.name} className={projekt === p.name ? "absolute inset-0" : "hidden"}>
            <div className={ansicht === "terminal" ? "h-full" : "hidden"}>
              <Terminal ohneStatus
                name={ich.verbindung}
                sid={`p:${p.name}`}
                visible={projekt === p.name && ansicht === "terminal"}
              />
            </div>
            <div className={ansicht === "dateien" ? "h-full overflow-hidden bg-white dark:bg-slate-900" : "hidden"}>
              <FilesPanel
                fest={{ source: ich.verbindung, wurzel: p.pfad }}
                onOpenFile={setOffen}
              />
            </div>
          </div>
        ))}
      </div>

      {offen && (
        <Suspense fallback={null}>
          <EditorModal
            source={offen.source}
            path={offen.path}
            line={offen.line}
            onClose={() => setOffen(null)}
          />
        </Suspense>
      )}
      <Wissen />
      <DialogHost />
    </div>
  );
}
