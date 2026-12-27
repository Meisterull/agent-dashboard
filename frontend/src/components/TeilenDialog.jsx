import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { getProjekte, uploadEingang, uploadFiles } from "../api";
import { lsGet, lsSet } from "../speicher";
import { t } from "../sprache";
import { alsPfade, einfuegen, geteiltLesen, geteiltWeg } from "../teilen";

// Teilen aus anderen Apps (27.12.2026): Android-Teilen-Menü → Dashboard
// (installierte PWA). Erst hier wird entschieden, wohin: Projekt-Terminal
// (das zuletzt gewählte ist vorbelegt) oder Chat. Dateien landen im Eingang
// der Maschine, ihr Pfad — bzw. der geteilte Text — wird ins Terminal
// EINGEFÜGT, nicht gesendet: was damit geschehen soll, schreibt der Mensch.
const ZULETZT = "ui.teilenZiel";

export default function TeilenDialog() {
  const [id] = useState(() => new URLSearchParams(window.location.search).get("teilen"));
  const [daten, setDaten] = useState(null); // {text, dateien}
  const [ziele, setZiele] = useState([]); // [{verbindung, projekt}]
  const [wahl, setWahl] = useState(lsGet(ZULETZT) || "");
  const [laeuft, setLaeuft] = useState(null);
  const [fehler, setFehler] = useState(null);

  useEffect(() => {
    if (!id) return;
    // Adresse aufräumen, damit Neuladen nicht erneut fragt
    const p = new URLSearchParams(window.location.search);
    p.delete("teilen");
    window.history.replaceState({}, "", window.location.pathname + (p.toString() ? `?${p}` : ""));
    geteiltLesen(id).then((d) => setDaten(d || { text: "", dateien: [], weg: true })).catch(() => setDaten({ text: "", dateien: [], weg: true }));
    getProjekte()
      .then((d) => {
        const liste = Object.entries(d.projekte || {}).flatMap(([v, ps]) =>
          ps.map((x) => ({ verbindung: v, projekt: x.name })),
        );
        setZiele(liste);
        setWahl((w) => (liste.some((z) => `${z.verbindung}/${z.projekt}` === w) ? w : liste[0] ? `${liste[0].verbindung}/${liste[0].projekt}` : "chat"));
      })
      .catch(() => setWahl("chat"));
  }, [id]);

  if (!id || !daten) return null;
  const zu = () => {
    geteiltWeg(id).catch(() => {});
    setDaten(null);
  };

  const los = async () => {
    setFehler(null);
    lsSet(ZULETZT, wahl);
    try {
      if (wahl === "wissen") {
        // Wissensspeicher (27.12.2026): Text als neuer Eintrag zum Bearbeiten
        window.dispatchEvent(new CustomEvent("wissen:neu", { detail: { text: daten.text } }));
        zu();
        return;
      }
      if (wahl === "chat") {
        let pfade = [];
        if (daten.dateien.length) {
          setLaeuft(t("lädt {0} Datei(en) …", daten.dateien.length));
          const tag = new Date().toISOString().slice(0, 10);
          const r = await uploadFiles("ws", `uploads/chat/${tag}`, daten.dateien);
          if (r.fehler.length && !r.saved.length) throw new Error(r.fehler[0].fehler);
          pfade = r.saved.map((s) => (typeof s === "string" ? s : s.path));
        }
        const entwurf = [daten.text, pfade.length ? `Anhänge: ${pfade.join(", ")}` : ""].filter(Boolean).join("\n\n");
        await geteiltWeg(id);
        window.location.replace(`/?tab=chat&entwurf=${encodeURIComponent(entwurf)}`);
        return;
      }
      const z = ziele.find((x) => `${x.verbindung}/${x.projekt}` === wahl);
      if (!z) return;
      let text = daten.text;
      if (daten.dateien.length) {
        setLaeuft(t("lädt {0} Datei(en) auf {1} …", daten.dateien.length, z.verbindung));
        const { pfade, fehler: f } = await uploadEingang(z.verbindung, daten.dateien);
        if (f?.length && !pfade.length) throw new Error(f[0].fehler);
        text = [alsPfade(pfade), text].filter(Boolean).join(" ");
      }
      const sid = `p:${z.projekt}`;
      window.dispatchEvent(new CustomEvent("terminal:oeffnen", { detail: { name: z.verbindung, sid } }));
      if (text) einfuegen(z.verbindung, sid, text);
      zu();
    } catch (e) {
      setLaeuft(null);
      setFehler(String(e?.message || e));
    }
  };

  const anzahl = daten.dateien.length;
  return createPortal(
    <div data-teilen-dialog className="fixed inset-0 z-50 flex items-end justify-center bg-black/30 md:items-center">
      <div className="w-full rounded-t-xl bg-white p-4 shadow-xl md:max-w-md md:rounded-xl dark:bg-slate-800">
        <div className="mb-2 font-semibold text-slate-800 dark:text-slate-100">{t("Geteilt — wohin damit?")}</div>
        {daten.weg ? (
          <p className="mb-3 text-sm text-amber-600">{t("Das Geteilte ist nicht mehr da — bitte noch einmal teilen.")}</p>
        ) : (
          <p className="mb-3 truncate text-xs text-slate-500" data-teilen-inhalt>
            {anzahl ? t("{0} Datei(en): {1}", anzahl, daten.dateien.map((d) => d.name).join(", ")) : ""}
            {anzahl && daten.text ? " · " : ""}
            {daten.text}
          </p>
        )}
        <select
          value={wahl}
          onChange={(e) => setWahl(e.target.value)}
          data-teilen-ziel
          className="mb-1 w-full rounded border border-slate-300 px-2 py-2 text-sm dark:border-slate-600 dark:bg-slate-900"
        >
          {ziele.map((z) => (
            <option key={`${z.verbindung}/${z.projekt}`} value={`${z.verbindung}/${z.projekt}`}>
              {z.projekt} — {z.verbindung}
            </option>
          ))}
          <option value="chat">{t("In den Chat")}</option>
          {!daten.dateien.length && <option value="wissen">{t("Ins Wissen (neuer Eintrag)")}</option>}
        </select>
        <p className="mb-3 text-xs text-slate-400">
          {wahl === "wissen"
            ? t("Öffnet einen neuen Wissens-Eintrag mit dem Text — du ergänzt Titel und speicherst.")
            : wahl === "chat"
            ? t("Landet als Entwurf im Chat-Eingabefeld.")
            : t("Dateien gehen in den Eingang der Maschine; der Pfad wird ins Terminal eingefügt, nicht gesendet.")}
        </p>
        {laeuft && <p className="mb-2 animate-pulse text-xs text-sky-600">{laeuft}</p>}
        {fehler && <p className="mb-2 text-xs text-red-600">{t("Fehlgeschlagen: {0}", fehler)}</p>}
        <div className="flex justify-end gap-2">
          <button onClick={zu} className="rounded px-3 py-1.5 text-sm text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-700">
            {t("Abbrechen")}
          </button>
          <button
            onClick={los}
            disabled={!!laeuft || daten.weg}
            data-teilen-los
            className="rounded bg-sky-600 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-40"
          >
            {t("Übernehmen")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
