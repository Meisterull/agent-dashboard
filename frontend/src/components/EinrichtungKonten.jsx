import { useEffect, useState } from "react";
import { getEinrichtungKonten, richteKontoEin } from "../api";
import KontoAbzeichen from "./KontoAbzeichen";
import { t } from "../sprache";

// Schritt „Konten" im Einrichtungs-Assistenten (F14): je weiteres Claude-Konto
// der Stand auf der Maschine — Ordner, Links auf ~/.claude (Gedächtnis,
// Skills, Plugins, Einstellungen geteilt), dashboard-MCP, angemeldet — und ein
// Knopf, der alles außer der Anmeldung erledigt. Angemeldet wird im Terminal
// (`claude auth login` mit dem Verzeichnis des Kontos); danach „prüfen".
const knopf =
  "rounded border border-slate-300 px-2.5 py-1.5 text-xs hover:bg-slate-100 disabled:opacity-40 dark:border-slate-600 dark:hover:bg-slate-800";

function Punkt({ ok, children, offen }) {
  return (
    <span className={`mr-2 inline-block text-xs ${ok ? "text-green-600" : offen ? "text-slate-400" : "text-amber-600"}`}>
      {ok ? "✓" : offen ? "·" : "✗"} {children}
    </span>
  );
}

export default function EinrichtungKonten({ name, onOk }) {
  const [stand, setStand] = useState(null);
  const [busy, setBusy] = useState(null);
  const [fehler, setFehler] = useState(null);
  const [ergebnis, setErgebnis] = useState({});

  const laden = async () => {
    setBusy("laden");
    setFehler(null);
    try {
      const d = await getEinrichtungKonten(name);
      setStand(d);
      // freiwilliger Schritt: Haken, wenn jedes weitere Konto bereit ist
      onOk(d.konten.every((k) => k.bereit));
    } catch (e) {
      setFehler(String(e.message || e));
    } finally {
      setBusy(null);
    }
  };
  useEffect(() => {
    laden();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name]);

  const einrichten = async (id) => {
    setBusy(id);
    setFehler(null);
    try {
      const d = await richteKontoEin(name, id);
      setErgebnis((e) => ({ ...e, [id]: d }));
      await laden();
    } catch (e) {
      setFehler(String(e.message || e));
    } finally {
      setBusy(null);
    }
  };

  const anmelden = (id) =>
    window.dispatchEvent(new CustomEvent("terminal:oeffnen", { detail: { name, sid: `k:${id}` } }));

  return (
    <div className="space-y-3" data-einrichtung-konten>
      <p className="text-xs text-slate-500 dark:text-slate-400">
        {t("Freiwillig: weitere Claude-Konten auf dieser Maschine. Jedes bekommt ein eigenes Verzeichnis mit eigener Anmeldung; Gedächtnis, Skills, Plugins und Einstellungen werden mit ~/.claude geteilt (verlinkt). Welche Konten es gibt, steht unter Einstellungen → Claude-Konten.")}
      </p>
      {stand && stand.konten.length === 0 && (
        <p className="text-xs text-slate-500">{t("Es gibt nur Konto 1 — nichts einzurichten.")}</p>
      )}
      {stand?.konten.map((k) => {
        const e = ergebnis[k.konto.id];
        return (
          <div key={k.konto.id} data-konto-stand={k.konto.id} className="rounded border border-slate-200 p-2 dark:border-slate-700">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <KontoAbzeichen konto={k.konto} />
              <span className="font-mono text-xs text-slate-500">{k.konto.verzeichnis}</span>
              {k.bereit && <span className="text-xs text-green-600">{t("bereit")}</span>}
            </div>
            <div>
              <Punkt ok={k.ordner}>{t("Ordner")}</Punkt>
              <Punkt ok={k.ordner && k.links_fehlen.length === 0} offen={!k.ordner}>
                {t("Links auf ~/.claude")}
              </Punkt>
              <Punkt ok={k.mcp} offen={!k.ordner}>
                {t("Dashboard-MCP")}
              </Punkt>
              <Punkt ok={k.login === true} offen={!k.ordner}>
                {k.login === true && k.abo ? t("angemeldet ({0})", k.abo) : t("angemeldet")}
              </Punkt>
            </div>
            {k.eigene.length > 0 && (
              <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">
                {t("Nicht verlinkt, weil dort schon etwas Eigenes liegt (bleibt unangetastet): {0}", k.eigene.join(", "))}
              </p>
            )}
            {e?.neu_verlinkt?.length > 0 && (
              <p className="mt-1 text-xs text-slate-500">{t("neu verlinkt: {0}", e.neu_verlinkt.join(", "))}</p>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              {!(k.ordner && k.links_fehlen.length === 0 && k.mcp) && (
                <button type="button" onClick={() => einrichten(k.konto.id)} disabled={!!busy} className={knopf} data-konto-einrichten={k.konto.id}>
                  {busy === k.konto.id ? "…" : t("einrichten")}
                </button>
              )}
              {k.ordner && k.login !== true && (
                <button type="button" onClick={() => anmelden(k.konto.id)} className={knopf} data-konto-anmelden={k.konto.id}>
                  {t("im Terminal anmelden")}
                </button>
              )}
            </div>
            {k.ordner && k.login !== true && (
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {t("Öffnet ein Terminal mit „claude auth login“ für dieses Konto. Mit dem richtigen Anthropic-Konto anmelden, dann hier „prüfen“.")}
              </p>
            )}
          </div>
        );
      })}
      <div className="flex items-center gap-2">
        <button type="button" onClick={laden} disabled={!!busy} className={knopf} data-konten-pruefen>
          {busy === "laden" ? "…" : t("prüfen")}
        </button>
        {fehler && <span className="text-xs text-red-600 dark:text-red-400">{fehler}</span>}
      </div>
    </div>
  );
}
