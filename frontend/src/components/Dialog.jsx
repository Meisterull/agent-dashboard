import { useEffect, useRef, useState } from "react";
import Modal from "./Modal";
import { t } from "../sprache";

// Zentrale Nachfrage-Dialoge als Ersatz für window.confirm/prompt/alert:
// die blockieren den Tab, sehen auf dem Handy fremd aus und werden von
// manchen Browsern (installierte PWA) komplett unterdrückt — dann fielen
// „Session beenden", das Not-Aus oder das Schließen einer Rückfrage
// ersatzlos aus. Dasselbe Muster wie der FileDialog im Datei-Panel,
// hier einmal für alle Panels.
//
// Nutzung: await bestaetigen({…}) → true/false
//          await nachfragen({…})  → String ("" erlaubt bei allowEmpty) oder null (Abbruch)
//          await melden({…})      → nur zur Kenntnis, Promise fürs Warten
//          await waehlen({…})     → `wert` der gewählten Option oder null (Abbruch)
// Der DialogHost ist genau einmal in App.jsx gemountet — als LETZTES Kind,
// damit er über Settings/Editor (gleiches z-50) liegt. Solange er (noch)
// nicht da ist, fallen die Funktionen auf die window-Dialoge zurück:
// besser ein fremd aussehender Dialog als gar keiner.

let zeigeDialog = null; // vom DialogHost registriert
let dialogNr = 0; // je Dialog ein eigener Schlüssel (s. key unten)

// `haken: { label, initial }` hängt EINE Zusatzwahl an die Bestätigung (z. B.
// „auch Nachrichten wecken", Issue #65). Dann löst das Promise bei OK mit
// { haken: true|false } auf (wahr-wertig), bei Abbruch weiter mit false.
export function bestaetigen({ title, text, ok = t("OK"), danger = false, haken = null }) {
  if (!zeigeDialog) {
    const ja = window.confirm(text);
    return Promise.resolve(ja && haken ? { haken: !!haken.initial } : ja);
  }
  return zeigeDialog({ kind: "confirm", title, text, ok, danger, haken });
}

export function nachfragen({
  title,
  text,
  label,
  initial = "",
  ok = t("OK"),
  danger = false,
  allowEmpty = false,
}) {
  if (!zeigeDialog)
    return Promise.resolve(window.prompt(text || label, initial));
  return zeigeDialog({ kind: "prompt", title, text, label, initial, ok, danger, allowEmpty });
}

// Mehrere Wege zur Wahl (#84: Ordner existiert schon → zusammenführen /
// umbenennen / überspringen). `optionen: [{wert, label, text?, danger?}]`;
// liefert den `wert` der gewählten Option, null bei Abbruch.
export function waehlen({ title, text, optionen }) {
  if (!zeigeDialog) {
    const nr = window.prompt(
      `${text}\n\n${optionen.map((o, i) => `${i + 1}: ${o.label}`).join("\n")}`,
      "1",
    );
    const o = optionen[Number(nr) - 1];
    return Promise.resolve(o ? o.wert : null);
  }
  return zeigeDialog({ kind: "wahl", title, text, optionen });
}

export function melden({ title, text }) {
  if (!zeigeDialog) {
    window.alert(text);
    return Promise.resolve();
  }
  return zeigeDialog({ kind: "alert", title, text });
}

export function DialogHost() {
  // Warteschlange statt „letzter gewinnt": zwei gleichzeitige Anfragen
  // würden sonst ein nie aufgelöstes Promise hinterlassen — der Aufrufer
  // hinge dann für immer im await.
  const [schlange, setSchlange] = useState([]);
  const inputRef = useRef(null);
  const hakenRef = useRef(null);

  useEffect(() => {
    zeigeDialog = (opts) =>
      new Promise((resolve) => setSchlange((q) => [...q, { ...opts, resolve, nr: ++dialogNr }]));
    return () => {
      zeigeDialog = null;
    };
  }, []);

  const dlg = schlange[0];
  if (!dlg) return null;

  const fertig = (wert) => {
    dlg.resolve(wert);
    setSchlange((q) => q.slice(1));
  };
  // Abbruch (Backdrop, Escape, ✕): confirm → false, prompt → null
  const abbrechen = () =>
    fertig(dlg.kind === "confirm" ? false : dlg.kind === "prompt" || dlg.kind === "wahl" ? null : undefined);

  const submit = (e) => {
    e.preventDefault();
    if (dlg.kind === "wahl") return; // Enter wählt nichts — nur ein Knopf
    if (dlg.kind === "prompt") {
      const wert = (inputRef.current?.value || "").trim();
      if (!wert && !dlg.allowEmpty) return;
      fertig(wert);
    } else {
      fertig(
        dlg.kind !== "confirm"
          ? undefined
          : dlg.haken
            ? { haken: !!hakenRef.current?.checked }
            : true,
      );
    }
  };

  return (
    // key je Dialog (27.12.2026): zwei Nachfragen direkt hintereinander
    // teilten sonst dasselbe ungesteuerte Eingabefeld — die zweite begann
    // mit dem Text der ersten.
    <Modal key={dlg.nr} title={dlg.title} onClose={abbrechen}>
      <form onSubmit={submit} className="space-y-3 text-sm">
        {dlg.text && (
          <p className="whitespace-pre-line text-slate-600 dark:text-slate-300">
            {dlg.text}
          </p>
        )}
        {dlg.kind === "prompt" && (
          <label className="block">
            {dlg.label && (
              <span className="mb-1 block text-slate-600 dark:text-slate-300">
                {dlg.label}
              </span>
            )}
            <input
              ref={inputRef}
              autoFocus
              defaultValue={dlg.initial || ""}
              className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm dark:border-slate-600 dark:bg-slate-800"
            />
          </label>
        )}
        {dlg.kind === "confirm" && dlg.haken && (
          <label className="flex items-start gap-2 text-slate-600 dark:text-slate-300">
            <input
              ref={hakenRef}
              type="checkbox"
              defaultChecked={!!dlg.haken.initial}
              className="mt-0.5"
            />
            <span>{dlg.haken.label}</span>
          </label>
        )}
        {dlg.kind === "wahl" && (
          <div className="space-y-2" data-dialog-wahl>
            {dlg.optionen.map((o) => (
              <button
                key={o.wert}
                type="button"
                data-wahl={o.wert}
                onClick={() => fertig(o.wert)}
                className={`block w-full rounded border px-3 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800 ${
                  o.danger ? "border-red-300 dark:border-red-700" : "border-slate-300 dark:border-slate-600"
                }`}
              >
                <span className={`block font-medium ${o.danger ? "text-red-700 dark:text-red-400" : ""}`}>{o.label}</span>
                {o.text && <span className="block text-xs text-slate-500 dark:text-slate-400">{o.text}</span>}
              </button>
            ))}
          </div>
        )}
        <div className="flex justify-end gap-2">
          {dlg.kind !== "alert" && (
            <button
              type="button"
              onClick={abbrechen}
              className="rounded border border-slate-300 px-3 py-1 text-slate-600 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800"
            >
              {t("Abbrechen")}
            </button>
          )}
          {dlg.kind !== "wahl" && <button
            type="submit"
            className={`rounded px-3 py-1 font-medium text-white ${
              dlg.danger ? "bg-red-600 hover:bg-red-700" : "bg-blue-600 hover:bg-blue-700"
            }`}
          >
            {dlg.ok || t("OK")}
          </button>}
        </div>
      </form>
    </Modal>
  );
}
