// Tastenleiste unter dem Terminal, primär für Mobilgeräte ohne Sondertasten.
// Strg/Alt/Shift sind "sticky": antippen → gilt für die nächste Taste (auch
// eine von der Bildschirmtastatur getippte), danach automatisch wieder aus.
// So sind Kombis wie Shift+Tab oder Strg+C möglich.
//
// Wichtig: pointerdown wird abgefangen (preventDefault), damit die Buttons
// dem Terminal nicht den Fokus klauen — sonst klappt auf dem Handy die
// Bildschirmtastatur bei jedem Tastendruck zu.
//
// Aufgeräumt (27.12.2026): sichtbar nur, was man ständig braucht — ⚡
// Schnellbefehle, Esc, Tab, ↑ ↓, ⏎, Strg, ⌨, 📎. Der Rest liegt hinter „⋯“
// in einer zweiten Zeile (je Gerät gemerkt, `ui.tastenMehr`). Ein laufender
// Modus (⎘ Kopieren, Aa Textzeile, ✂ Markieren) bleibt vorne sichtbar, damit
// man ihn mit demselben Knopf wieder ausschalten kann.

import { useState } from "react";
import { t } from "../sprache";
import { lsGet, lsSet } from "../speicher";

const MODS = [
  ["ctrl", "Strg"],
  ["alt", "Alt"],
  ["shift", "Shift"],
];

// immer sichtbar
const HAUPT = [
  ["esc", "Esc"],
  ["tab", "Tab"],
  ["up", "↑"],
  ["down", "↓"],
  ["enter", "⏎"],
];

// hinter „⋯“
const KEYS = [
  ["esc", "Esc"],
  ["tab", "Tab"],
  ["shifttab", "⇧Tab"],
  ["up", "↑"],
  ["down", "↓"],
  ["left", "←"],
  ["right", "→"],
  ["enter", "⏎"],
  ["ctrlc", "^C"],
  ["home", "Pos1"],
  ["end", "Ende"],
  ["pageup", "Bild↑"],
  ["pagedown", "Bild↓"],
  ["delete", "Entf"],
];

// Buttons mit fest eingebautem Modifikator (Direkt-Kombis)
const FIXED = {
  shifttab: { key: "tab", mods: { shift: true } },
  ctrlc: { key: "c", mods: { ctrl: true } },
};

export default function KeyBar({
  mods,
  onToggleMod,
  onKey,
  onCopyMode,
  copyActive = false,
  onTextMode,
  textActive = false,
  onSchrift,
  onTastatur,
  onAnhang,
  anhangLaeuft = false,
  onMaus,
  mausModus = "app",
  onSchnell,
}) {
  const noFocusSteal = (e) => e.preventDefault();
  const [mehr, setMehr] = useState(() => lsGet("ui.tastenMehr") === "1");
  const mehrUmschalten = () =>
    setMehr((m) => {
      lsSet("ui.tastenMehr", m ? "0" : "1");
      return !m;
    });
  const grau = "min-w-[2rem] shrink-0 rounded bg-slate-700 px-2 py-1.5 text-xs text-slate-200";
  const blau = (an) =>
    `shrink-0 rounded px-2 py-1.5 text-xs font-semibold ${an ? "bg-sky-500 text-white" : "bg-slate-700 text-sky-300"}`;
  const trenner = <span className="mx-1 h-5 w-px shrink-0 bg-slate-700" />;
  const taste = ([name, label]) => {
    const fixed = FIXED[name];
    return (
      <button
        key={name}
        data-taste={name}
        onPointerDown={noFocusSteal}
        onClick={() => (fixed ? onKey(fixed.key, fixed.mods) : onKey(name))}
        className={grau}
      >
        {t(label)}
      </button>
    );
  };
  const mod = ([name, label]) => (
    <button
      key={name}
      data-mod={name}
      onPointerDown={noFocusSteal}
      onClick={() => onToggleMod(name)}
      className={`shrink-0 rounded px-2 py-1.5 text-xs font-semibold ${
        mods[name] ? "bg-sky-500 text-white" : "bg-slate-700 text-slate-200"
      }`}
    >
      {t(label)}
    </button>
  );

  const kopierKnopf = onCopyMode && (
    <button
      key="kopieren"
      data-kopier-modus
      onPointerDown={noFocusSteal}
      onClick={onCopyMode}
      title={t(
        "Kopier-Modus ein/aus: Terminal-Inhalt als frei markierbarer Text — funktioniert auch, wenn eine TUI (z.B. Claude Code) die Maus abfängt",
      )}
      className={blau(copyActive)}
    >
      ⎘
    </button>
  );
  const mausKnopf = onCopyMode && onMaus && (
    // Maus für die App oder zum Markieren (Issue #68) — je Terminal
    <button
      key="maus"
      data-maus-schalter={mausModus}
      onPointerDown={noFocusSteal}
      onClick={onMaus}
      aria-pressed={mausModus === "markieren"}
      title={
        mausModus === "markieren"
          ? t("✂ Markieren ist aktiv: Ziehen markiert, Strg+C kopiert. Klicks und Mausrad erreichen die App (tmux, Claude Code) nicht — den Verlauf zeigt ⎘. Antippen gibt der App die Maus zurück.")
          : t("🖱 Die App darf die Maus steuern (tmux, Claude Code). Antippen hält die Maus zurück — dann markiert Ziehen ganz normal.")
      }
      className={blau(mausModus === "markieren")}
    >
      {mausModus === "markieren" ? "✂" : "🖱"}
    </button>
  );
  // Aa: Textzeile überm Terminal (Terminal.jsx) — Androids Wortvorschläge
  // verdoppeln direkt im xterm getippten Text, in einem Input nicht.
  const textKnopf = onTextMode && (
    <button
      key="text"
      data-textzeile-knopf
      onPointerDown={noFocusSteal}
      onClick={onTextMode}
      title={t(
        "Textzeile ein/aus: mit der Handy-Tastatur samt Wortvorschlägen schreiben und am Stück senden — Vorschläge direkt ins Terminal verdoppeln den Text",
      )}
      className={blau(textActive)}
    >
      Aa
    </button>
  );
  const vorneModus = [copyActive && kopierKnopf, mausModus === "markieren" && mausKnopf, textActive && textKnopf].filter(Boolean);

  return (
    <div className="shrink-0 border-t border-slate-700 bg-slate-900">
      <div data-tastenleiste className="flex items-center gap-1 overflow-x-auto px-1 py-1">
        {onSchnell && (
          <button
            data-schnell-knopf
            onPointerDown={noFocusSteal}
            onClick={onSchnell}
            title={t("Schnellbefehle (/clear, weiter, eigene Textbausteine) — am PC auch Strg+Leertaste")}
            className="shrink-0 rounded bg-amber-500 px-2 py-1.5 text-xs font-semibold text-slate-900"
          >
            ⚡
          </button>
        )}
        {vorneModus}
        {HAUPT.map(taste)}
        {mod(MODS[0])}
        {onTastatur && (
          // ⌨ holt die Bildschirmtastatur gezielt oder schickt sie weg (Issue #27)
          <button
            onPointerDown={noFocusSteal}
            onClick={onTastatur}
            title={t("Bildschirmtastatur ein- oder ausblenden")}
            className="shrink-0 rounded bg-slate-700 px-2 py-1.5 text-xs text-sky-300"
          >
            ⌨
          </button>
        )}
        {onAnhang && (
          // 📎 Datei auf die Maschine dieses Terminals laden (Issue #53)
          <button
            data-anhang-knopf
            onPointerDown={noFocusSteal}
            onClick={onAnhang}
            disabled={anhangLaeuft}
            title={t(
              "Datei auf diese Maschine hochladen — der Pfad wird in die Eingabe eingefügt (auch: Datei aufs Terminal ziehen, Bild einfügen)",
            )}
            className={`shrink-0 rounded px-2 py-1.5 text-xs ${
              anhangLaeuft ? "animate-pulse bg-sky-500 text-white" : "bg-slate-700 text-sky-300"
            }`}
          >
            📎
          </button>
        )}
        <button
          data-tasten-mehr={mehr ? "auf" : "zu"}
          onPointerDown={noFocusSteal}
          onClick={mehrUmschalten}
          aria-expanded={mehr}
          title={mehr ? t("Weniger Tasten") : t("Mehr Tasten: Pfeile, Pos1/Ende, Kopieren, Schrift …")}
          className={`shrink-0 rounded px-2 py-1.5 text-xs font-semibold ${mehr ? "bg-slate-500 text-white" : "bg-slate-700 text-slate-300"}`}
        >
          ⋯
        </button>
      </div>
      {mehr && (
        <div data-tastenleiste-mehr className="flex items-center gap-1 overflow-x-auto px-1 pb-1">
          {!copyActive && kopierKnopf}
          {mausModus !== "markieren" && mausKnopf}
          {!textActive && textKnopf}
          {onCopyMode || onTextMode ? trenner : null}
          {onSchrift && (
            // A− / A+ : Schriftgröße, gemerkt pro Gerät (Issue #31)
            <>
              <button onPointerDown={noFocusSteal} onClick={() => onSchrift(-1)} title={t("Schrift kleiner")} className={grau}>
                A−
              </button>
              <button onPointerDown={noFocusSteal} onClick={() => onSchrift(1)} title={t("Schrift größer")} className={`${grau} font-semibold`}>
                A+
              </button>
              {trenner}
            </>
          )}
          {MODS.slice(1).map(mod)}
          {trenner}
          {KEYS.filter(([n]) => !HAUPT.some(([h]) => h === n)).map(taste)}
        </div>
      )}
    </div>
  );
}
