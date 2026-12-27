import { t } from "../sprache";

// Einstellungen → Meldungen in Runden (27.12.2026, app/runden.py). Teil des
// normalen Formulars (wirkt mit „Speichern“).
const TAKTE = [0, 15, 30, 45, 60];

export default function RundenEinstellung({ settings, update }) {
  const m = { runde_min: 30, ruhe_von: "22:00", ruhe_bis: "07:00", ...(settings.meldungen || {}) };
  const setze = (patch) => update("meldungen", { ...m, ...patch });
  const feld = "rounded border border-slate-300 px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-800";
  return (
    <div data-einstellung-meldungen>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">🔔 {t("Meldungen in Runden")}</span>
      <p className="mb-2 text-xs text-slate-400">
        {t("Rückfragen, Nachrichten und Fertig-Meldungen kommen gesammelt als EINE Meldung; ein Tipp öffnet die Sammelstelle. Sofort kommen weiter: Freigaben, dringende Fragen, Erinnerungen, „wartet auf dich“ aus dem Terminal, Fehler, wegen denen die Automatik steht.")}
      </p>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label className="flex items-center gap-1">
          {t("Takt")}
          <select value={m.runde_min} data-runde-takt onChange={(e) => setze({ runde_min: Number(e.target.value) })} className={feld}>
            {TAKTE.map((n) => (
              <option key={n} value={n}>{n ? t("alle {0} min", n) : t("aus (alles sofort)")}</option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1">
          {t("Nachtruhe von")}
          <input type="time" value={m.ruhe_von} data-ruhe-von onChange={(e) => setze({ ruhe_von: e.target.value })} className={feld} />
        </label>
        <label className="flex items-center gap-1">
          {t("bis")}
          <input type="time" value={m.ruhe_bis} data-ruhe-bis onChange={(e) => setze({ ruhe_bis: e.target.value })} className={feld} />
        </label>
      </div>
      <p className="mt-1 text-xs text-slate-400">
        {t("Nachts keine Runden — was sich sammelt, kommt danach als eine Meldung. Beide Felder leeren = keine Nachtruhe.")}
      </p>
    </div>
  );
}
