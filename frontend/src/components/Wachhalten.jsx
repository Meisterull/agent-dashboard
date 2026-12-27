import { useEffect, useState } from "react";
import { t } from "../sprache";
import { EREIGNIS, aktiv, istAn, letzterFehler, setzeAn, unterstuetzt } from "../wachhalten";

export function useWachhalten() {
  const lesen = () => ({ an: istAn(), aktiv: aktiv(), fehler: letzterFehler() });
  const [z, setZ] = useState(lesen);
  useEffect(() => {
    const neu = () => setZ(lesen());
    window.addEventListener(EREIGNIS, neu);
    return () => window.removeEventListener(EREIGNIS, neu);
  }, []);
  return z;
}

function titel(z) {
  if (!z.an) return t("Bildschirm darf ausgehen — tippen zum Wachhalten");
  if (z.fehler) return t("Wachhalten vom Browser abgelehnt ({0}) — z. B. im Energiesparmodus", z.fehler);
  return t("Bildschirm bleibt an, solange das Dashboard offen ist — tippen zum Ausschalten");
}

// Knopf in der TopBar: 👁 = wach, 💤 = darf ausgehen (bis 26.12.2026 🔆 —
// neben ☀️ für das Farbschema zum Verwechseln ähnlich).
export function WachhaltenKnopf() {
  const z = useWachhalten();
  if (!unterstuetzt()) return null;
  return (
    <button
      data-wachhalten-knopf
      aria-pressed={z.an}
      onClick={() => setzeAn(!z.an)}
      title={titel(z)}
      className={
        "rounded border px-2 py-1 dark:border-slate-600 " +
        (z.an && !z.fehler
          ? "border-amber-400 bg-amber-50 hover:bg-amber-100 dark:bg-amber-900/30 dark:hover:bg-amber-900/50"
          : "border-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800")
      }
    >
      {z.an ? (z.fehler ? "⚠️" : "👁") : "💤"}
    </button>
  );
}

// Abschnitt in den Einstellungen.
export function WachhaltenEinstellung() {
  const z = useWachhalten();
  return (
    <div data-einstellung-wachhalten>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">{t("Bildschirm")}</span>
      {unterstuetzt() ? (
        <>
          <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <input type="checkbox" checked={z.an} onChange={(e) => setzeAn(e.target.checked)} />
            {t("Bildschirm wachhalten, solange das Dashboard offen ist")}
          </label>
          <p className="mt-1 text-xs text-slate-400">
            {z.an && z.fehler
              ? t("Der Browser hat das Wachhalten abgelehnt ({0}) — oft im Energiesparmodus. Neuer Versuch beim nächsten Tippen.", z.fehler)
              : t("Wirkt sofort und nur auf diesem Gerät. Im Hintergrund oder in einem anderen Tab gibt der Browser den Bildschirm wieder frei.")}
          </p>
        </>
      ) : (
        <p className="text-xs text-slate-400">
          {t("Dieser Browser kann den Bildschirm nicht wachhalten (Screen Wake Lock fehlt oder keine https-Verbindung).")}
        </p>
      )}
    </div>
  );
}
