import { useEffect, useState } from "react";
import { t } from "../sprache";
import { getKonten, putKonten } from "../api";
import KontoAbzeichen from "./KontoAbzeichen";

// Claude-Konten (F14): Liste für ALLE Maschinen — Name, Verzeichnis unter ~,
// Farbe. Konto 1 ist Claude Codes ~/.claude und bleibt; ein Konto, das noch
// ein Agent oder Projekt nutzt, lässt sich nicht entfernen. Gespeichert wird
// über den eigenen Knopf (wie beim Leitstand). Felder uncontrolled (GBoard).
let zaehler = 0;
const zeile = (k = {}) => ({ schluessel: ++zaehler, id: k.id || "", name: k.name || "",
  verzeichnis: k.verzeichnis || "", farbe: k.farbe || "blau", benutzt_von: k.benutzt_von || [] });

export default function KontenEinstellung() {
  const [zeilen, setZeilen] = useState(null);
  const [farben, setFarben] = useState([]);
  const [busy, setBusy] = useState(false);
  const [meldung, setMeldung] = useState(null);

  const uebernehme = (d) => {
    setZeilen(d.konten.map(zeile));
    setFarben(d.farben || []);
  };
  useEffect(() => {
    getKonten().then(uebernehme).catch(() => setZeilen([]));
  }, []);

  const setze = (s, feld, wert) =>
    setZeilen((z) => z.map((r) => (r.schluessel === s ? { ...r, [feld]: wert } : r)));

  const speichern = async () => {
    setBusy(true);
    setMeldung(null);
    try {
      uebernehme(
        await putKonten(
          zeilen.map(({ id, name, verzeichnis, farbe }) => ({
            id: id || undefined,
            name: name.trim(),
            verzeichnis: verzeichnis.trim(),
            farbe,
          })),
        ),
      );
      setMeldung({ ok: true });
    } catch (e) {
      setMeldung({ fehler: String(e.message || e) });
    } finally {
      setBusy(false);
    }
  };

  if (!zeilen) return null;
  const feld = "min-w-0 rounded border border-slate-300 px-2 py-1.5 text-xs dark:border-slate-600 dark:bg-slate-800";
  return (
    <div data-konten-einstellung>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">{t("Claude-Konten")}</span>
      <p className="mb-2 text-xs text-slate-400">
        {t("Jedes Konto ist ein eigenes Verzeichnis für Claude Code (CLAUDE_CONFIG_DIR) auf jeder Maschine. Welches Konto ein Agent oder Projekt nutzt, stellst du dort ein; eingerichtet wird es je Maschine im Einrichtungs-Assistenten. Umgestellt wird nur von Hand.")}
      </p>
      <div className="space-y-1">
        {zeilen.map((z) => {
          const fest = z.id === "konto1";
          const benutzt = z.benutzt_von.length > 0;
          return (
            <div key={z.schluessel} data-konto-zeile={z.id || "neu"} className="grid grid-cols-[1fr_1fr_5rem_auto] items-center gap-1">
              <input defaultValue={z.name} onChange={(e) => setze(z.schluessel, "name", e.target.value)} placeholder={t("Name")} className={feld} />
              <input
                defaultValue={z.verzeichnis}
                onChange={(e) => setze(z.schluessel, "verzeichnis", e.target.value)}
                disabled={fest}
                placeholder="~/.claude-firma"
                title={fest ? t("Konto 1 ist Claude Codes Standard ~/.claude") : ""}
                className={`${feld} font-mono disabled:opacity-60`}
              />
              <select value={z.farbe} onChange={(e) => setze(z.schluessel, "farbe", e.target.value)} className={feld} aria-label={t("Farbe")}>
                {farben.map((f) => (
                  <option key={f} value={f}>
                    {t(f)}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => setZeilen((l) => l.filter((r) => r.schluessel !== z.schluessel))}
                disabled={fest || benutzt}
                title={
                  fest
                    ? t("Konto 1 lässt sich nicht entfernen")
                    : benutzt
                      ? t("Noch eingestellt bei: {0}", z.benutzt_von.join(", "))
                      : t("Konto entfernen")
                }
                className="rounded px-1 text-slate-400 hover:bg-red-100 hover:text-red-600 disabled:opacity-30 dark:hover:bg-red-950"
              >
                🗑
              </button>
              {benutzt && (
                <span className="col-span-4 -mt-0.5 text-[11px] text-slate-400">
                  <KontoAbzeichen konto={z} /> {t("genutzt von {0}", z.benutzt_von.join(", "))}
                </span>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          onClick={() => setZeilen((l) => [...l, zeile({ farbe: "blau" })])}
          className="rounded border border-slate-300 px-2 py-1 dark:border-slate-600"
        >
          {t("+ Konto")}
        </button>
        <button type="button" onClick={speichern} disabled={busy} className="rounded bg-blue-600 px-3 py-1 font-medium text-white disabled:opacity-40" data-konten-speichern>
          {busy ? t("speichert…") : t("Konten speichern")}
        </button>
        {meldung?.ok && <span className="text-green-600">✓ {t("gespeichert")}</span>}
        {meldung?.fehler && <span className="text-red-600 dark:text-red-400" data-konten-fehler>{meldung.fehler}</span>}
      </div>
    </div>
  );
}
