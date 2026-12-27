import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  getKonten, getWissen, getWissenEintrag, wissenAendern, wissenBestaetigen, wissenEinstellung,
  wissenLoeschen, wissenNeu, wissenVorschlaege, wissenVorschlaegeErledigen, wissenVorschlaegeStart,
} from "../api";
import { bestaetigen } from "./Dialog";
import { t } from "../sprache";

// Wissensspeicher (27.12.2026, per /ausfragen abgenommen): dauerhafte Fakten
// und Entscheidungen über alle Projekte. Ein großer Dialog wie das Lagebild —
// geöffnet über ☰ („dashboard:zeige“ "wissen"), ?zeige=wissen[&eintrag=id]
// (Push aus der Sammelstelle) und „wissen:neu“ {text} (Teilen-Ziel).
// Gäste sehen nur Einträge ihrer Projekte und nur lesend (Server filtert).

const FILTER = [["", "Alle"], ["global", "Global"], ["veraltet", "Veraltet"]];

function Bereich({ b }) {
  return (
    <span className={`rounded px-1 text-[10px] font-semibold ${b === "firma"
      ? "bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-200"
      : "bg-violet-100 text-violet-800 dark:bg-violet-900/50 dark:text-violet-200"}`}>
      {b === "firma" ? t("Firma") : t("Privat")}
    </span>
  );
}

const projektName = (k) => (k ? k.split("/").slice(1).join("/") : "");

function Editor({ eintrag, projekte, gast, onFertig, onAbbruch }) {
  const neu = !eintrag.id;
  const [e, setE] = useState(() => ({
    titel: eintrag.titel || "", text: eintrag.text || "", art: eintrag.art || "fakt",
    projekt: eintrag.projekt || "", bereich: eintrag.bereich || "privat",
    schlagworte: (eintrag.schlagworte || []).join(", "),
  }));
  const [fehler, setFehler] = useState(null);
  const setze = (k) => (ev) => setE((x) => ({ ...x, [k]: ev.target.value }));
  const speichern = async () => {
    setFehler(null);
    const daten = { ...e, schlagworte: e.schlagworte, bereich: e.projekt ? undefined : e.bereich };
    try {
      onFertig(neu ? await wissenNeu(daten) : await wissenAendern(eintrag.id, daten));
    } catch (x) {
      setFehler(String(x.message || x));
    }
  };
  const feld = "w-full rounded border border-slate-300 px-2 py-1.5 text-sm dark:border-slate-600 dark:bg-slate-900";
  return (
    <div data-wissen-editor className="space-y-2 p-3 text-sm">
      <input data-wissen-titel value={e.titel} onChange={setze("titel")} readOnly={gast}
        placeholder={t("Titel — so, wie man danach suchen würde")} className={`${feld} font-medium`} />
      <textarea data-wissen-text value={e.text} onChange={setze("text")} readOnly={gast} rows={6}
        placeholder={t("1–5 Sätze, verständlich ohne Zusammenhang. Keine Passwörter — schreib, WO sie liegen.")}
        className={feld} />
      {!gast && (
        <div className="grid grid-cols-2 gap-2">
          <select data-wissen-art value={e.art} onChange={setze("art")} className={feld}>
            <option value="fakt">{t("📌 Fakt")}</option>
            <option value="entscheidung">{t("⚖ Entscheidung")}</option>
          </select>
          <select data-wissen-projekt value={e.projekt} onChange={setze("projekt")} className={feld}>
            <option value="">{t("Global (alle Projekte)")}</option>
            {projekte.map((p) => (
              <option key={p.schluessel} value={p.schluessel}>{p.name} — {p.verbindung}</option>
            ))}
          </select>
          {!e.projekt && (
            <select data-wissen-bereich value={e.bereich} onChange={setze("bereich")} className={feld}>
              <option value="privat">{t("Privat")}</option>
              <option value="firma">{t("Firma")}</option>
            </select>
          )}
          <input value={e.schlagworte} onChange={setze("schlagworte")} placeholder={t("Schlagworte, mit Komma")}
            className={`${feld} ${e.projekt ? "col-span-2" : ""}`} />
        </div>
      )}
      {!neu && (
        <p className="text-xs text-slate-400">
          {t("Von {0} · erstellt {1} · bestätigt {2}", eintrag.quelle || "?", (eintrag.erstellt || "").slice(0, 10),
            (eintrag.bestaetigt || "").slice(0, 10))}
          {eintrag.veraltet && <span className="ml-1 text-amber-600">⚠ {t("lange nicht bestätigt")}</span>}
        </p>
      )}
      {fehler && <p data-wissen-fehler className="text-xs text-red-600">{fehler}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        {!neu && !gast && (
          <>
            <button data-wissen-loeschen onClick={async () => {
              if (await bestaetigen({ title: t("Eintrag löschen"), text: t("„{0}“ löschen?", eintrag.titel), danger: true, ok: t("Löschen") })) {
                await wissenLoeschen(eintrag.id).catch(() => {});
                onFertig(null);
              }
            }} className="mr-auto rounded px-2 py-1 text-red-600 hover:bg-red-50 dark:hover:bg-red-950">{t("Löschen")}</button>
            <button data-wissen-bestaetigen onClick={async () => onFertig(await wissenBestaetigen(eintrag.id))}
              title={t("Stimmt noch — Datum „bestätigt“ auf heute")}
              className="rounded border border-slate-300 px-2 py-1 dark:border-slate-600">✓ {t("Stimmt noch")}</button>
          </>
        )}
        <button onClick={onAbbruch} className="rounded px-3 py-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-700">
          {gast ? t("Zurück") : t("Abbrechen")}
        </button>
        {!gast && (
          <button data-wissen-speichern onClick={speichern} className="rounded bg-sky-600 px-3 py-1 font-semibold text-white">
            {t("Speichern")}
          </button>
        )}
      </div>
    </div>
  );
}

function Einstellungen({ daten, onNeu }) {
  const [konten, setKonten] = useState([]);
  const [vs, setVs] = useState(null);
  const [wahl, setWahl] = useState({});
  const [fehler, setFehler] = useState(null);
  const einst = daten.einstellung || { bereiche: {}, konten: {}, unterwegs: true };
  useEffect(() => { getKonten().then((d) => setKonten(d.konten || [])).catch(() => {}); }, []);
  const laden = useCallback(() => wissenVorschlaege().then(setVs).catch((e) => setFehler(String(e.message || e))), []);
  useEffect(() => { laden(); }, [laden]);
  useEffect(() => {
    if (!vs?.status?.laeuft) return undefined;
    const h = setTimeout(laden, 5000);
    return () => clearTimeout(h);
  }, [vs, laden]);
  const setze = async (e) => {
    setFehler(null);
    try {
      await wissenEinstellung(e);
      onNeu();
    } catch (x) {
      setFehler(String(x.message || x));
    }
  };
  const st = vs?.status || {};
  const offen = vs?.vorschlaege || [];
  const gewaehlt = offen.filter((v) => wahl[v.id]).map((v) => v.id);
  const feld = "rounded border border-slate-300 px-1.5 py-1 text-xs dark:border-slate-600 dark:bg-slate-900";
  return (
    <div data-wissen-einstellung className="space-y-4 p-3 text-sm">
      {fehler && <p className="text-xs text-red-600">{fehler}</p>}
      <section>
        <h3 className="mb-1 font-semibold">{t("Firma oder Privat je Projekt")}</h3>
        <p className="mb-2 text-xs text-slate-500">{t("Ein Firmen-Projekt sieht nur Firmenwissen, ein privates nur privates — nie über Kreuz.")}</p>
        <div className="grid gap-1">
          {(daten.projekte || []).map((p) => (
            <label key={p.schluessel} className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate">{p.name} <span className="text-xs text-slate-400">{p.verbindung}</span></span>
              <select data-wissen-bereich-von={p.schluessel} value={p.bereich} className={feld}
                onChange={(ev) => setze({ bereiche: { ...einst.bereiche, [p.schluessel]: ev.target.value } })}>
                <option value="privat">{t("Privat")}</option>
                <option value="firma">{t("Firma")}</option>
              </select>
            </label>
          ))}
        </div>
      </section>
      <section>
        <h3 className="mb-1 font-semibold">{t("Unterwegs (Claude-App)")}</h3>
        <label className="mb-2 flex items-center gap-2">
          <input type="checkbox" data-wissen-unterwegs checked={einst.unterwegs} onChange={(ev) => setze({ unterwegs: ev.target.checked })} />
          {t("Wissen nachts ins Lagebild-Doc des Kontos schreiben; „Merk dir: …“ im Doc wird ein Eintrag")}
        </label>
        {["privat", "firma"].map((b) => (
          <label key={b} className="mb-1 flex items-center gap-2">
            <span className="w-20"><Bereich b={b} /></span>
            <select value={einst.konten[b] || ""} className={feld}
              onChange={(ev) => setze({ konten: { ...einst.konten, [b]: ev.target.value || undefined } })}>
              <option value="">{t("Konto nach Name")}</option>
              {konten.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
            </select>
          </label>
        ))}
        <p className="text-xs text-slate-400">
          {daten.spiegel?.fehler
            ? t("Spiegel ~/wissen: {0}", daten.spiegel.fehler)
            : daten.spiegel?.zeit ? t("Spiegel ~/wissen auf {0}: {1}", daten.maschine, daten.spiegel.zeit.replace("T", " ")) : ""}
        </p>
      </section>
      <section data-wissen-vorschlaege>
        <h3 className="mb-1 font-semibold">{t("Vorschläge aus den Claude-Gedächtnissen")}</h3>
        <p className="mb-2 text-xs text-slate-500">
          {t("Liest einmal die Gedächtnisse aller Projekte und schlägt vor, was über das Projekt hinaus gilt. Firmen-Gedächtnisse laufen über das Firmenkonto, private über Privat. Nichts wird ungefragt übernommen.")}
        </p>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <button data-wissen-vorschlaege-start disabled={st.laeuft}
            onClick={async () => { setFehler(null); try { await wissenVorschlaegeStart(); laden(); } catch (x) { setFehler(String(x.message || x)); } }}
            className="rounded border border-slate-300 px-2 py-1 text-xs disabled:opacity-40 dark:border-slate-600">
            {st.laeuft ? t("läuft: {0} ({1}/{2})", st.schritt || "", st.fertig || 0, st.gesamt || 0) : t("Vorschläge holen")}
          </button>
          {st.ende && !st.laeuft && (
            <span className="text-xs text-slate-400">
              {t("zuletzt {0}, {1} Fehler, {2} $", st.ende.replace("T", " "), (st.fehler || []).length, (st.kosten || 0).toFixed(2))}
            </span>
          )}
        </div>
        {offen.length > 0 && (
          <>
            <div className="mb-1 flex items-center gap-2 text-xs">
              <button onClick={() => setWahl(Object.fromEntries(offen.map((v) => [v.id, true])))} className="text-sky-600 hover:underline">{t("alle wählen")}</button>
              <button onClick={() => setWahl({})} className="text-sky-600 hover:underline">{t("keine")}</button>
              <span className="flex-1" />
              <button data-wissen-uebernehmen disabled={!gewaehlt.length}
                onClick={async () => { await wissenVorschlaegeErledigen(gewaehlt, []); setWahl({}); laden(); onNeu(); }}
                className="rounded bg-sky-600 px-2 py-1 font-semibold text-white disabled:opacity-40">{t("{0} übernehmen", gewaehlt.length)}</button>
              <button data-wissen-verwerfen disabled={!gewaehlt.length}
                onClick={async () => { await wissenVorschlaegeErledigen([], gewaehlt); setWahl({}); laden(); }}
                className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40 dark:border-slate-600">{t("verwerfen")}</button>
            </div>
            {offen.map((v) => (
              <label key={v.id} data-wissen-vorschlag={v.id} className="mb-1 flex items-start gap-2 rounded border border-slate-200 px-2 py-1 dark:border-slate-700">
                <input type="checkbox" checked={!!wahl[v.id]} onChange={(ev) => setWahl((w) => ({ ...w, [v.id]: ev.target.checked }))} className="mt-1" />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-1 font-medium">{v.titel} <Bereich b={v.bereich} />
                    <span className="text-xs font-normal text-slate-400">{v.projekt ? projektName(v.projekt) : t("global")} · {v.herkunft}</span></span>
                  <span className="block text-xs text-slate-500">{v.text}</span>
                </span>
              </label>
            ))}
          </>
        )}
      </section>
    </div>
  );
}

export default function Wissen() {
  const start = new URLSearchParams(window.location.search);
  const [auf, setAuf] = useState(() => start.get("zeige") === "wissen");
  const [daten, setDaten] = useState(null);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("");
  const [projekt, setProjekt] = useState("");
  const [offen, setOffen] = useState(() => (start.get("zeige") === "wissen" && start.get("eintrag") ? { lade: start.get("eintrag") } : null));
  const [ansicht, setAnsicht] = useState("liste");
  const [fehler, setFehler] = useState(null);
  const takt = useRef(null);

  useEffect(() => {
    const zeige = (e) => {
      if (e.detail === "wissen") setAuf(true);
    };
    const neu = (e) => {
      setAuf(true);
      setAnsicht("liste");
      setOffen({ text: e.detail?.text || "", titel: e.detail?.titel || "" });
    };
    const eintrag = (e) => {
      setAuf(true);
      setAnsicht("liste");
      if (e.detail) setOffen({ lade: e.detail });
    };
    window.addEventListener("dashboard:zeige", zeige);
    window.addEventListener("wissen:neu", neu);
    window.addEventListener("wissen:eintrag", eintrag);
    return () => {
      window.removeEventListener("wissen:eintrag", eintrag);
      window.removeEventListener("dashboard:zeige", zeige);
      window.removeEventListener("wissen:neu", neu);
    };
  }, []);
  const laden = useCallback(() => {
    getWissen({ q, filter, projekt }).then((d) => { setDaten(d); setFehler(null); }).catch((e) => setFehler(String(e.message || e)));
  }, [q, filter, projekt]);
  useEffect(() => {
    if (!auf) return undefined;
    clearTimeout(takt.current);
    takt.current = setTimeout(laden, q ? 250 : 0);
    return () => clearTimeout(takt.current);
  }, [auf, laden, q]);
  useEffect(() => {
    if (offen?.lade) getWissenEintrag(offen.lade).then(setOffen).catch(() => setOffen(null));
  }, [offen]);
  useEffect(() => {
    if (!auf || offen) return undefined;
    const esc = (e) => e.key === "Escape" && zu();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  });
  if (!auf) return null;

  function zu() {
    setAuf(false);
    setOffen(null);
    const p = new URLSearchParams(window.location.search);
    if (p.get("zeige") === "wissen") {
      p.delete("zeige");
      p.delete("eintrag");
      window.history.replaceState({}, "", window.location.pathname + (p.toString() ? `?${p}` : ""));
    }
  }
  const gast = !!daten?.gast;
  const eintraege = daten?.eintraege || [];
  return createPortal(
    <div data-wissen className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 md:items-start md:pt-10"
      onPointerDown={(e) => e.target === e.currentTarget && !offen && zu()}>
      <div className="flex h-[92dvh] w-full flex-col rounded-t-xl bg-white shadow-xl md:h-[85dvh] md:max-w-2xl md:rounded-xl dark:bg-slate-800">
        <div className="flex items-center gap-2 border-b px-3 py-2 dark:border-slate-700">
          <span className="font-semibold text-slate-800 dark:text-slate-100">🧠 {t("Wissen")}</span>
          {daten && !gast && <span className="text-xs text-slate-400">{t("{0} Einträge", daten.gesamt ?? eintraege.length)}</span>}
          <span className="flex-1" />
          {!gast && ansicht === "liste" && !offen && (
            <button data-wissen-neu onClick={() => setOffen({})} className="rounded bg-sky-600 px-2 py-1 text-sm font-semibold text-white">＋ {t("Neu")}</button>
          )}
          {!gast && !offen && (
            <button data-wissen-zahnrad onClick={() => setAnsicht((a) => (a === "liste" ? "einstellung" : "liste"))}
              title={t("Einstellungen")} className={`rounded px-2 py-1 ${ansicht === "einstellung" ? "bg-slate-200 dark:bg-slate-700" : "hover:bg-slate-100 dark:hover:bg-slate-700"}`}>⚙</button>
          )}
          <button onClick={zu} title={t("Schließen")} className="rounded px-2 py-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-700">✕</button>
        </div>
        {fehler && <p className="px-3 py-1 text-xs text-red-600">{fehler}</p>}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
          {offen && !offen.lade ? (
            <Editor key={offen.id || "neu"} eintrag={offen} projekte={daten?.projekte || []} gast={gast}
              onAbbruch={() => setOffen(null)}
              onFertig={() => { setOffen(null); laden(); }} />
          ) : ansicht === "einstellung" && daten ? (
            <Einstellungen daten={daten} onNeu={laden} />
          ) : (
            <>
              <div className="sticky top-0 z-10 space-y-2 border-b bg-white p-2 dark:border-slate-700 dark:bg-slate-800">
                <input data-wissen-suche value={q} onChange={(e) => setQ(e.target.value)} type="search"
                  placeholder={t("Suchen — in eigenen Worten")} className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm dark:border-slate-600 dark:bg-slate-900" />
                <div className="flex flex-wrap items-center gap-1 text-xs">
                  {FILTER.map(([w, l]) => (
                    <button key={w} data-wissen-filter={w || "alle"}
                      onClick={() => { setFilter(w === "veraltet" ? "veraltet" : ""); setProjekt(w === "global" ? "global" : ""); }}
                      className={`rounded-full border px-2 py-0.5 ${(w === "veraltet" ? filter === "veraltet" : w === "global" ? projekt === "global" : !filter && !projekt)
                        ? "border-sky-500 bg-sky-50 text-sky-700 dark:bg-sky-950 dark:text-sky-300" : "border-slate-300 dark:border-slate-600"}`}>{t(l)}</button>
                  ))}
                  <select data-wissen-projektfilter value={projekt && projekt !== "global" ? projekt : ""} onChange={(e) => setProjekt(e.target.value)}
                    className="min-w-0 max-w-[45%] rounded border border-slate-300 px-1 py-0.5 dark:border-slate-600 dark:bg-slate-900">
                    <option value="">{t("Projekt …")}</option>
                    {(daten?.projekte || []).map((p) => <option key={p.schluessel} value={p.schluessel}>{p.name}</option>)}
                  </select>
                </div>
              </div>
              {daten && !eintraege.length && (
                <p className="px-3 py-8 text-center text-sm text-slate-400">
                  {q ? t("Nichts gefunden.") : gast ? t("Zu deinen Projekten gibt es noch kein Wissen.") : t("Noch leer. Agenten legen hier ab, was sie herausfinden — oder ⚙ → Vorschläge aus den Gedächtnissen.")}
                </p>
              )}
              {eintraege.map((e) => (
                <button key={e.id} data-wissen-eintrag={e.id} onClick={() => setOffen(e)}
                  className="block w-full border-b px-3 py-2 text-left hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-700">
                  <span className="flex flex-wrap items-center gap-1 text-sm">
                    <span>{e.art === "entscheidung" ? "⚖" : "📌"}</span>
                    <span className="font-medium text-slate-800 dark:text-slate-100">{e.titel}</span>
                    {e.veraltet && <span title={t("lange nicht bestätigt")} className="text-amber-600">⚠</span>}
                    {e.widerspricht && <span title={t("widerspricht einem anderen Eintrag")} className="text-rose-600">↔</span>}
                  </span>
                  <span className="line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{e.text}</span>
                  <span className="mt-0.5 flex items-center gap-1 text-[11px] text-slate-400">
                    <Bereich b={e.bereich} />
                    <span>{e.projekt ? projektName(e.projekt) : t("global")}</span>
                    <span>· {e.quelle}</span>
                  </span>
                </button>
              ))}
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
