// Abzeichen eines Claude-Kontos (F14): ● Name in der Farbe des Kontos —
// dieselben Farben wie die Statuszeile auf dem Server (Konto 1 gelb, Konto 2
// lila). Wird im Agenten-Panel, im Terminal-Kopf und am Task-Ergebnis gezeigt.
export const KONTO_FARBE = {
  gelb: "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200",
  lila: "bg-purple-100 text-purple-800 dark:bg-purple-900/40 dark:text-purple-200",
  blau: "bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200",
  gruen: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200",
  rot: "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200",
  grau: "bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200",
};

// kurz: am Handy (unter md) nur der farbige Punkt — für die Tab-Leiste.
export default function KontoAbzeichen({ konto, title, className = "", kurz = false }) {
  if (!konto) return null;
  return (
    <span
      data-konto={konto.id}
      title={title || konto.name}
      className={`inline-flex shrink-0 items-center gap-0.5 rounded px-1 text-[10px] leading-4 ${KONTO_FARBE[konto.farbe] || KONTO_FARBE.grau} ${className}`}
    >
      ●{kurz ? <span className="max-md:hidden"> {konto.name}</span> : ` ${konto.name}`}
    </span>
  );
}
