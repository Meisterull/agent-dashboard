import { useEffect, useRef, useState } from "react";
import { t } from "../sprache";
import { getConnections, getLeitstand, setLeitstand } from "../api";

// Leitstand (Issue #80 B): EINE SSH-Maschine, auf der eine echte
// Claude-Code-Sitzung als Orchestrator im Chat antwortet. Gespeichert wird
// über einen eigenen Knopf (die Maschine wird dabei per SSH geprüft), nicht
// mit dem Speichern der übrigen Einstellungen. Felder uncontrolled (GBoard).
export default function LeitstandEinstellung() {
  const [stand, setStand] = useState(null);
  const [maschinen, setMaschinen] = useState([]);
  const [ergebnis, setErgebnis] = useState(null);
  const [busy, setBusy] = useState(false);
  const maschineRef = useRef(null);
  const ordnerRef = useRef(null);
  const portRef = useRef(null);
  const postRef = useRef(null);

  const laden = () => getLeitstand().then(setStand).catch(() => setStand({ an: false, port: 9099, post: true }));
  useEffect(() => {
    laden();
    getConnections()
      .then((d) => setMaschinen(d.connections.filter((c) => c.typ !== "token")))
      .catch(() => setMaschinen([]));
  }, []);

  const speichern = async (aus = false) => {
    setBusy(true);
    setErgebnis(null);
    try {
      const d = await setLeitstand({
        maschine: aus ? "" : maschineRef.current.value,
        workdir: ordnerRef.current.value.trim(),
        port: parseInt(portRef.current.value, 10) || 9099,
        post: postRef.current.checked,
      });
      setErgebnis({ ok: true, ...d });
      await laden();
    } catch (e) {
      setErgebnis({ fehler: String(e.message || e) });
    } finally {
      setBusy(false);
    }
  };

  if (!stand) return null;
  const feld = "rounded border border-slate-300 px-2 py-1.5 dark:border-slate-600 dark:bg-slate-800";
  return (
    <div data-leitstand-einstellung>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">{t("Leitstand")}</span>
      <p className="mb-2 text-xs text-slate-400">
        {t("Im Chat antwortet dann eine echte Claude-Code-Sitzung auf dieser Maschine — als Orchestrator, mit denselben Werkzeugen und Skills wie jede Sitzung dort. Lesen und Dashboard-Werkzeuge sind frei; Schreiben und Befehle fragt sie im Chat an.")}
      </p>
      <div className="grid grid-cols-2 gap-2">
        <select ref={maschineRef} defaultValue={stand.maschine} key={`m-${stand.maschine}`} className={`${feld} col-span-2 sm:col-span-1`}>
          <option value="">{t("— keine (Leitstand aus) —")}</option>
          {maschinen.map((m) => (
            <option key={m.name} value={m.name}>
              {m.name}
            </option>
          ))}
        </select>
        <input ref={ordnerRef} defaultValue={stand.workdir} key={`w-${stand.workdir}`} placeholder={t("Arbeitsverzeichnis, z. B. /home/dev/leitstand")} className={`${feld} col-span-2 font-mono text-xs sm:col-span-1`} />
        <label className="flex items-center gap-2 text-xs text-slate-500">
          {t("Port auf der Maschine")}
          <input ref={portRef} defaultValue={String(stand.port || 9099)} inputMode="numeric" className={`${feld} w-20`} />
        </label>
        <label className="flex items-center gap-2 text-xs text-slate-500">
          <input ref={postRef} type="checkbox" defaultChecked={stand.post !== false} />
          {t("neue Post von selbst zustellen")}
        </label>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <button type="button" onClick={() => speichern(false)} disabled={busy} className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white disabled:opacity-40" data-leitstand-speichern>
          {busy ? t("prüft…") : t("prüfen und übernehmen")}
        </button>
        {stand.an && (
          <button type="button" onClick={() => speichern(true)} disabled={busy} className="rounded border border-slate-300 px-3 py-1.5 dark:border-slate-600">
            {t("Leitstand ausschalten")}
          </button>
        )}
        <span className="text-slate-500" data-leitstand-stand>
          {stand.an
            ? stand.kanal
              ? t("an: {0} · Kanal bereit", stand.maschine)
              : t("an: {0} · Kanal entsteht (bis 20 s)", stand.maschine)
            : t("aus")}
        </span>
      </div>
      {ergebnis?.fehler && <p className="mt-1 text-xs text-red-600 dark:text-red-400" data-leitstand-fehler>{ergebnis.fehler}</p>}
      {ergebnis?.ok && ergebnis.geprueft && (
        <p className="mt-1 text-xs text-green-600" data-leitstand-ok>
          ✓ {t("{0} gefunden, Claude Code {1}", ergebnis.geprueft.ordner, ergebnis.geprueft.version || "?")}
        </p>
      )}
    </div>
  );
}
