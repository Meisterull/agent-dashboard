import { useEffect, useState } from "react";
import { getProjektKonto, projektNeustart } from "../api";
import { bestaetigen, melden } from "./Dialog";
import KontoAbzeichen from "./KontoAbzeichen";
import { t } from "../sprache";

// Claude-Konto eines Projekt-Terminals (F14). Seit 19.12.2026 steht der
// Normalfall als Abzeichen IM TAB (onKonto) — oben rechts über dem Terminal
// verdeckte „● Firma“ am Handy Text. Über dem Terminal bleiben nur Fehler
// und der Abweichungs-Hinweis mit Neustart-Knopf (selten, will eine Handlung) —
// bewusst als Überlagerung: eine Zeile, die die Terminalhöhe ändert, ließe
// Claude Code neu zeichnen (doppelte Zeilen, s. CLAUDE.md → Projekt-Terminals).
// Gefragt wird beim Aktivieren des Tabs und nach Änderungen an Projekten bzw.
// Agenten-Einstellungen; läuft die Sitzung mit einem anderen Konto als
// eingestellt, gibt es Hinweis + Neustart-Knopf (Claude wird beendet und mit
// `claude --continue` unter dem neuen Konto gestartet — Verlauf bleibt, weil
// die Konten ihr Gedächtnis teilen).
export default function ProjektKonto({ name, projekt, aktiv, onKonto }) {
  const [stand, setStand] = useState(null);
  const [weg, setWeg] = useState(false); // Hinweis für diesen Stand weggeklickt
  const [busy, setBusy] = useState(false);

  const laden = () =>
    getProjektKonto(name, projekt)
      .then((d) => {
        setStand(d);
        setWeg(false);
      })
      .catch(() => setStand(null));

  useEffect(() => {
    if (!aktiv) return undefined;
    laden();
    // kurz nach dem Öffnen noch einmal: die tmux-Sitzung entsteht erst mit
    // dem Terminal, die Marke steht dann erst einen Moment später
    const spaeter = setTimeout(laden, 4000);
    const neu = () => laden();
    window.addEventListener("projekte:changed", neu);
    window.addEventListener("agenten:einstellungen", neu);
    return () => {
      clearTimeout(spaeter);
      window.removeEventListener("projekte:changed", neu);
      window.removeEventListener("agenten:einstellungen", neu);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, projekt, aktiv]);

  const gemeldet = stand && !stand.fehler ? stand.ist || stand.soll || null : null;
  useEffect(() => {
    onKonto?.(gemeldet);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gemeldet?.id, gemeldet?.name, gemeldet?.farbe]);

  if (!aktiv || !stand) return null;
  if (stand.fehler)
    return (
      <div data-projekt-konto="fehler" className="absolute right-2 top-1 z-10 max-w-[80%] rounded bg-red-100 px-2 py-1 text-[11px] text-red-800 shadow dark:bg-red-950 dark:text-red-200">
        {stand.fehler}
      </div>
    );
  const { soll, ist } = stand;
  const abweichend = soll && ist && soll.id !== ist.id;

  const neustarten = async () => {
    if (
      !(await bestaetigen({
        title: t("Mit anderem Konto neu starten"),
        text: t(
          "Claude in „{0}“ wird beendet und mit {1} neu gestartet (claude --continue). Läuft gerade eine Antwort, bricht sie ab.",
          projekt,
          soll.name,
        ),
        ok: t("Neu starten"),
      }))
    )
      return;
    setBusy(true);
    try {
      await projektNeustart(name, projekt);
      await laden();
    } catch (e) {
      melden({ title: t("Neustart fehlgeschlagen"), text: String(e.message || e) });
    } finally {
      setBusy(false);
    }
  };

  if (!abweichend || weg) return null; // Abzeichen steht im Tab
  return (
    <div
      data-projekt-konto="abweichend"
      className="absolute right-2 top-1 z-10 flex max-w-[90%] flex-wrap items-center gap-1 rounded bg-amber-50 px-2 py-1 text-[11px] text-amber-900 shadow dark:bg-amber-950 dark:text-amber-100"
    >
      <span>{t("läuft mit")}</span>
      <KontoAbzeichen konto={ist} />
      <span>{t("eingestellt ist")}</span>
      <KontoAbzeichen konto={soll} />
      <button
        type="button"
        onClick={neustarten}
        disabled={busy}
        data-projekt-neustart
        className="rounded bg-amber-600 px-2 py-0.5 font-medium text-white disabled:opacity-40"
      >
        {busy ? "…" : t("neu starten")}
      </button>
      <button type="button" onClick={() => setWeg(true)} title={t("Hinweis ausblenden")} className="px-1 opacity-60 hover:opacity-100">
        ✕
      </button>
    </div>
  );
}
