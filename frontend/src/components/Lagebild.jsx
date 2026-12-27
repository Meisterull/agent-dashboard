import { useCallback, useEffect, useRef, useState } from "react";
import Modal from "./Modal";
import {
  getLagebild, getLagebildSeite, lagebildAbhaengigkeit, lagebildLauf, lagebildUnterwegs, setLagebild,
} from "../api";
import { t } from "../sprache";

// Lagebild (20.12.2026, per /ausfragen abgenommen): je Projekt eine kurze,
// vorlesbare Seite, darüber Vorhaben (wer wartet auf wen, Engpass, das
// Wichtigste). Erzeugt nachts auf der Maschine (scripts/lagebild.py); hier
// wird eingestellt, angestoßen, bestätigt und gelesen. „Unterwegs“ = das
// Doc „Lagebild“ im gewählten claude.ai-Konto (Sprachmodus der App).

const KNOPF = "rounded border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-50 disabled:opacity-50 dark:border-slate-600 dark:hover:bg-slate-800";
const FELD = "rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs dark:border-slate-600 dark:bg-slate-800";

const datum = (iso) => (iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}. ${iso.slice(11, 16)}` : "");

function kopiere(text) {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(text);
  const ta = document.createElement("textarea");
  ta.value = text;
  document.body.appendChild(ta);
  ta.select();
  document.execCommand("copy");
  ta.remove();
  return Promise.resolve();
}

// Eine Seite zum Aufklappen: der Text kommt erst beim Öffnen von der Maschine.
function Seite({ name }) {
  const [text, setText] = useState(null);
  const [fehler, setFehler] = useState("");
  useEffect(() => {
    getLagebildSeite(name).then((d) => setText(d.text)).catch((e) => setFehler(String(e.message || e)));
  }, [name]);
  if (fehler) return <p className="text-xs text-slate-400">{fehler}</p>;
  if (text === null) return <p className="text-xs text-slate-400">{t("lädt …")}</p>;
  return (
    <div data-lagebild-seite={name} className="whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs leading-relaxed dark:bg-slate-800">
      {text}
    </div>
  );
}

function KontoWahl({ wert, konten, onChange, leer }) {
  return (
    <select value={wert || ""} onChange={(e) => onChange(e.target.value)} className={FELD}>
      <option value="">{leer}</option>
      {konten.map((k) => (
        <option key={k.id} value={k.id}>{k.name}</option>
      ))}
    </select>
  );
}

export function LagebildDialog({ onClose }) {
  const [daten, setDaten] = useState(null);
  const [entwurf, setEntwurf] = useState(null);
  const [fehler, setFehler] = useState("");
  const [meldung, setMeldung] = useState("");
  const [offen, setOffen] = useState({});
  const [arbeitet, setArbeitet] = useState(false);
  const geaendert = useRef(false);

  const laden = useCallback(() => {
    return getLagebild()
      .then((d) => {
        setDaten(d);
        if (!geaendert.current) setEntwurf(entwurfAus(d));
        setFehler("");
      })
      .catch((e) => setFehler(String(e.message || e)));
  }, []);

  useEffect(() => { laden(); }, [laden]);

  // Während ein Lauf läuft, alle 5 s nachsehen
  const laeuft = !!daten?.stand?.lauf?.laeuft;
  useEffect(() => {
    if (!laeuft) return undefined;
    const id = setInterval(laden, 5000);
    return () => clearInterval(id);
  }, [laeuft, laden]);

  const aendern = (f) => {
    geaendert.current = true;
    setEntwurf((alt) => f(structuredClone(alt)));
  };

  const tu = async (fn, ok) => {
    setArbeitet(true);
    setMeldung("");
    try {
      await fn();
      if (ok) setMeldung(ok);
      await laden();
    } catch (e) {
      setFehler(String(e.message || e));
    } finally {
      setArbeitet(false);
    }
  };

  const speichern = () => tu(async () => {
    // Ohne Stand von der Maschine kennt der Dialog die Projekte nicht —
    // dann die Projekt-Einstellungen gar nicht mitschicken (bleiben, wie sie sind).
    const { projekte, ...rest } = entwurf;
    const d = await setLagebild(daten.stand ? entwurf : rest);
    geaendert.current = false;
    setDaten(d);
    setEntwurf(entwurfAus(d));
  }, t("Gespeichert."));

  const umklappen = (k) => setOffen((o) => ({ ...o, [k]: !o[k] }));

  if (!daten || !entwurf) {
    return (
      <Modal title={t("Lagebild")} onClose={onClose} wide>
        {fehler ? <p className="text-xs text-red-600">{fehler}</p> : <p className="text-sm text-slate-400">{t("lädt …")}</p>}
      </Modal>
    );
  }

  const st = daten.stand;
  const lauf = st?.lauf;
  const konten = daten.konten || [];
  const kontoName = (id) => konten.find((k) => k.id === id)?.name || id;
  const projektNamen = (st?.projekte || []).map((p) => p.name);
  const vorschlaege = st?.vorschlaege || [];
  const bestaetigt = daten.einstellungen.abhaengigkeiten || [];
  const unterwegs = st?.unterwegs || [];

  return (
    <Modal title={t("Lagebild")} onClose={onClose} wide>
      <div className="space-y-3 text-sm" data-lagebild>
        {/* Kopf: Stand und Knöpfe */}
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <button data-lagebild-jetzt disabled={arbeitet || laeuft} className={KNOPF}
              onClick={() => tu(() => lagebildLauf(), t("Lauf gestartet — geänderte Projekte werden neu zusammengefasst."))}>
              ↻ {t("Jetzt aktualisieren")}
            </button>
            <button data-lagebild-kopieren className={KNOPF}
              onClick={() => getLagebildSeite("uebersicht").then((d) => kopiere(d.text)).then(() => setMeldung(t("Übersicht kopiert.")), (e) => setFehler(String(e.message || e)))}>
              ⧉ {t("Übersicht kopieren")}
            </button>
            {Object.entries(st?.docs || {}).filter(([, d]) => d.link).map(([k, d]) => (
              <a key={k} href={d.link} target="_blank" rel="noopener noreferrer" className={KNOPF + " text-blue-600 dark:text-blue-400"}>
                {t("Doc {0} ↗", kontoName(k))}
              </a>
            ))}
          </div>
          <p data-lagebild-status className="text-[11px] text-slate-500 dark:text-slate-400">
            {daten.stand_fehler
              ? t("Maschine nicht erreichbar: {0}", daten.stand_fehler)
              : laeuft
                ? t("Läuft seit {0}: {1}", datum(lauf.start), lauf.schritt)
                : lauf?.ende
                  ? t("Letzter Lauf {0}: {1} erneuert, {2} Fehler, {3} $", datum(lauf.ende), lauf.erneuert.length, lauf.fehler.length, Number(lauf.kosten || 0).toFixed(3))
                  : t("Noch kein Lauf.")}
          </p>
          {lauf?.fehler?.length > 0 && !laeuft && (
            <ul className="text-[11px] text-amber-700 dark:text-amber-300">
              {lauf.fehler.slice(0, 5).map((f, i) => <li key={i}>⚠ {f.wo}: {f.text}</li>)}
            </ul>
          )}
          {meldung && <p className="text-xs text-green-700 dark:text-green-400">{meldung}</p>}
          {fehler && <p className="text-xs text-red-600">{fehler}</p>}
        </div>

        {/* Von unterwegs */}
        {unterwegs.length > 0 && (
          <section data-lagebild-unterwegs className="rounded border border-amber-300 p-2 dark:border-amber-700">
            <h3 className="mb-1 text-xs font-semibold">{t("Von unterwegs ({0})", unterwegs.length)}</h3>
            {unterwegs.map((e) => (
              <div key={e.id} className="flex items-start gap-2 py-0.5 text-xs">
                <span className="shrink-0 rounded bg-slate-100 px-1 dark:bg-slate-700">{e.projekt || t("ohne Projekt")}</span>
                <span className="min-w-0 flex-1">{e.text} <span className="text-slate-400">· {datum(e.zeit)}</span></span>
                <button className={KNOPF} title={t("Erledigt — verschwindet beim nächsten Lauf von der Seite")}
                  onClick={() => tu(() => lagebildUnterwegs(e.id))}>✓</button>
              </div>
            ))}
          </section>
        )}

        {/* Abhängigkeiten */}
        {(vorschlaege.length > 0 || bestaetigt.length > 0) && (
          <section data-lagebild-abh className="space-y-1">
            <h3 className="text-xs font-semibold">{t("Abhängigkeiten")}</h3>
            {vorschlaege.map((v) => (
              <div key={`${v.von}|${v.braucht_von}|${v.was}`} data-vorschlag className="flex items-start gap-2 text-xs">
                <span className="min-w-0 flex-1 text-slate-600 dark:text-slate-300">
                  {t("{0} braucht von {1}: {2}", v.von, v.braucht_von, v.was)} <span className="text-slate-400">({t("vermutet")})</span>
                </span>
                <button className={KNOPF} disabled={arbeitet} title={t("Bestätigen")}
                  onClick={() => tu(() => lagebildAbhaengigkeit("bestaetigen", v))}>✓</button>
                <button className={KNOPF} disabled={arbeitet} title={t("Streichen — wird nicht wieder vorgeschlagen")}
                  onClick={() => tu(() => lagebildAbhaengigkeit("streichen", v))}>✕</button>
              </div>
            ))}
            {bestaetigt.map((d) => (
              <div key={d.id} data-bestaetigt className="flex items-start gap-2 text-xs">
                <span className={"min-w-0 flex-1 " + (d.status === "erledigt" ? "text-slate-400 line-through" : "")}>
                  {t("{0} braucht von {1}: {2}", d.von, d.braucht_von, d.was)}
                </span>
                <button className={KNOPF} disabled={arbeitet}
                  onClick={() => tu(() => lagebildAbhaengigkeit("status", { id: d.id, status: d.status === "erledigt" ? "offen" : "erledigt" }))}>
                  {d.status === "erledigt" ? t("wieder offen") : t("erledigt")}
                </button>
                <button className={KNOPF} disabled={arbeitet} title={t("Entfernen")}
                  onClick={() => tu(() => lagebildAbhaengigkeit("entfernen", { id: d.id }))}>🗑</button>
              </div>
            ))}
          </section>
        )}

        {/* Vorhaben */}
        <section data-lagebild-vorhaben className="space-y-1">
          <div className="flex items-center gap-2">
            <h3 className="text-xs font-semibold">{t("Vorhaben")}</h3>
            <button className={KNOPF} onClick={() => aendern((e) => {
              e.vorhaben.push({ name: t("Neues Vorhaben"), ziel: "", mitglieder: [], unterwegs: "" });
              setOffen((o) => ({ ...o, [`vb${e.vorhaben.length - 1}`]: true }));
              return e;
            })}>+ {t("Vorhaben")}</button>
          </div>
          {entwurf.vorhaben.length === 0 && (
            <p className="text-[11px] text-slate-400">{t("Ein Vorhaben fasst Projekte zusammen, die voneinander abhängen — z. B. Apps, Vertonung, YouTube und Store.")}</p>
          )}
          {entwurf.vorhaben.map((v, i) => {
            const s = (st?.vorhaben || []).find((x) => x.name === v.name);
            return (
              <div key={i} className="rounded border border-slate-200 p-2 dark:border-slate-700">
                <div className="flex flex-wrap items-center gap-2">
                  <button className="text-left text-xs font-semibold" onClick={() => umklappen(`v${i}`)}>
                    {offen[`v${i}`] ? "▾" : "▸"} {v.name}
                  </button>
                  <button className={KNOPF} onClick={() => umklappen(`vb${i}`)}>✎</button>
                  {v.unterwegs && <span className="text-[11px] text-slate-400">📱 {kontoName(v.unterwegs)}</span>}
                </div>
                {s?.kurz && <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-300">{s.kurz}</p>}
                {offen[`v${i}`] && s?.kurz && <div className="mt-1"><Seite name={s.datei} /></div>}
                {offen[`vb${i}`] && (
                  <div data-vorhaben-bearbeiten className="mt-1 space-y-1 text-xs">
                    <input value={v.name} onChange={(ev) => aendern((e) => { e.vorhaben[i].name = ev.target.value; return e; })}
                      className={FELD + " w-full"} placeholder={t("Name")} />
                    <input value={v.ziel} onChange={(ev) => aendern((e) => { e.vorhaben[i].ziel = ev.target.value; return e; })}
                      className={FELD + " w-full"} placeholder={t("Ziel (optional), z. B. Apps im Store verkaufen")} />
                    <label className="flex items-center gap-1">
                      {t("Unterwegs in:")}
                      <KontoWahl wert={v.unterwegs} konten={konten} leer={t("— nur auf dem Server")}
                        onChange={(w) => aendern((e) => { e.vorhaben[i].unterwegs = w; return e; })} />
                    </label>
                    <div className="flex flex-wrap gap-x-3 gap-y-0.5">
                      {projektNamen.map((n) => (
                        <label key={n} className="flex items-center gap-1">
                          <input type="checkbox" checked={v.mitglieder.includes(n)}
                            onChange={(ev) => aendern((e) => {
                              const m = e.vorhaben[i].mitglieder.filter((x) => x !== n);
                              e.vorhaben[i].mitglieder = ev.target.checked ? [...m, n] : m;
                              return e;
                            })} />
                          {n}
                        </label>
                      ))}
                    </div>
                    <button className={KNOPF + " text-red-600"} onClick={() => aendern((e) => { e.vorhaben.splice(i, 1); return e; })}>
                      {t("Vorhaben entfernen")}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </section>

        {/* Projekte */}
        <section data-lagebild-projekte className="space-y-1">
          <h3 className="text-xs font-semibold">{t("Projekte")}</h3>
          {(st?.projekte || []).map((p) => {
            const e = entwurf.projekte[p.name] || { unterwegs: "", sperre: "" };
            return (
              <div key={p.name} data-projekt={p.name} className="rounded border border-slate-200 p-2 dark:border-slate-700">
                <div className="flex flex-wrap items-center gap-2">
                  <button className="text-left text-xs font-semibold" onClick={() => umklappen(`p${p.name}`)}>
                    {offen[`p${p.name}`] ? "▾" : "▸"} {p.name}
                  </button>
                  <span className="text-[11px] text-slate-400">{p.zeit ? datum(p.zeit) : t("noch keine Seite")}</span>
                  {p.fehler && <span className="text-[11px] text-amber-600" title={p.fehler}>⚠</span>}
                  <span className="ml-auto flex items-center gap-1">
                    <KontoWahl wert={e.unterwegs} konten={konten} leer={t("— nur Server")}
                      onChange={(w) => aendern((x) => { x.projekte[p.name] = { ...e, unterwegs: w }; return x; })} />
                    <button className={KNOPF} disabled={arbeitet || laeuft} title={t("Nur dieses Projekt neu zusammenfassen")}
                      onClick={() => tu(() => lagebildLauf([p.name], true), t("Lauf für {0} gestartet.", p.name))}>↻</button>
                  </span>
                </div>
                {p.kurz && <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-300">{p.kurz}</p>}
                {offen[`p${p.name}`] && (
                  <div className="mt-1 space-y-1">
                    <label className="flex flex-wrap items-center gap-1 text-[11px]">
                      {t("Nie lesen (Spoiler, Dateimuster):")}
                      <input value={e.sperre} placeholder="folgen/*.yaml, loesung.md"
                        onChange={(ev) => aendern((x) => { x.projekte[p.name] = { ...e, sperre: ev.target.value }; return x; })}
                        className={FELD + " min-w-0 flex-1"} />
                    </label>
                    {p.zeit && <Seite name={p.name} />}
                  </div>
                )}
              </div>
            );
          })}
        </section>

        {/* Einstellungen */}
        <section data-lagebild-einstellungen className="space-y-1 rounded border border-slate-200 p-2 text-xs dark:border-slate-700">
          <h3 className="font-semibold">{t("Einstellungen")}</h3>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={entwurf.an} onChange={(ev) => aendern((e) => { e.an = ev.target.checked; return e; })} />
            {t("Jede Nacht aktualisieren um")}
            <input type="time" value={entwurf.uhrzeit} className={FELD}
              onChange={(ev) => aendern((e) => { e.uhrzeit = ev.target.value; return e; })} />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1">{t("Maschine:")}
              <select value={entwurf.verbindung} className={FELD} onChange={(ev) => aendern((e) => { e.verbindung = ev.target.value; return e; })}>
                {daten.verbindungen.map((v) => <option key={v} value={v}>{v}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-1">{t("Konto der Läufe:")}
              <select value={entwurf.konto} className={FELD} onChange={(ev) => aendern((e) => { e.konto = ev.target.value; return e; })}>
                {konten.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-1">{t("Modell:")}
              <select value={entwurf.modell} className={FELD} onChange={(ev) => aendern((e) => { e.modell = ev.target.value; return e; })}>
                {daten.modelle.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </label>
          </div>
          <p className="text-[11px] text-slate-400">
            {t("„Unterwegs“ je Projekt/Vorhaben schreibt es ins Doc „Lagebild“ dieses claude.ai-Kontos — dort liest die Claude-App im Sprachmodus, und was du ihr diktierst, holt der nächste Lauf ab.")}
          </p>
        </section>

        {geaendert.current && (
          <div className="sticky bottom-0 flex justify-end gap-2 bg-white py-1 dark:bg-slate-900">
            <button className={KNOPF} onClick={() => { geaendert.current = false; setEntwurf(entwurfAus(daten)); }}>{t("Verwerfen")}</button>
            <button data-lagebild-speichern disabled={arbeitet}
              className="rounded bg-blue-600 px-3 py-1 text-xs text-white hover:bg-blue-700 disabled:opacity-50"
              onClick={speichern}>{t("Speichern")}</button>
          </div>
        )}
      </div>
    </Modal>
  );
}

function entwurfAus(d) {
  const e = d.einstellungen;
  const projekte = {};
  for (const p of d.stand?.projekte || []) {
    projekte[p.name] = { unterwegs: p.unterwegs || "", sperre: (p.sperre || []).join(", ") };
  }
  return {
    an: !!e.an, verbindung: e.verbindung, uhrzeit: e.uhrzeit, konto: e.konto, modell: e.modell,
    vorhaben: (e.vorhaben || []).map((v) => ({ ...v, mitglieder: [...(v.mitglieder || [])] })),
    projekte,
  };
}

// Knopf in der TopBar; öffnet auch über ?zeige=lagebild bzw. dashboard:zeige.
export function LagebildKnopf({ nurDialog = false }) {
  const [auf, setAuf] = useState(false);
  useEffect(() => {
    const zeige = (e) => { if (e.detail === "lagebild") setAuf(true); };
    window.addEventListener("dashboard:zeige", zeige);
    return () => window.removeEventListener("dashboard:zeige", zeige);
  }, []);
  // nurDialog (27.12.2026): Kopfleiste öffnet über das ☰-Menü
  // (Ereignis dashboard:zeige "lagebild"), der Knopf selbst entfällt dort
  if (nurDialog) return auf ? <LagebildDialog onClose={() => setAuf(false)} /> : null;
  return (
    <>
      <button data-lagebild-knopf onClick={() => setAuf(true)} title={t("Lagebild — Stand aller Projekte")}
        className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 dark:border-slate-600 dark:hover:bg-slate-800">
        📋
      </button>
      {auf && <LagebildDialog onClose={() => setAuf(false)} />}
    </>
  );
}
