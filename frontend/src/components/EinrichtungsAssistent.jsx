import { useEffect, useRef, useState } from "react";
import Modal from "./Modal";
import { bestaetigen } from "./Dialog";
import { t } from "../sprache";
import EinrichtungKonten from "./EinrichtungKonten";
import {
  bestaetigeHostkey,
  createConnection,
  getAgentEinstellungen,
  getAustausch,
  getContainerSchalter,
  getEinrichtung,
  getHostkey,
  getProbe,
  installiereInboxWache,
  legeTokenMaschineAn,
  pruefeMaschine,
  richteMcpEin,
  richteVerbrauchsmeldungEin,
  saveAgentEinstellungen,
  schreibeAgentProfil,
  setAustausch,
  deleteAustausch,
  setContainerSchalter,
  setzeMcpPort,
  starteProbe,
} from "../api";

// Einrichtungs-Assistent (Issue #79): eine Maschine von leer bis
// „Testnachricht beantwortet" — ein Schritt je Bildschirm, Fortschritt oben,
// Befehle mit Kopier-Knopf. Derselbe Dialog prüft und repariert bestehende
// Maschinen: jeder Schritt ist einzeln wiederholbar und ändert nur, was nicht
// schon stimmt. Token-Maschinen (Windows, hinter NAT) haben den kurzen Weg:
// Token + Anleitung, dann die Probe.
// Eingabefelder sind uncontrolled (GBoard-Regel, s. ConnectionsModal).

const SCHRITTE_SSH = ["verbindung", "hostkey", "pruefungen", "mcp", "konten", "extras", "probe"];
const SCHRITTE_TOKEN = ["verbindung", "probe"];
const TITEL = {
  verbindung: "Verbindung",
  hostkey: "Host-Key",
  pruefungen: "Prüfungen",
  mcp: "MCP-Kanal",
  konten: "Konten",
  extras: "Extras",
  probe: "Probe",
};
const SUBAGENTEN = [
  ["frei", "alle"],
  ["bibliothek", "nur Bibliothek"],
  ["aus", "aus"],
];

const knopf =
  "rounded border border-slate-300 px-2.5 py-1.5 text-xs hover:bg-slate-100 disabled:opacity-40 dark:border-slate-600 dark:hover:bg-slate-800";
const hauptknopf =
  "rounded bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-40";
const eingabe =
  "w-full rounded border border-slate-300 px-2 py-1.5 text-sm dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100";

function Kopierbar({ text }) {
  const [kopiert, setKopiert] = useState(false);
  const kopiere = () => {
    navigator.clipboard
      ?.writeText(text)
      .then(() => {
        setKopiert(true);
        setTimeout(() => setKopiert(false), 2000);
      })
      .catch(() => {});
  };
  return (
    <div className="mt-1 flex items-start gap-1.5" data-kopierbar>
      <pre className="min-w-0 flex-1 select-all overflow-x-auto whitespace-pre-wrap break-all rounded bg-slate-100 p-1.5 font-mono text-[11px] dark:bg-slate-800">
        {text}
      </pre>
      <button type="button" onClick={kopiere} className={`${knopf} shrink-0`}>
        {kopiert ? "✓" : t("kopieren")}
      </button>
    </div>
  );
}

function Zeile({ ok, children, neutral }) {
  const farbe = neutral ? "text-slate-400" : ok ? "text-green-600" : "text-red-600 dark:text-red-400";
  return (
    <div className="flex items-start gap-2 py-0.5 text-xs" data-zeile={neutral ? "neutral" : ok ? "ok" : "fehlt"}>
      <span className={`w-4 shrink-0 text-center ${farbe}`}>{neutral ? "·" : ok ? "✓" : "✗"}</span>
      <span className="min-w-0 flex-1">{children}</span>
    </div>
  );
}

const Fehler = ({ text }) =>
  text ? (
    <p className="mt-2 rounded bg-red-100 px-2 py-1.5 text-xs text-red-700 dark:bg-red-950 dark:text-red-300" data-fehler>
      {text}
    </p>
  ) : null;

export default function EinrichtungsAssistent({ name: startName, onClose, onGeaendert }) {
  const [name, setName] = useState(startName || null);
  const [typ, setTyp] = useState("ssh");
  const [schritt, setSchritt] = useState("verbindung");
  const [daten, setDaten] = useState({}); // Ergebnis je Schritt
  const [ok, setOk] = useState({}); // Haken je Schritt
  const [busy, setBusy] = useState(null);
  const [fehler, setFehler] = useState(null);
  const [extras, setExtras] = useState({}); // Ergebnis je Extra
  const [extraStand, setExtraStand] = useState(null); // {austausch, container, subagenten}
  const formRef = useRef(null);
  const portRef = useRef(null);
  const ordnerRef = useRef(null);
  const [eigenerKey, setEigenerKey] = useState(false);

  const schritte = typ === "token" ? SCHRITTE_TOKEN : SCHRITTE_SSH;
  const nr = schritte.indexOf(schritt);
  const merke = (key, wert, istOk) => {
    setDaten((d) => ({ ...d, [key]: wert }));
    if (istOk !== undefined) setOk((o) => ({ ...o, [key]: !!istOk }));
  };

  // Aufruf mit Belegt-Anzeige und Klartext-Fehler
  const fuehre = async (key, aufruf) => {
    setBusy(key);
    setFehler(null);
    try {
      return await aufruf();
    } catch (e) {
      setFehler(String(e.message || e));
      return null;
    } finally {
      setBusy(null);
    }
  };

  const ladeUeberblick = async (n) => {
    const d = await fuehre("verbindung", () => getEinrichtung(n));
    if (!d) return;
    setTyp(d.verbindung.typ === "token" ? "token" : "ssh");
    merke("verbindung", { ...d.verbindung, anleitung: d.anleitung }, d.verbindung.ok);
    if (d.letzter_befund) merke("pruefungen", { befund: d.letzter_befund, hinweise: d.hinweise, gemerkt: true });
    if (d.probe && d.probe.zustand !== "keine") merke("probe", d.probe, d.probe.zustand === "beantwortet");
  };
  useEffect(() => {
    if (startName) ladeUeberblick(startName);
  }, [startName]);

  // --- Schritt 1 -----------------------------------------------------------
  const legeAn = async (e) => {
    e.preventDefault();
    const f = new FormData(formRef.current);
    const n = String(f.get("name") || "").trim();
    if (typ === "token") {
      const d = await fuehre("verbindung", () => legeTokenMaschineAn(n));
      if (!d) return;
      setName(n);
      merke("verbindung", { name: n, typ: "token", neu: true, anleitung: d }, true);
    } else {
      const d = await fuehre("verbindung", () =>
        createConnection({
          name: n,
          host: String(f.get("host") || "").trim(),
          port: parseInt(f.get("port"), 10) || 22,
          user: String(f.get("user") || "").trim(),
          private_key: (eigenerKey && String(f.get("key") || "").trim()) || null,
          hostkey_bestaetigen: true,
        }),
      );
      if (!d) return;
      setName(n);
      merke("verbindung", { name: n, typ: "ssh", neu: true, quelle: "ui", mcp_port: 9000, setup_befehl: d.setup_command }, true);
    }
    onGeaendert?.();
  };

  // --- Schritt 2 -----------------------------------------------------------
  const ladeHostkey = async () => {
    const d = await fuehre("hostkey", () => getHostkey(name));
    if (d) merke("hostkey", d, d.ok);
  };
  const bestaetige = async (ersetzen) => {
    const h = daten.hostkey;
    if (
      ersetzen &&
      !(await bestaetigen({
        title: t("Host-Key ersetzen"),
        text: t(
          "Der Rechner zeigt einen anderen Schlüssel als den gemerkten. Nur ersetzen, wenn er wirklich neu aufgesetzt wurde — sonst könnte sich jemand dazwischengeschaltet haben.",
        ),
        ok: t("Ersetzen"),
        danger: true,
      }))
    )
      return;
    const d = await fuehre("hostkey", () => bestaetigeHostkey(name, h.fingerabdruck, ersetzen));
    if (d) merke("hostkey", { ...h, zustand: "bestaetigt", ok: true, gemerkt: h.fingerabdruck }, true);
  };

  // --- Schritt 3 + 4 -------------------------------------------------------
  const pruefe = async () => {
    const d = await fuehre("pruefungen", () => pruefeMaschine(name));
    if (d) merke("pruefungen", d, d.ok);
  };
  const richteEin = async () => {
    const d = await fuehre("mcp", () => richteMcpEin(name));
    if (d) merke("mcp", d, d.ok);
  };
  const aenderePort = async () => {
    const port = parseInt(portRef.current?.value, 10);
    const d = await fuehre("mcp", () => setzeMcpPort(name, port));
    if (!d) return;
    setDaten((x) => ({ ...x, verbindung: { ...x.verbindung, mcp_port: d.port } }));
    await richteEin();
  };

  // --- Schritt 5 -----------------------------------------------------------
  const ladeExtras = async () => {
    const [a, c, e] = await Promise.all([
      getAustausch().catch(() => []),
      getContainerSchalter().catch(() => ({})),
      getAgentEinstellungen(name).catch(() => null),
    ]);
    const liste = Array.isArray(a) ? a : a.maschinen || [];
    setExtraStand({
      austausch: liste.find((m) => m.name === name) || null,
      container: (c.schalter || {})[name] || { docker: false, proxmox: false },
      subagenten: e?.felder?.subagenten?.wert || "frei",
    });
  };
  const extra = async (key, aufruf) => {
    setExtras((x) => ({ ...x, [key]: { laeuft: true } }));
    try {
      const d = await aufruf();
      setExtras((x) => ({ ...x, [key]: d?.fehler ? { fehler: d.fehler } : { ok: true, ...d } }));
      // freiwilliger Schritt: der Haken steht, sobald etwas davon eingerichtet ist
      if (!d?.fehler) setOk((o) => ({ ...o, extras: true }));
    } catch (e) {
      setExtras((x) => ({ ...x, [key]: { fehler: String(e.message || e) } }));
    }
  };
  const stelleSubagenten = (modus) =>
    extra("subagenten", async () => {
      await saveAgentEinstellungen(name, { subagenten: modus });
      setExtraStand((s) => ({ ...s, subagenten: modus }));
      return schreibeAgentProfil(name);
    });
  const schalteAustausch = (an) =>
    extra("austausch", async () => {
      const d = an ? await setAustausch(name, ordnerRef.current?.value.trim() || "austausch") : await deleteAustausch(name);
      await ladeExtras();
      return d;
    });
  const schalteContainer = (art) =>
    extra("container", async () => {
      const d = await setContainerSchalter(name, { [art]: !extraStand.container[art] });
      window.dispatchEvent(new Event("container:changed"));
      await ladeExtras();
      return d;
    });

  // --- Schritt 6 -----------------------------------------------------------
  const probe = async () => {
    const d = await fuehre("probe", () => starteProbe(name));
    if (d) merke("probe", d, d.zustand === "beantwortet");
  };
  useEffect(() => {
    if (schritt !== "probe" || daten.probe?.zustand !== "wartet") return undefined;
    const takt = setInterval(() => {
      getProbe(name)
        .then((d) => merke("probe", d, d.zustand === "beantwortet"))
        .catch(() => {});
    }, 4000);
    return () => clearInterval(takt);
  }, [schritt, daten.probe?.zustand, name]);

  // Beim Betreten eines Schritts das Lesende von selbst holen — geändert wird
  // auf der Maschine nur auf Knopfdruck.
  useEffect(() => {
    if (!name) return;
    if (schritt === "hostkey" && !daten.hostkey) ladeHostkey();
    if (schritt === "pruefungen" && (!daten.pruefungen || daten.pruefungen.gemerkt)) pruefe();
    if (schritt === "extras" && !extraStand) ladeExtras();
  }, [schritt, name]);

  const v = daten.verbindung;
  const h = daten.hostkey;
  const p = daten.pruefungen;
  const m = daten.mcp;
  const pr = daten.probe;

  const ExtraErgebnis = ({ kennung, gut }) => {
    const e = extras[kennung];
    if (!e) return null;
    if (e.laeuft) return <span className="ml-2 text-xs text-slate-400">…</span>;
    return (
      <span className={`ml-2 text-xs ${e.fehler ? "text-red-600 dark:text-red-400" : "text-green-600"}`} data-extra-ergebnis={kennung}>
        {e.fehler ? `✗ ${e.fehler}` : `✓ ${gut ? gut(e) : ""}`}
      </span>
    );
  };

  return (
    <Modal title={startName ? t("Einrichtung prüfen / reparieren: {0}", startName) : t("Neue Maschine einrichten")} onClose={onClose}>
      <div className="text-sm" data-einrichtung={name || ""}>
        {/* Fortschritt: ein Punkt je Schritt, antippbar */}
        <div className="mb-1 flex items-center gap-1" data-fortschritt>
          {schritte.map((s, i) => (
            <button
              key={s}
              type="button"
              data-schritt={s}
              data-ok={ok[s] ? "1" : "0"}
              disabled={!name && i > 0}
              onClick={() => setSchritt(s)}
              title={t(TITEL[s])}
              className={`flex h-7 min-w-7 flex-1 items-center justify-center rounded text-xs font-medium disabled:opacity-40 ${
                s === schritt
                  ? "bg-blue-600 text-white"
                  : ok[s]
                    ? "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-400"
                    : "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400"
              }`}
            >
              {ok[s] ? "✓" : i + 1}
              <span className="ml-1 hidden sm:inline">{t(TITEL[s])}</span>
            </button>
          ))}
        </div>
        <div className="mb-3 text-xs text-slate-500 dark:text-slate-400" data-schritt-titel>
          {t("Schritt {0} von {1}", nr + 1, schritte.length)} · <span className="font-medium">{t(TITEL[schritt])}</span>
          {name ? <span className="font-mono"> · {name}</span> : null}
        </div>

        {/* --- 1 Verbindung --- */}
        {schritt === "verbindung" && !name && (
          <form ref={formRef} onSubmit={legeAn} className="space-y-2">
            <div className="flex gap-1" data-art>
              {[
                ["ssh", "per SSH erreichbar (Linux, macOS)"],
                ["token", "meldet sich selbst (Windows, hinter NAT)"],
              ].map(([a, text]) => (
                <button
                  key={a}
                  type="button"
                  data-art-wahl={a}
                  onClick={() => setTyp(a)}
                  className={`flex-1 rounded border px-2 py-1.5 text-xs ${
                    typ === a ? "border-blue-600 bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300" : "border-slate-300 dark:border-slate-600"
                  }`}
                >
                  {t(text)}
                </button>
              ))}
            </div>
            {typ === "ssh" ? (
              <>
                <div className="grid grid-cols-2 gap-2">
                  <input name="name" placeholder={t("Name (z.B. buero-pc)")} className={eingabe} required />
                  <input name="user" placeholder={t("SSH-Benutzer")} className={eingabe} required />
                  <input name="host" placeholder={t("Host / IP")} className={eingabe} required />
                  <input name="port" defaultValue="22" placeholder={t("Port")} inputMode="numeric" className={eingabe} />
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                  <input type="checkbox" checked={eigenerKey} onChange={(e) => setEigenerKey(e.target.checked)} />
                  {t("vorhandenen privaten Schlüssel verwenden (sonst wird ein neues Schlüsselpaar erzeugt)")}
                </label>
                {eigenerKey && (
                  <textarea name="key" rows={4} placeholder="-----BEGIN OPENSSH PRIVATE KEY-----" className={`${eingabe} font-mono text-xs`} />
                )}
              </>
            ) : (
              <>
                <input name="name" placeholder={t("Name (z.B. buero-pc)")} className={eingabe} required />
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  {t("Das Dashboard erreicht diese Maschine nicht — sie meldet sich selbst über HTTPS mit einem Token. Dateien, Terminal und Automatik gibt es dort nicht.")}
                </p>
              </>
            )}
            <button type="submit" disabled={busy === "verbindung"} className={hauptknopf}>
              {busy === "verbindung" ? t("legt an…") : t("Anlegen")}
            </button>
          </form>
        )}
        {schritt === "verbindung" && name && v && v.typ !== "token" && (
          <div data-verbindung>
            {v.neu ? (
              <Zeile ok>{t("„{0}“ angelegt, Schlüsselpaar erzeugt.", name)}</Zeile>
            ) : (
              <Zeile ok={v.ok}>
                {v.user}@{v.host}:{v.port}
                {v.quelle !== "ui" ? ` · ${t("in agents.yaml gepflegt")}` : ""}
                {!v.schluessel ? ` · ${t("Schlüsseldatei fehlt")}` : ""}
              </Zeile>
            )}
            {v.setup_befehl && (
              <>
                <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
                  {v.neu
                    ? t("Einmalig auf dem Zielrechner ausführen (als der SSH-Benutzer) — das ist der einzige Handgriff dort:")
                    : t("Der Einrichtungsbefehl, falls der Schlüssel dort (noch) nicht eingetragen ist:")}
                </p>
                <Kopierbar text={v.setup_befehl} />
              </>
            )}
          </div>
        )}
        {schritt === "verbindung" && name && v && v.typ === "token" && (
          <div data-token>
            <Zeile ok>{v.neu ? t("„{0}“ angelegt, Token erzeugt.", name) : t("Token-Maschine — meldet sich selbst über HTTPS.")}</Zeile>
            <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">{t("Auf der Maschine in Claude Code ausführen:")}</p>
            <Kopierbar text={v.anleitung.claude_code} />
            <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">{t("Für Claude Desktop: MCP-Server mit dieser Adresse und der Kopfzeile „Authorization: Bearer <Token>“")}</p>
            <Kopierbar text={v.anleitung.url} />
            {v.neu && <Kopierbar text={v.anleitung.token} />}
            <p className={`mt-2 text-xs ${v.neu ? "font-medium text-amber-700 dark:text-amber-400" : "text-slate-400"}`}>
              {v.neu
                ? t("Der Token wird nur jetzt angezeigt — gleich kopieren. Der Kanal im Dashboard ist nach etwa 20 Sekunden bereit.")
                : t("Der Token wurde beim Anlegen einmal angezeigt und lässt sich hier nicht erneut ansehen.")}
            </p>
          </div>
        )}

        {/* --- 2 Host-Key --- */}
        {schritt === "hostkey" && (
          <div data-hostkey={h?.zustand || ""}>
            {busy === "hostkey" && !h && <p className="text-xs text-slate-400">{t("frage den Rechner…")}</p>}
            {h && (
              <>
                <p className="text-xs text-slate-600 dark:text-slate-300">
                  {t("Der Rechner {0} weist sich mit diesem Schlüssel aus ({1}):", h.host, h.art)}
                </p>
                <div className="my-1.5 select-all break-all rounded bg-slate-100 p-2 font-mono text-xs dark:bg-slate-800" data-fingerabdruck>
                  {h.fingerabdruck}
                </div>
                {h.zustand === "bestaetigt" && <Zeile ok>{t("Bestätigt und gemerkt — ab jetzt muss er passen.")}</Zeile>}
                {h.zustand === "neu" && (
                  <>
                    <p className="text-xs text-slate-600 dark:text-slate-300">
                      {t("Zum Vergleichen auf dem Rechner selbst ausführen — eine der Zeilen muss denselben Fingerabdruck zeigen:")}
                    </p>
                    <Kopierbar text={h.vergleich_befehl} />
                    <button type="button" onClick={() => bestaetige(false)} disabled={busy === "hostkey"} className={`${hauptknopf} mt-2`}>
                      {t("Stimmt überein — merken")}
                    </button>
                  </>
                )}
                {h.zustand === "geaendert" && (
                  <>
                    <Zeile ok={false}>
                      {t("Achtung: gemerkt ist ein ANDERER Schlüssel ({0}). Verbindungen zu diesem Rechner werden abgelehnt.", h.gemerkt)}
                    </Zeile>
                    <Kopierbar text={h.vergleich_befehl} />
                    <button type="button" onClick={() => bestaetige(true)} disabled={busy === "hostkey"} className={`${knopf} mt-2 border-red-400 text-red-700 dark:text-red-400`}>
                      {t("Rechner wurde neu aufgesetzt — ersetzen")}
                    </button>
                  </>
                )}
              </>
            )}
            <button type="button" onClick={ladeHostkey} disabled={busy === "hostkey"} className={`${knopf} ml-0 mt-2 block`}>
              {t("erneut abfragen")}
            </button>
          </div>
        )}

        {/* --- 3 Prüfungen --- */}
        {schritt === "pruefungen" && (
          <div data-pruefungen>
            {busy === "pruefungen" && <p className="text-xs text-slate-400">{t("prüfe die Maschine per SSH…")}</p>}
            {p && busy !== "pruefungen" && (
              <>
                {p.befund.erreichbar ? (
                  <>
                    <Zeile ok>{t("erreichbar")}{p.befund.os ? ` · ${p.befund.os}` : ""}</Zeile>
                    <Zeile ok={!!p.befund.python}>python3{p.befund.python ? ` ${p.befund.python}` : ` — ${t("fehlt")}`}</Zeile>
                    <Zeile ok={!!p.befund.claude?.pfad}>
                      Claude Code{p.befund.claude?.version ? ` ${p.befund.claude.version}` : ""}
                      {!p.befund.claude?.pfad ? ` — ${t("fehlt")}` : ""}
                    </Zeile>
                    {p.befund.claude?.pfad && (
                      <Zeile ok={!!p.befund.auth?.angemeldet} neutral={p.befund.auth == null}>
                        {p.befund.auth == null
                          ? t("Anmeldung nicht prüfbar")
                          : p.befund.auth.angemeldet
                            ? t("angemeldet{0}", p.befund.auth.abo ? ` (${p.befund.auth.abo})` : "")
                            : t("nicht angemeldet")}
                      </Zeile>
                    )}
                    <Zeile ok={p.befund.tmux === true} neutral={p.befund.tmux == null}>
                      tmux{p.befund.tmux === false ? ` — ${t("fehlt (empfohlen)")}` : ""}
                    </Zeile>
                  </>
                ) : (
                  <Zeile ok={false}>{t("nicht erreichbar")}</Zeile>
                )}
                {(p.hinweise || []).map((hin, i) => (
                  <div key={i} className="mt-2 rounded border border-amber-300 bg-amber-50 p-2 text-xs dark:border-amber-800 dark:bg-amber-950" data-hinweis>
                    <div>{hin.was}</div>
                    {hin.grund && <div className="mt-1 break-all font-mono text-[11px] text-slate-500">{hin.grund}</div>}
                    {hin.befehl && <Kopierbar text={hin.befehl} />}
                  </div>
                ))}
                {p.befund.fehler && p.befund.erreichbar && <p className="mt-1 text-xs text-slate-400">{p.befund.fehler}</p>}
              </>
            )}
            <button type="button" onClick={pruefe} disabled={busy === "pruefungen"} className={`${knopf} mt-2`}>
              {t("erneut prüfen")}
            </button>
          </div>
        )}

        {/* --- 4 MCP-Kanal --- */}
        {schritt === "mcp" && (
          <div data-mcp>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              {t("Trägt das Dashboard in Claude Code der Maschine ein (Adresse http://127.0.0.1:{0}/mcp) und legt die Skills ab. Was schon stimmt, bleibt unberührt.", v?.mcp_port || 9000)}
            </p>
            <button type="button" onClick={richteEin} disabled={busy === "mcp"} className={`${hauptknopf} mt-2`}>
              {busy === "mcp" ? "…" : m ? t("erneut prüfen / reparieren") : t("Einrichten")}
            </button>
            {m && busy !== "mcp" && (
              <div className="mt-2">
                <Zeile ok={m.registriert}>
                  {!m.registriert
                    ? t("Registrierung gescheitert")
                    : m.geaendert
                      ? t("in Claude Code eingetragen")
                      : t("in Claude Code eingetragen — stand schon so")}
                </Zeile>
                {m.registriert && (
                  <Zeile ok>
                    {m.skills.length ? t("Skills abgelegt: {0}", m.skills.join(", ")) : t("Skills sind aktuell")}
                  </Zeile>
                )}
                {m.registriert && (
                  <Zeile ok={m.kanal != null}>
                    {m.kanal != null ? t("Kanal im Dashboard bereit (:{0})", m.kanal) : t("Kanal im Dashboard entsteht gerade")}
                  </Zeile>
                )}
                {m.registriert && <Zeile ok={m.tunnel === "ok"}>{m.tunnel === "ok" ? t("Tunnel steht") : t("Tunnel steht noch nicht")}</Zeile>}
                {m.hinweis && <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">{m.hinweis}</p>}
                {m.ausgabe && !m.registriert && <pre className="mt-1 whitespace-pre-wrap break-all rounded bg-slate-100 p-1.5 font-mono text-[11px] dark:bg-slate-800">{m.ausgabe}</pre>}
                {m.registriert && m.tunnel !== "ok" && v?.quelle === "ui" && (
                  <div className="mt-2 flex items-center gap-2 text-xs" data-port>
                    <span className="text-slate-500">{t("anderer MCP-Port auf der Maschine:")}</span>
                    <input ref={portRef} defaultValue={String((v?.mcp_port || 9000) + 1)} inputMode="numeric" className={`${eingabe} w-24`} />
                    <button type="button" onClick={aenderePort} className={knopf}>
                      {t("übernehmen")}
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* --- Konten (F14) --- */}
        {schritt === "konten" && name && (
          <EinrichtungKonten name={name} onOk={(gut) => setOk((o) => ({ ...o, konten: gut }))} />
        )}

        {/* --- 5 Extras --- */}
        {schritt === "extras" && (
          <div className="space-y-3" data-extras>
            <p className="text-xs text-slate-500 dark:text-slate-400">{t("Alles hier ist freiwillig und lässt sich später nachholen.")}</p>
            <div data-extra="wache">
              <div className="text-xs font-medium">{t("Inbox-Wache")}</div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {t("Eine Sitzung, an der du arbeitest, erfährt damit von selbst von neuer Post im Postfach (Skript + Skill).")}
              </p>
              <button type="button" onClick={() => extra("wache", () => installiereInboxWache(name))} className={`${knopf} mt-1`}>
                {t("installieren")}
              </button>
              <ExtraErgebnis kennung="wache" gut={(e) => (e.geaendert ? t("abgelegt unter {0}", e.pfad) : t("liegt schon dort ({0})", e.pfad))} />
              {extras.wache?.ok && <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{extras.wache.start}</p>}
            </div>
            <div data-extra="meldung">
              <div className="text-xs font-medium">{t("Verbrauchsmeldung")}</div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {t("Claude Code meldet den Verbrauch deiner Sitzungen an dieses Dashboard — nur hierher.")}
              </p>
              <button type="button" onClick={() => extra("meldung", () => richteVerbrauchsmeldungEin(name))} className={`${knopf} mt-1`}>
                {t("einrichten")}
              </button>
              <ExtraErgebnis kennung="meldung" gut={(e) => (e.unveraendert ? t("steht dort schon so") : t("eingetragen in {0}", e.pfad))} />
            </div>
            {extraStand && (
              <>
                <div data-extra="subagenten">
                  <div className="text-xs font-medium">{t("Subagenten in Sitzungen")}</div>
                  <div className="mt-1 flex gap-1">
                    {SUBAGENTEN.map(([modus, text]) => (
                      <button
                        key={modus}
                        type="button"
                        data-modus={modus}
                        onClick={() => stelleSubagenten(modus)}
                        className={`rounded border px-2 py-1 text-xs ${
                          extraStand.subagenten === modus ? "border-blue-600 bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300" : "border-slate-300 dark:border-slate-600"
                        }`}
                      >
                        {t(text)}
                      </button>
                    ))}
                    <ExtraErgebnis kennung="subagenten" gut={() => t("auf der Maschine eingetragen")} />
                  </div>
                </div>
                <div data-extra="austausch">
                  <div className="text-xs font-medium">{t("Austausch-Ordner")}</div>
                  {extraStand.austausch?.aktiv ? (
                    <div className="mt-1 flex items-center gap-2 text-xs">
                      <span className="font-mono text-slate-500">{extraStand.austausch.pfad || extraStand.austausch.ordner}</span>
                      <button type="button" onClick={() => schalteAustausch(false)} className={knopf}>
                        {t("ausschalten")}
                      </button>
                    </div>
                  ) : (
                    <div className="mt-1 flex items-center gap-2">
                      <input ref={ordnerRef} defaultValue="austausch" className={`${eingabe} w-40`} />
                      <button type="button" onClick={() => schalteAustausch(true)} className={knopf}>
                        {t("einschalten")}
                      </button>
                    </div>
                  )}
                  <ExtraErgebnis kennung="austausch" />
                </div>
                <div data-extra="container">
                  <div className="text-xs font-medium">{t("Container-Fenster:")}</div>
                  <div className="mt-1 flex items-center gap-3 text-xs">
                    {["docker", "proxmox"].map((art) => (
                      <label key={art} className="flex cursor-pointer items-center gap-1">
                        <input type="checkbox" checked={!!extraStand.container[art]} onChange={() => schalteContainer(art)} />
                        {art === "docker" ? t("Docker") : t("Proxmox")}
                      </label>
                    ))}
                    <ExtraErgebnis kennung="container" />
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* --- 6 Probe --- */}
        {schritt === "probe" && (
          <div data-probe={pr?.zustand || ""}>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              {t("Schickt eine Testnachricht ins Postfach der Maschine. Beantwortet eine Sitzung dort sie, stimmt der ganze Weg.")}
            </p>
            <button type="button" onClick={probe} disabled={busy === "probe"} className={`${hauptknopf} mt-2`}>
              {pr && pr.zustand !== "keine" ? t("neue Testnachricht schicken") : t("Testnachricht schicken")}
            </button>
            {pr?.zustand === "wartet" && (
              <div className="mt-2">
                <Zeile neutral>{t("Testnachricht liegt im Postfach — warte auf die Antwort…")}</Zeile>
                <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{t("In einer Claude-Code-Sitzung auf der Maschine sagen:")}</p>
                <Kopierbar text={t("Rufe inbox auf und beantworte die Probe des Dashboards.")} />
                {pr.hinweis && <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">{pr.hinweis}</p>}
              </div>
            )}
            {pr?.zustand === "gelesen" && <Zeile ok>{t("Die Testnachricht wurde gelesen (eine Antwort kam nicht zurück).")}</Zeile>}
            {pr?.zustand === "beantwortet" && (
              <div className="mt-2 rounded border border-green-300 bg-green-50 p-2 text-xs text-green-800 dark:border-green-800 dark:bg-green-950 dark:text-green-300" data-fertig>
                ✓ {t("Testnachricht beantwortet — die Maschine ist eingerichtet. Ihren Zustand zeigt ab jetzt die Übersicht 🩺 im Agenten-Panel.")}
              </div>
            )}
          </div>
        )}

        <Fehler text={fehler} />

        {/* Weiter / Zurück */}
        {name && (
          <div className="mt-4 flex items-center justify-between border-t pt-3 dark:border-slate-700">
            <button type="button" onClick={() => setSchritt(schritte[nr - 1])} disabled={nr <= 0} className={knopf} data-zurueck>
              ← {t("Zurück")}
            </button>
            {nr < schritte.length - 1 ? (
              <button type="button" onClick={() => setSchritt(schritte[nr + 1])} className={ok[schritt] ? hauptknopf : knopf} data-weiter>
                {ok[schritt] || schritt === "extras" ? t("Weiter") : t("Überspringen")} →
              </button>
            ) : (
              <button type="button" onClick={onClose} className={ok.probe ? hauptknopf : knopf} data-fertig-knopf>
                {t("Fertig")}
              </button>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
