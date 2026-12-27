import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { getSettings } from "../api";
import { t } from "../sprache";
import { TASTEN, VORGABE, liste } from "../schnellbefehle";

// ⚡-Liste über dem Terminal (27.12.2026): ein Tipp tippt den Text ins
// Terminal (mit oder ohne Enter) bzw. schickt die Tasten-Folge. Am Handy
// unten als Blatt, am PC als kleines Fenster. Pfeile + Enter gehen auch.
export default function Schnellbefehle({ onText, onTasten, onZu }) {
  const [eintraege, setEintraege] = useState(VORGABE);
  const [wahl, setWahl] = useState(0);
  useEffect(() => {
    getSettings().then((s) => setEintraege(liste(s))).catch(() => {});
  }, []);
  const alle = [
    ...eintraege.map((e) => ({ titel: e.text, art: "text", e })),
    ...TASTEN.map(([titel, folge]) => ({ titel: t(titel), art: "tasten", folge })),
  ];
  const ausfuehren = (x) => {
    onZu();
    if (x.art === "text") onText(x.e.text, x.e.senden);
    else onTasten(x.folge);
  };
  useEffect(() => {
    const taste = (ev) => {
      if (ev.key === "Escape") onZu();
      else if (ev.key === "ArrowDown") setWahl((w) => (w + 1) % alle.length);
      else if (ev.key === "ArrowUp") setWahl((w) => (w - 1 + alle.length) % alle.length);
      else if (ev.key === "Enter") ausfuehren(alle[wahl]);
      else return;
      ev.preventDefault();
      ev.stopPropagation();
    };
    document.addEventListener("keydown", taste, true);
    return () => document.removeEventListener("keydown", taste, true);
  });
  return createPortal(
    <div
      data-schnellbefehle
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/30 md:items-center"
      onPointerDown={(ev) => ev.target === ev.currentTarget && onZu()}
    >
      <div className="max-h-[70dvh] w-full overflow-y-auto overscroll-contain rounded-t-xl bg-white p-1 shadow-xl md:max-w-sm md:rounded-xl dark:bg-slate-800">
        <div className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
          ⚡ {t("Schnellbefehle")}
        </div>
        {alle.map((x, i) => (
          <button
            key={i}
            data-schnell={x.titel}
            onPointerDown={(ev) => ev.preventDefault()}
            onClick={() => ausfuehren(x)}
            // nur bei echter Bewegung: die Liste geht oft UNTER dem Zeiger auf
            onMouseMove={() => wahl !== i && setWahl(i)}
            className={`flex w-full items-center gap-2 rounded px-3 py-2.5 text-left text-sm ${
              i === wahl ? "bg-slate-100 dark:bg-slate-700" : ""
            } ${x.art === "tasten" ? "text-slate-500 dark:text-slate-400" : "text-slate-800 dark:text-slate-100"}`}
          >
            <span className="min-w-0 flex-1 truncate">{x.titel}</span>
            {x.art === "text" && (
              <span className="shrink-0 text-[11px] text-slate-400">
                {x.e.senden ? t("senden ⏎") : t("nur einfügen")}
              </span>
            )}
          </button>
        ))}
        <div className="px-3 py-1.5 text-[11px] text-slate-400">
          {t("Eigene Befehle: Einstellungen → Schnellbefehle")}
        </div>
      </div>
    </div>,
    document.body,
  );
}
