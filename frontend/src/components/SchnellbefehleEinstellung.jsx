import { t } from "../sprache";
import { VORGABE, liste } from "../schnellbefehle";

// Einstellungen → Schnellbefehle (27.12.2026) und Status-Meldungen der
// Projekt-Terminals. Teil des normalen Formulars (wirkt mit „Speichern“).
export default function SchnellbefehleEinstellung({ settings, update }) {
  const eintraege = liste(settings);
  const setze = (neu) => update("schnellbefehle", neu);
  const aendere = (i, patch) => setze(eintraege.map((e, j) => (j === i ? { ...e, ...patch } : e)));
  const push = (settings.projektstatus || {}).push !== false;
  return (
    <div data-einstellung-schnellbefehle className="space-y-3">
      <div>
        <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">
          ⚡ {t("Schnellbefehle")}
        </span>
        <p className="mb-2 text-xs text-slate-400">
          {t("Stehen hinter ⚡ in der Tastenleiste (am PC auch Strg+Leertaste) — auf allen Geräten gleich. „Senden“ schickt Enter hinterher.")}
        </p>
        <div className="space-y-1">
          {eintraege.map((e, i) => (
            <div key={i} className="flex items-center gap-1">
              <input
                value={e.text}
                onChange={(ev) => aendere(i, { text: ev.target.value })}
                data-schnell-text={i}
                className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm dark:border-slate-600 dark:bg-slate-800"
              />
              <label className="flex shrink-0 items-center gap-1 text-xs text-slate-500">
                <input type="checkbox" checked={e.senden} onChange={(ev) => aendere(i, { senden: ev.target.checked })} />
                {t("senden")}
              </label>
              <button
                onClick={() => setze(eintraege.filter((_, j) => j !== i))}
                title={t("Entfernen")}
                className="shrink-0 rounded px-1.5 text-slate-400 hover:text-red-600"
              >
                ✕
              </button>
            </div>
          ))}
        </div>
        <div className="mt-1 flex gap-2">
          <button
            onClick={() => setze([...eintraege, { text: "", senden: true }])}
            data-schnell-neu
            className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            + {t("Befehl")}
          </button>
          <button
            onClick={() => setze(VORGABE)}
            className="rounded px-2 py-0.5 text-xs text-slate-400 hover:underline"
          >
            {t("Vorgabe wiederherstellen")}
          </button>
        </div>
      </div>
      <label className="flex items-start gap-2">
        <input
          type="checkbox"
          checked={push}
          data-projektstatus-push
          onChange={(ev) => update("projektstatus", { ...(settings.projektstatus || {}), push: ev.target.checked })}
          className="mt-1"
        />
        <span>
          <span className="block font-medium text-slate-600 dark:text-slate-300">
            {t("Push, wenn ein Projekt auf dich wartet oder fertig ist")}
          </span>
          <span className="block text-xs text-slate-400">
            {t("„Wartet“ = Claude stellt eine Rückfrage oder braucht eine Freigabe; „fertig“ = nach mehr als 2 Minuten Arbeit. Nicht, solange du das Terminal gerade offen hast.")}
          </span>
        </span>
      </label>
    </div>
  );
}
