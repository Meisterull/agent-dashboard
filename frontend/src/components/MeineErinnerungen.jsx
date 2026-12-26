import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getMenschErinnerungen, loescheErinnerung, menschErinnerungAktion } from "../api";
import { bestaetigen, melden, nachfragen } from "./Dialog";
import Modal from "./Modal";
import { t } from "../sprache";
import { BANNER_LISTE, useBannerKlappe } from "../bannerKlappe";

// Erinnerungen an den MENSCHEN (Issue #70). Bisher konnte ein Agent nur sich
// selbst erinnern — was er dem Menschen sagen wollte, lag als Task in seiner
// eigenen Inbox und blieb dort wochenlang ungesehen. Hier landet beides:
//   * was ein Agent mit remind(fuer="mensch") hinterlegt hat, und
//   * eigene Erinnerungen eines Agenten, bei dem zum Termin niemand war.
// Fälliges steht im Banner, bis der Mensch „erledigt" sagt oder verschiebt;
// die Liste „Meine Erinnerungen" zeigt außerdem Kommendes und Erledigtes.

const wann = (iso) => (iso || "").slice(0, 16).replace("T", " ");

// Verschieben per Auswahl statt Datumsfeld (Handy): feste Ziele, der eigene
// Termin ist die Ausnahme.
const ZIELE = [
  ["spaeter", "in 1 Stunde"],
  ["morgen", "morgen 8 Uhr"],
  ["montag", "nächsten Montag 8 Uhr"],
  ["wann", "eigener Termin …"],
];

function text(e) {
  return e.niemand
    ? t("{0} wollte sich erinnern — dort liest gerade niemand: {1}", e.agent, e.text)
    : e.text;
}

function Verschieben({ onWahl }) {
  return (
    <select
      value=""
      onChange={(ev) => ev.target.value && onWahl(ev.target.value)}
      title={t("verschieben")}
      className="rounded border border-slate-300 bg-white px-1.5 py-1 text-xs text-slate-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200"
    >
      <option value="">{t("verschieben …")}</option>
      {ZIELE.map(([wert, name]) => (
        <option key={wert} value={wert}>
          {t(name)}
        </option>
      ))}
    </select>
  );
}

function Liste({ onClose, onAenderung }) {
  const [daten, setDaten] = useState(null);
  const [erledigte, setErledigte] = useState(false);

  const laden = () =>
    getMenschErinnerungen(erledigte)
      .then(setDaten)
      .catch((e) => melden({ title: t("Fehler"), text: String(e.message || e) }));
  useEffect(() => {
    laden();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [erledigte]);

  const danach = () => {
    laden();
    onAenderung?.();
  };
  const fehler = (e) => melden({ title: t("Fehler"), text: String(e.message || e) });
  const aktion = async (e, was) => {
    let when;
    if (was === "wann") {
      when = await nachfragen({
        title: t("Erinnerung verschieben"),
        label: t("Neuer Termin (JJJJ-MM-TT oder JJJJ-MM-TTThh:mm)"),
        initial: wann(e.mensch_wieder || e.faellig).replace(" ", "T"),
      });
      if (!when) return;
    }
    menschErinnerungAktion(e.agent, e.id, was, when).then(danach).catch(fehler);
  };
  const loeschen = async (e) => {
    if (await bestaetigen({ title: t("Erinnerung löschen"), text: e.text, ok: t("Löschen"), danger: true }))
      loescheErinnerung(e.agent, e.id).then(danach).catch(fehler);
  };

  const alle = daten?.erinnerungen || [];
  const gruppen = [
    ["faellig", t("Fällig")],
    ["kommend", t("Kommend")],
    ["erledigt", t("Erledigt")],
  ];
  const inGruppe = (g) =>
    alle.filter((e) =>
      g === "kommend" ? e.zustand === "offen" || e.zustand === "spaeter" : e.zustand === g,
    );
  const stumm = daten?.push?.ohne || [];

  return (
    <Modal title={`⏰ ${t("Meine Erinnerungen")}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        {daten && alle.length === 0 && (
          <p className="text-slate-400">{t("Keine Erinnerungen für dich.")}</p>
        )}
        {gruppen.map(([g, titel]) => {
          const liste = inGruppe(g);
          if (liste.length === 0) return null;
          return (
            <div key={g}>
              <div className="mb-1 text-xs font-semibold text-slate-500 dark:text-slate-400">
                {titel} ({liste.length})
              </div>
              <div className="space-y-1.5">
                {liste.map((e) => (
                  <div
                    key={`${e.agent}/${e.id}`}
                    className={`rounded border p-2 ${
                      g === "faellig"
                        ? "border-amber-300 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/40"
                        : "border-slate-200 dark:border-slate-700"
                    }`}
                  >
                    <div className="flex flex-wrap items-baseline gap-x-2 text-xs text-slate-500 dark:text-slate-400">
                      <span className="font-semibold text-slate-700 dark:text-slate-200">
                        {e.von && e.von !== e.agent ? `${e.von} → ${e.agent}` : e.agent}
                      </span>
                      <span className="font-mono">
                        {e.zustand === "spaeter"
                          ? t("verschoben auf {0}", wann(e.mensch_wieder))
                          : e.zustand === "erledigt"
                            ? t("erledigt {0}", wann(e.mensch_erledigt))
                            : wann(e.faellig)}
                      </span>
                      {e.niemand && (
                        <span className="rounded bg-slate-200 px-1 text-[10px] dark:bg-slate-700">
                          {t("dort ist niemand")}
                        </span>
                      )}
                    </div>
                    <div className="mt-1 whitespace-pre-wrap break-words">{e.text}</div>
                    {g !== "erledigt" && (
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <button
                          onClick={() => aktion(e, "erledigt")}
                          className="rounded bg-green-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-green-700"
                        >
                          ✓ {t("Erledigt")}
                        </button>
                        <Verschieben onWahl={(was) => aktion(e, was)} />
                        {e.zustand === "offen" && (
                          <button
                            onClick={() => loeschen(e)}
                            className="ml-auto rounded px-2 py-1 text-xs text-slate-400 hover:text-red-600"
                          >
                            {t("Löschen")}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
        <label className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <input type="checkbox" checked={erledigte} onChange={(e) => setErledigte(e.target.checked)} />
          {t("auch Erledigte zeigen (30 Tage)")}
        </label>
        <p className="text-xs text-slate-400">
          {daten?.push?.an === false
            ? t("Push für Erinnerungen ist aus — sie erscheinen nur hier und im Banner.")
            : stumm.length
              ? t("Kein Push für: {0}.", stumm.join(", "))
              : t("Fälliges kommt als Push aufs Handy.")}{" "}
          {t("Einstellen unter Einstellungen → Benachrichtigungen.")}
        </p>
      </div>
    </Modal>
  );
}

// Eingeklappt keine eigene Zeile mehr (26.12.2026): am Handy kosteten
// Rückfrage- und Erinnerungszeile zusammen ~80 px über dem Terminal. Dann
// steht nur ein Abzeichen „⏰ n“ in der Kopfleiste; ein Tipp klappt auf.
// Banner und Abzeichen teilen sich diesen kleinen Stand.
let stand = { anzahl: 0, zu: true, umschalten: () => {} };
const hoerer = new Set();
function setzeStand(neu) {
  if (Object.keys(neu).every((k) => stand[k] === neu[k])) return;
  stand = { ...stand, ...neu };
  hoerer.forEach((f) => f());
}
const abonnieren = (f) => {
  hoerer.add(f);
  return () => hoerer.delete(f);
};

export function ErinnerungenAbzeichen() {
  const s = useSyncExternalStore(abonnieren, () => stand);
  if (!s.anzahl) return null;
  return (
    <button
      onClick={s.umschalten}
      aria-expanded={!s.zu}
      data-erinnerungen-umschalten
      title={s.zu ? t("Erinnerungen aufklappen") : t("Erinnerungen einklappen")}
      className={`rounded border px-2 py-1 font-semibold ${
        s.zu
          ? "border-amber-400 bg-amber-100 text-amber-800 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-300"
          : "border-amber-500 bg-amber-500 text-white dark:border-amber-600 dark:bg-amber-600"
      }`}
    >
      ⏰ {s.anzahl}
    </button>
  );
}

export default function ErinnerungenBanner({ onNew }) {
  const [faellig, setFaellig] = useState([]);
  const [zu, umschalten] = useBannerKlappe("erinnerungen");
  const [listeOffen, setListeOffen] = useState(
    () => new URLSearchParams(window.location.search).get("zeige") === "erinnerungen",
  );
  const bekannt = useRef(null);
  const onNewRef = useRef(onNew);
  onNewRef.current = onNew;

  const laden = () =>
    getMenschErinnerungen(false)
      .then((d) => {
        const liste = (d.erinnerungen || []).filter((e) => e.zustand === "faellig");
        setFaellig(liste);
        const ids = liste.map((e) => e.id);
        if (bekannt.current && ids.some((id) => !bekannt.current.includes(id))) onNewRef.current?.();
        bekannt.current = ids;
      })
      .catch(() => {});

  useEffect(() => {
    laden();
    const takt = setInterval(() => !document.hidden && laden(), 60000);
    const onLive = () => !document.hidden && laden();
    // Push-Tipp bzw. 🔔 im Agenten-Panel öffnet die Liste
    const zeige = (e) => e.detail === "erinnerungen" && setListeOffen(true);
    window.addEventListener("live:mailbox", onLive);
    document.addEventListener("visibilitychange", onLive);
    window.addEventListener("dashboard:zeige", zeige);
    return () => {
      clearInterval(takt);
      window.removeEventListener("live:mailbox", onLive);
      document.removeEventListener("visibilitychange", onLive);
      window.removeEventListener("dashboard:zeige", zeige);
    };
  }, []);

  const aktion = (e, was) =>
    menschErinnerungAktion(e.agent, e.id, was)
      .then(() => setFaellig((liste) => liste.filter((x) => x.id !== e.id)))
      .catch((err) => {
        melden({ title: t("Fehler"), text: String(err.message || err) });
        laden();
      });

  useEffect(() => {
    setzeStand({ anzahl: faellig.length, zu, umschalten });
  });
  useEffect(() => () => setzeStand({ anzahl: 0 }), []);

  const knopf = "rounded px-3 py-1 text-sm font-medium";
  return (
    <>
      {faellig.length > 0 && !zu && (
        <div
          data-erinnerungen-banner={zu ? "zu" : "auf"}
          className="shrink-0 border-b border-amber-300 bg-amber-50 px-4 py-1.5 dark:border-amber-800 dark:bg-amber-950"
        >
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-700 dark:text-amber-400">
            <button
              onClick={umschalten}
              aria-expanded={!zu}
              title={zu ? t("Erinnerungen aufklappen") : t("Erinnerungen einklappen")}
              data-erinnerungen-einklappen
              className="flex min-h-[28px] min-w-0 flex-1 items-center gap-1.5 text-left"
            >
              <span className="shrink-0">{zu ? "▸" : "▾"}</span>
              <span className="shrink-0">⏰ {t("Erinnerungen für dich ({0})", faellig.length)}</span>
              {zu && (
                <span className="min-w-0 truncate font-normal text-amber-800/80 dark:text-amber-300/80">
                  · {text(faellig[0])}
                </span>
              )}
            </button>
            <button onClick={() => setListeOffen(true)} className="shrink-0 rounded px-2 py-0.5 font-normal underline">
              {t("alle anzeigen")}
            </button>
          </div>
          {!zu && (
          <div className={`mt-1 space-y-2 pb-1 ${BANNER_LISTE}`}>
            {faellig.map((e) => (
              <div
                key={`${e.agent}/${e.id}`}
                className="rounded border border-amber-200 bg-white p-2 text-sm dark:border-amber-900 dark:bg-slate-900"
              >
                <div className="flex flex-wrap items-baseline gap-x-2 text-xs text-slate-500 dark:text-slate-400">
                  <span className="font-semibold text-slate-700 dark:text-slate-200">{e.agent}</span>
                  <span className="font-mono">{wann(e.faellig)}</span>
                </div>
                <div className="mt-1 whitespace-pre-wrap break-words text-slate-800 dark:text-slate-100">
                  {text(e)}
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button onClick={() => aktion(e, "erledigt")} className={`${knopf} bg-green-600 text-white hover:bg-green-700`}>
                    ✓ {t("Erledigt")}
                  </button>
                  <button onClick={() => aktion(e, "spaeter")} className={`${knopf} border border-slate-300 text-slate-600 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800`}>
                    {t("1 h später")}
                  </button>
                  <button onClick={() => aktion(e, "morgen")} className={`${knopf} border border-slate-300 text-slate-600 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800`}>
                    {t("Morgen erneut")}
                  </button>
                </div>
              </div>
            ))}
          </div>
          )}
        </div>
      )}
      {listeOffen && <Liste onClose={() => setListeOffen(false)} onAenderung={laden} />}
    </>
  );
}
