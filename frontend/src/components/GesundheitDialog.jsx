import { useEffect, useState } from "react";
import { claudeUpdate, frischeSitzung, getGesundheit, getKonten } from "../api";
import { bestaetigen } from "./Dialog";
import Modal from "./Modal";
import { t } from "../sprache";

// Agenten-Übersicht „Gesundheit" (Issue #77): je Maschine Claude-Code-
// Version, Anmeldung, MCP-Kanal, wer das Postfach liest, letzte Aktivität und
// offene Post — jede Angabe mit Ampel. Bisher erfuhr man das nur per SSH von
// Hand, und eine Maschine ohne Automatik und Wache sammelte wochenlang Post.
//
// Issue #82: dazu die Claude-Sitzungen der Maschine (letzte 24 h) mit Kontext,
// Alter, Kompaktierungen und Subagenten — und der Knopf „Frische Sitzung“,
// der auf der Maschine den Stand sichern lässt und /clear tippt (#81).
//
// Die Maschinen werden nur beim Öffnen und auf Knopfdruck gefragt (kein
// Dauer-Poll); der Postfach-Teil kommt immer frisch vom Server. Am Handy
// steht je Agent eine Karte, am PC dieselben Angaben nebeneinander.

const FARBE = {
  gruen: "bg-green-500",
  gelb: "bg-amber-400",
  rot: "bg-red-500",
  grau: "bg-slate-300 dark:bg-slate-600",
};
const SCHLIMM = { rot: 3, gelb: 2, gruen: 1, grau: 0 };

function dauer(min) {
  if (min == null) return "—";
  if (min >= 2880) return t("{0} Tage", Math.floor(min / 1440));
  if (min >= 120) return t("{0} h", Math.floor(min / 60));
  return t("{0} min", min);
}

function tokens(n) {
  return n == null ? "—" : `${Math.round(n / 1000)}k`;
}

function alter(h) {
  return h >= 48 ? t("{0} Tage", Math.floor(h / 24)) : h >= 1 ? t("{0} h", Math.floor(h)) : t("{0} min", Math.round(h * 60));
}

function sitzungText(z) {
  const s = z.fern?.sitzungen;
  if (z.typ !== "ssh" || !z.fern?.erreichbar) return "—";
  if (!s) return t("noch nicht geprüft");
  if (s.fehler) return s.fehler;
  if (!s.liste?.length) return t("keine in den letzten 24 h");
  const g = s.liste[0];
  return [t("Kontext {0}", tokens(g.kontext)), alter(g.alter_h),
    s.liste.length > 1 ? t("{0} Sitzungen", s.liste.length) : ""].filter(Boolean).join(" · ");
}

// Die acht Spalten: [Schlüssel, Titel, Text der Zeile]
// Weitere Claude-Konten (F14) einer Maschine in einer Zeile: „Konto 2 ✓"
// bzw. was fehlt. Kommt aus derselben Fern-Prüfung, nichts extra.
function kontenText(f, namen) {
  return Object.entries(f.konten || {})
    .map(([id, k]) =>
      `${namen[id] || id} ${!k.eingerichtet ? `✗ ${t("nicht eingerichtet")}` : k.angemeldet ? "✓" : `✗ ${t("nicht angemeldet")}`}`,
    )
    .join(" · ");
}

function spalten(z, kontoNamen = {}) {
  const f = z.fern || {};
  const ssh = z.typ === "ssh";
  const post = z.post;
  const arten = Object.entries(post.arten).map(([art, n]) => `${n}× ${art}`).join(", ");
  const inArbeit = post.in_arbeit
    .map((a) => `${a.von === "watcher" ? t("Watcher") : t("Sitzung")} · ${dauer(a.minuten)}${a.wartet_auf_antwort ? ` (${t("wartet auf Antwort")})` : ""}`)
    .join(", ");
  return [
    ["erreichbar", t("Erreichbar"),
      !ssh ? (z.typ === "token" ? t("Token-Maschine — meldet sich selbst") : t("nur ein Postfach"))
        : !z.fern ? t("noch nicht geprüft")
        : f.erreichbar ? t("ja") : f.fehler || t("nein")],
    ["claude", "Claude Code",
      !ssh || !f.erreichbar ? "—"
        : !f.claude?.pfad ? t("nicht gefunden")
        : f.claude.version || t("Version unbekannt")],
    ["angemeldet", t("Angemeldet"),
      [!ssh || !f.erreichbar ? "—"
        : !f.auth ? t("unbekannt")
        : f.auth.angemeldet
          ? [f.auth.abo || f.auth.art, f.auth.gilt_bis ? t("bis {0}", f.auth.gilt_bis.slice(0, 10)) : ""].filter(Boolean).join(" · ") || t("ja")
          : t("nein"),
      ssh && f.erreichbar ? kontenText(f, kontoNamen) : ""].filter(Boolean).join(" — ")],
    ["mcp", t("MCP-Kanal"),
      z.typ === "token" ? (z.mcp_port ? t("Token-Kanal bereit") : t("kein Kanal"))
        : !ssh || !f.erreichbar ? "—"
        : f.tunnel === "zu" ? t("Tunnel steht nicht")
        : [f.tunnel === "ok" ? t("Tunnel steht") : t("Tunnel unbekannt"),
           f.mcp_registriert === false ? t("in Claude Code nicht registriert") : ""].filter(Boolean).join(" · ")],
    ["liest", t("Liest das Postfach"),
      { automatik: t("Automatik"), sitzung: t("Sitzung"), niemand: t("niemand") }[z.liest.wer]],
    ["aktivitaet", t("Letzte Aktivität"),
      z.liest.aktiv_min == null ? t("nie") : t("vor {0}", dauer(z.liest.aktiv_min))],
    ["post", t("Offene Post"),
      [post.offen ? `${arten} · ${t("älteste seit {0}", dauer(post.aeltestes_min))}` : t("keine"),
       inArbeit ? `${t("in Arbeit")}: ${inArbeit}` : ""].filter(Boolean).join(" — ")],
    ["sitzung", t("Claude-Sitzung"), sitzungText(z)],
  ];
}

export default function GesundheitDialog({ onClose, onAgent }) {
  const [daten, setDaten] = useState(null);
  const [prueft, setPrueft] = useState(false);
  const [fehler, setFehler] = useState("");
  const [update, setUpdate] = useState(null); // {agent, laeuft} | {agent, ok, ausgabe}
  const [frisch, setFrisch] = useState(null); // {sitzung, laeuft} | {sitzung, ok, grund}
  const [kontoNamen, setKontoNamen] = useState({}); // F14: konto2 → „Konto 2"
  useEffect(() => {
    getKonten()
      .then((d) => setKontoNamen(Object.fromEntries(d.konten.map((k) => [k.id, k.name]))))
      .catch(() => {});
  }, []);

  const laden = (frisch) => {
    if (frisch) setPrueft(true);
    return getGesundheit(frisch)
      .then((d) => {
        setDaten(d);
        setFehler("");
      })
      .catch((e) => setFehler(String(e.message || e)))
      .finally(() => frisch && setPrueft(false));
  };
  useEffect(() => {
    // erst der gemerkte Stand (sofort da), dann einmal die Maschinen fragen
    laden(false).then(() => laden(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const aktualisieren = async (name) => {
    if (
      !(await bestaetigen({
        title: t("Claude Code aktualisieren"),
        text: t("Auf {0} jetzt „claude update“ ausführen?", name),
        ok: t("Aktualisieren"),
      }))
    )
      return;
    setUpdate({ agent: name, laeuft: true });
    try {
      setUpdate({ agent: name, ...(await claudeUpdate(name)) });
    } catch (e) {
      setUpdate({ agent: name, ok: false, ausgabe: String(e.message || e) });
    }
    laden(false);
  };

  const frischAnstossen = async (name, s) => {
    if (
      !(await bestaetigen({
        title: t("Frische Sitzung"),
        text: t("Sitzung {0} auf {1} (Kontext {2}) leeren? Sobald sie frei ist, sichert sie ihren Stand per thread_note, dann folgt /clear.", s.id.slice(0, 8), name, tokens(s.kontext)),
        ok: t("Frische Sitzung"),
      }))
    )
      return;
    setFrisch({ sitzung: s.id, laeuft: true });
    try {
      setFrisch({ sitzung: s.id, ...(await frischeSitzung(name, s.id)) });
    } catch (e) {
      setFrisch({ sitzung: s.id, ok: false, grund: String(e.message || e) });
    }
  };

  return (
    <Modal title={`🩺 ${t("Gesundheit der Maschinen")}`} onClose={onClose} wide>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <span className="min-w-0 flex-1">
          {prueft ? t("fragt die Maschinen …") : t("Die Maschinen werden nur beim Öffnen und auf Knopfdruck gefragt.")}
        </span>
        <button
          onClick={() => laden(true)}
          disabled={prueft}
          className="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40 dark:border-slate-600"
        >
          {prueft ? "…" : t("jetzt prüfen")}
        </button>
      </div>
      {fehler && <p className="mb-2 text-sm text-red-600 dark:text-red-400">{fehler}</p>}
      {!daten ? (
        <p className="text-sm text-slate-400">{t("lädt…")}</p>
      ) : (
        <div className="space-y-2" data-gesundheit>
          {daten.agents.map((z) => {
            const sp = spalten(z, kontoNamen);
            const schlimmste = Object.values(z.ampel).sort((a, b) => SCHLIMM[b] - SCHLIMM[a])[0];
            const veraltet = z.ampel.claude === "gelb";
            return (
              <div key={z.agent} data-agent={z.agent} className="rounded border border-slate-200 p-2 dark:border-slate-700">
                <div className="mb-1 flex flex-wrap items-center gap-2">
                  <span className={`inline-block h-3 w-3 shrink-0 rounded-full ${FARBE[schlimmste]}`} data-ampel={schlimmste} />
                  <button
                    onClick={() => {
                      onAgent?.(z.agent);
                      onClose();
                    }}
                    title={t("Postfach dieses Agenten öffnen")}
                    className="font-mono text-sm font-semibold text-slate-700 underline-offset-2 hover:underline dark:text-slate-200"
                  >
                    {z.agent}
                  </button>
                  {z.fern?.geprueft && (
                    <span className="text-[11px] text-slate-400">{t("geprüft {0}", z.fern.geprueft.slice(11, 16))}</span>
                  )}
                  {z.typ === "ssh" && z.fern?.erreichbar && z.fern?.claude?.pfad && (
                    <button
                      onClick={() => aktualisieren(z.agent)}
                      disabled={update?.agent === z.agent && update.laeuft}
                      className={`ml-auto rounded border px-2 py-0.5 text-xs disabled:opacity-40 ${
                        veraltet ? "border-amber-500 text-amber-700 dark:text-amber-300" : "border-slate-300 text-slate-500 dark:border-slate-600"
                      }`}
                    >
                      {update?.agent === z.agent && update.laeuft ? "…" : t("Claude Code aktualisieren")}
                    </button>
                  )}
                </div>
                {/* Handy: eine Zeile je Angabe. PC: dieselben Angaben nebeneinander. */}
                <div className="grid gap-x-3 gap-y-1 text-xs md:grid-cols-8">
                  {sp.map(([key, titel, text]) => (
                    <div key={key} data-spalte={key} className="flex min-w-0 items-start gap-1.5 md:block">
                      <span className="flex shrink-0 items-center gap-1 md:mb-0.5">
                        <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${FARBE[z.ampel[key]]}`} data-ampel={z.ampel[key]} />
                        <span className="w-28 shrink-0 text-slate-400 md:w-auto">{titel}</span>
                      </span>
                      <span className="min-w-0 break-words text-slate-700 dark:text-slate-200">{text}</span>
                    </div>
                  ))}
                </div>
                {z.fern?.sitzungen?.liste?.length > 0 && (
                  <details className="mt-1 text-xs" data-sitzungen>
                    <summary className="cursor-pointer select-none text-slate-500 dark:text-slate-400">
                      {t("Claude-Sitzungen der letzten 24 h ({0})", z.fern.sitzungen.liste.length)}
                    </summary>
                    <div className="mt-1 space-y-1">
                      {z.fern.sitzungen.liste.map((s) => (
                        <div key={s.id} data-sitzung={s.id} className="flex flex-wrap items-center gap-x-2 gap-y-0.5 rounded bg-slate-50 px-1.5 py-1 dark:bg-slate-800/60">
                          <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${FARBE[s.ampel || "grau"]}`} data-ampel={s.ampel} />
                          <span className="font-mono">{s.id.slice(0, 8)}</span>
                          <span className="min-w-0 truncate text-slate-500" title={s.projekt || ""}>{(s.projekt || "").split("/").filter(Boolean).pop() || "—"}</span>
                          <span>{t("Kontext {0}", tokens(s.kontext))}</span>
                          <span>{t("seit {0}", alter(s.alter_h))}</span>
                          <span>{t("{0} Kompaktierungen", s.kompaktierungen || 0)}</span>
                          <span>{t("{0} Subagenten", s.subagenten || 0)}</span>
                          {s.modell && <span className="text-slate-400">{s.modell}</span>}
                          <span className="text-slate-400">{s.frei ? t("frei") : t("arbeitet")}</span>
                          <button
                            onClick={() => frischAnstossen(z.agent, s)}
                            disabled={frisch?.sitzung === s.id && frisch.laeuft}
                            className={`ml-auto rounded border px-2 py-0.5 disabled:opacity-40 ${
                              s.ampel === "rot" ? "border-red-400 text-red-700 dark:text-red-300" : "border-slate-300 text-slate-500 dark:border-slate-600"
                            }`}
                          >
                            {frisch?.sitzung === s.id && frisch.laeuft ? "…" : t("Frische Sitzung")}
                          </button>
                          {frisch?.sitzung === s.id && !frisch.laeuft && (
                            <span data-frisch-ergebnis className={`w-full ${frisch.ok ? "text-green-700 dark:text-green-400" : "text-red-600 dark:text-red-400"}`}>
                              {frisch.grund}
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  </details>
                )}
                {update?.agent === z.agent && !update.laeuft && (
                  <pre className={`mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded p-1.5 text-[11px] ${
                    update.ok ? "bg-slate-100 dark:bg-slate-800" : "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-300"
                  }`}>
                    {update.ausgabe || (update.ok ? t("fertig") : t("fehlgeschlagen"))}
                  </pre>
                )}
              </div>
            );
          })}
          <p className="text-xs text-slate-400">
            {daten.hinweis?.an
              ? t("Hinweis „niemand liest“ ist an: offene Post und seit {0} h liest niemand → eine Meldung je Agent und Tag.", daten.hinweis.stunden)
              : t("Hinweis „niemand liest“ ist aus — einschaltbar unter Einstellungen → Benachrichtigungen.")}
          </p>
          {daten.sitzung_ampel && (
            <p className="text-xs text-slate-400">
              {t("Sitzungs-Ampel: gelb ab {0} Kontext oder {1} h, rot ab {2} oder {3} h — einstellbar unter Einstellungen → Benachrichtigungen.",
                tokens(daten.sitzung_ampel.gelb_kontext), daten.sitzung_ampel.gelb_h,
                tokens(daten.sitzung_ampel.rot_kontext), daten.sitzung_ampel.rot_h)}
            </p>
          )}
        </div>
      )}
    </Modal>
  );
}
