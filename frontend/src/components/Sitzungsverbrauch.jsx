import { useState } from "react";
import { t } from "../sprache";
import KontoAbzeichen from "./KontoAbzeichen";

// Verbrauch der interaktiven Sitzungen (Issue #74) — von Claude Code selbst
// gemeldet (OpenTelemetry), nicht aus den Automatik-Läufen. Kompakt: heute in
// einer Zeile, die letzten sieben Tage als Mini-Balken; aufgeklappt je Modell
// und je Reasoning-Stufe. Keine breite Tabelle (Handy).
const fmtTok = (n) => (n >= 999500 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n || 0));

export default function Sitzungsverbrauch({ daten, konten }) {
  const [offen, setOffen] = useState(false);
  if (!daten) return null;
  const tage = [...daten.tage].reverse(); // ältester links, heute rechts
  const hoechst = Math.max(...tage.map((d) => d.kosten), 0.000001);
  const woche = tage.reduce((s, d) => s + d.kosten, 0);
  return (
    <div data-sitzungsverbrauch className="rounded bg-slate-50 p-1.5 text-xs dark:bg-slate-800">
      <button onClick={() => setOffen((v) => !v)} className="flex w-full items-center gap-2 text-left text-slate-600 dark:text-slate-300">
        <span className="shrink-0">{offen ? "▾" : "▸"}</span>
        <span className="min-w-0 flex-1 truncate">
          {t("Sitzungen heute: {0} Tok · {1} $", fmtTok(daten.heute.tokens), daten.heute.kosten.toFixed(2))}
          <span className="text-slate-400"> · {t("7 Tage {0} $", woche.toFixed(2))}</span>
        </span>
        {/* Mini-Balken: sieben Tage, heute ganz rechts */}
        <span className="flex h-5 shrink-0 items-end gap-0.5" title={t("Kosten je Tag, letzte 7 Tage")}>
          {tage.map((d) => (
            <span
              key={d.datum}
              data-balken={d.datum}
              className="w-1.5 rounded-sm bg-sky-500"
              style={{ height: `${Math.max(d.kosten > 0 ? 12 : 4, Math.round((d.kosten / hoechst) * 100))}%`, opacity: d.kosten > 0 ? 1 : 0.25 }}
            />
          ))}
        </span>
      </button>
      {offen && (
        <div className="mt-1 space-y-0.5 text-[11px] text-slate-500 dark:text-slate-400">
          {daten.modelle.map((m) => (
            <div key={m.modell} className="font-mono">
              {m.modell}: {fmtTok(m.tokens)} Tok · {m.kosten.toFixed(2)} $
            </div>
          ))}
          {daten.stufen.length > 0 && (
            <div className="font-mono">🧠 {daten.stufen.map((s) => `${s.effort} ${s.kosten.toFixed(2)} $`).join(" · ")}</div>
          )}
          {/* F14: je Claude-Konto (7 Tage) — nur, wenn mehr als Konto 1 gemeldet hat */}
          {(daten.konten || []).some((k) => k.konto !== "konto1") && (
            <div className="flex flex-wrap items-center gap-1" data-sitzung-konten>
              {daten.konten.map((k) => (
                <span key={k.konto} className="inline-flex items-center gap-1">
                  <KontoAbzeichen
                    konto={(konten || []).find((x) => x.id === k.konto) || { id: k.konto, name: k.konto, farbe: "grau" }}
                  />
                  <span className="font-mono">{k.kosten.toFixed(2)} $</span>
                </span>
              ))}
            </div>
          )}
          {daten.quellen.length > 1 && (
            <div className="font-mono">{daten.quellen.map((q) => `${q.quelle} ${q.kosten.toFixed(2)} $`).join(" · ")}</div>
          )}
          <div>
            {t("{0} Sitzung(en) heute", daten.heute.sitzungen)}
            {daten.zuletzt ? ` · ${t("zuletzt gemeldet {0}", daten.zuletzt.slice(11, 16))}` : ""}
          </div>
          <div className="text-slate-400">
            {t("Von Claude Code gemeldet. Bei Abo-Anmeldung sind die Dollarwerte Schätzungen; das echte 5-Stunden- bzw. Wochenkontingent lässt sich damit nicht abfragen.")}
          </div>
        </div>
      )}
    </div>
  );
}
