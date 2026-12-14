import { useEffect, useState } from "react";
import {
  getAgentEinstellungen,
  getAutomatik,
  pruefeAgentWorkdir,
  richteVerbrauchsmeldungEin,
  rolleAgentEinstellungenZurueck,
  saveAgentEinstellungen,
  schreibeAgentProfil,
  setAutomatikWeckt,
} from "../api";
import { bestaetigen, melden } from "./Dialog";
import KontoAbzeichen from "./KontoAbzeichen";
import Modal from "./Modal";
import { t } from "../sprache";

// Dialog „Agent bearbeiten" (Issue #73). Bisher stand alles, was einen
// Agenten ausmacht, nur in agents.yaml — von Hand gepflegt, mit .bak-Kopien
// als Verlauf, und die meisten Felder kannte niemand.
//
// Der Dialog schreibt in eine eigene Datei, die ÜBER agents.yaml liegt; die
// handgepflegte Datei wird nie angefasst. Darum zeigt jedes Feld seine
// Herkunft (Dashboard / yaml / Standard), und ↺ nimmt die Überlagerung wieder
// weg. Gespeichert wird erst mit der Leiste unten — geprüft vom Server, der
// Ungültiges mit Klartext ablehnt.
//
// Text-Eingaben sind uncontrolled (Repo-Regel: kontrollierte Inputs
// verdoppeln Android-Wortvorschläge); `key` mountet sie nach Laden/Zurück-
// setzen neu.

const MODELL_ALIASE = ["fable", "opus", "sonnet", "haiku"];

// feld → [Beschriftung, Erklärung]
const TEXT = {
  description: ["Beschreibung", ""],
  konto: ["Claude-Konto", "Mit welchem Konto Claude Code hier läuft: Automatik, Leitstand und Projekt-Terminals (ein Projekt kann ein eigenes haben). Das Konto muss auf der Maschine eingerichtet sein (Einrichtungs-Assistent → Konten); sonst startet nichts. Laufende Projekt-Sitzungen bieten den Neustart an."],
  workdir: ["Arbeitsverzeichnis", "Basisordner auf der Maschine; das project eines Tasks wählt ein Unterverzeichnis darin."],
  model: ["Modell", "Alias (fable, opus, sonnet, haiku) oder volle Modell-ID. Leer = was auf der Maschine eingestellt ist."],
  fallback_model: ["Ausweichmodell", "Springt ein, wenn das Modell überlastet ist."],
  model_nachlauf: ["Modell für Nachläufe", "Für Fortsetzungen nach einer Rückfrage und für Weckrufe."],
  modelle_erlaubt: ["Modelle, die ein Task bestellen darf", "Was ein Auftraggeber per send_task(model=…) wählen kann. Leer = keine Modellwahl je Task."],
  effort: ["Reasoning-Stufe", "Höher = gründlicher, kostet aber mehr Tokens."],
  effort_nachlauf: ["Reasoning für Nachläufe", "Für Fortsetzungen nach einer Rückfrage und für Weckrufe."],
  effort_erlaubt: ["Stufen, die ein Task bestellen darf", "Was ein Auftraggeber per send_task(effort=…) wählen kann."],
  profil_auf_maschine: ["Einstellungen auch auf die Maschine schreiben", "Setzt Modell, Reasoning-Stufe und die Subagenten-Regeln zusätzlich in ~/.claude/settings.json der Maschine — dann gelten sie auch für Sitzungen, die du selbst startest. Nur diese Einträge, alles andere bleibt; eine Sicherung liegt daneben. Projekt-Terminals bekommen Modell und Stufe ohnehin."],
  permission_mode: ["Berechtigungs-Modus", ""],
  allowed_tools: ["Erlaubte Werkzeuge", "Ein Muster je Zeile, z. B. Edit oder Bash(git *). Headless fragt niemand nach — was der Lauf dürfen soll, muss hier stehen."],
  disallowed_tools: ["Verbotene Werkzeuge", "Ein Muster je Zeile. Ein Verbot geht jeder Erlaubnis vor."],
  tools: ["Dashboard-Tools dieses Agenten", "Welche MCP-Tools der Kanal des Agenten anbietet."],
  subagenten: ["Subagenten", "Ohne Auswahl wird nichts erzwungen. Gilt für Automatik-Läufe; für Sitzungen von Hand zusätzlich „auf die Maschine schreiben“ einschalten (Abschnitt Modell & Reasoning)."],
  subagenten_modell: ["Modell für Subagenten", "Alle Subagenten dieser Maschine laufen mit diesem Modell — zum Beispiel haiku, damit Suchen das Kontingent schonen."],
  automatik_timeout: ["Zeitgrenze je Lauf (Sekunden)", "Standard 7200. Ein Task kann sie nur senken."],
  automatik_leerlauf: ["Abbruch nach Stille (Sekunden)", "So lange ohne Lebenszeichen, dann gilt der Lauf als hängend. Standard 900, 0 = aus."],
  resume: ["Sitzung fortsetzen", "Aufeinanderfolgende Tasks arbeiten in derselben Claude-Sitzung weiter."],
  resume_max_pause: ["Neue Sitzung nach Pause (Sekunden)", "Standard 43200 (12 Stunden)."],
  resume_max_kontext: ["Neue Sitzung ab Kontext (Tokens)", "Standard: 85 % des Modellfensters."],
  resume_kalt_minuten: ["Cache gilt als kalt nach (Minuten)", "Standard 60, 0 = Regel aus."],
  resume_kompakt_ab: ["Kalt und größer als (Tokens): neu beginnen", "Dann startet eine neue Sitzung mit Übergabe statt teurem Fortsetzen. 0 = Regel aus."],
  project_fallback: ["Fehlendes project-Verzeichnis", "„basis“ = im Arbeitsverzeichnis laufen statt beim Auftraggeber nachzufragen."],
  max_kosten_tag: ["Tagesgrenze (US-Dollar)", "Darüber nimmt die Automatik keine neuen Tasks an und fragt dich: weiter oder stopp."],
  max_kosten_lauf: ["Grenze je Lauf (US-Dollar)", "Bei Abo-Anmeldung ist der Betrag eine Schätzung von Claude Code."],
  verbrauchsmeldung: ["Verbrauch der Sitzungen von Hand melden", "Claude Code meldet seinen Verbrauch an dieses Dashboard (OpenTelemetry) — nur hierher, an keinen fremden Dienst. „aus“ verwirft die Meldungen. Die Tagesgrenze wird im Handbetrieb nur gemeldet, nie durchgesetzt."],
  max_kosten_lauf_modus: ["Wird die Grenze je Lauf erreicht", "„warnen“ meldet es nach dem Lauf, „stoppen“ hält den Lauf an — er bleibt fortsetzbar."],
  frisch: ["Frische Sitzung im Handbetrieb", "Kommt ein Task und ist die Sitzung zu groß oder zu alt, sichert sie ihren Stand per thread_note, dann tippt das Dashboard /clear (tmux). Nie, solange du gerade darin arbeitest."],
  frisch_kontext: ["Frisch ab Kontext (Tokens)", "Standard 300000."],
  frisch_alter_h: ["Frisch ab Alter der Sitzung (Stunden)", "Standard 24."],
  frisch_vorgang_ab: ["Neuer Vorgang: frisch ab Kontext (Tokens)", "Beginnt ein anderer Vorgang als zuletzt, schon ab diesem Kontext. Standard 150000."],
  frisch_ruhe_min: ["Ruhezeit nach deiner letzten Eingabe (Minuten)", "So lange nach deiner letzten Eingabe gibt es kein /clear — nur einen Hinweis. Standard 15."],
};

const MODUS_TEXT = {
  plan: "plant nur, ändert nichts",
  default: "jede Änderung braucht eine Freigabe — headless heißt das: abgelehnt, außer sie steht unter „Erlaubte Werkzeuge“",
  acceptEdits: "Dateien ändern ohne Rückfrage, Befehle nur wenn erlaubt",
  bypassPermissions: "alles ohne Rückfrage — nur für abgeschottete Maschinen",
};

// Subagenten (Issue #78): Beschriftung und Erklärung der drei Stufen
const SUBAGENTEN_TEXT = {
  aus: ["aus", "Das Subagenten-Werkzeug ist gesperrt."],
  bibliothek: ["nur Bibliothek", "Nur die Subagenten des Dashboards (suche, review) — die eingebauten sind gesperrt."],
  frei: ["frei", "Alle Subagenten sind erlaubt; die Bibliothek steht zusätzlich bereit."],
};

const GRUPPEN = [
  ["allgemein", "Allgemein"],
  ["modell", "Modell & Reasoning"],
  ["rechte", "Rechte"],
  ["automatik", "Automatik"],
  ["handbetrieb", "Handbetrieb"],
  ["kosten", "Kosten"],
];

const QUELLE = { dashboard: "Dashboard", yaml: "yaml", standard: "Standard" };
const QUELLE_FARBE = {
  dashboard: "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-200",
  yaml: "bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-300",
  standard: "bg-slate-100 text-slate-400 dark:bg-slate-800 dark:text-slate-500",
};

const eingabe =
  "w-full rounded border border-slate-300 px-2 py-1.5 text-sm dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100";

function zeige(wert) {
  if (wert === null || wert === undefined || wert === "") return "—";
  if (wert === true) return t("an");
  if (wert === false) return t("aus");
  if (Array.isArray(wert)) return wert.length ? wert.join(", ") : t("(leer)");
  return String(wert);
}

function Marken({ optionen, gewaehlt, onUmschalten }) {
  return (
    <span className="flex flex-wrap gap-1">
      {optionen.map((o) => {
        const an = gewaehlt.includes(o);
        return (
          <button
            key={o}
            type="button"
            aria-pressed={an}
            onClick={() => onUmschalten(an ? gewaehlt.filter((x) => x !== o) : [...gewaehlt, o])}
            className={`rounded px-2 py-1 font-mono text-xs ${
              an ? "bg-sky-600 text-white" : "bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-300"
            }`}
          >
            {o}
          </button>
        );
      })}
    </span>
  );
}

export default function AgentEinstellungen({ agent, onClose }) {
  const [daten, setDaten] = useState(null);
  const [offen, setOffen] = useState({}); // feld → geänderter Wert
  const [zurueck, setZurueck] = useState([]); // Felder, die auf die Datei zurückgehen
  const [fehler, setFehler] = useState("");
  const [speichert, setSpeichert] = useState(false);
  const [runde, setRunde] = useState(0); // mountet die uncontrolled Inputs neu
  const [workdirOk, setWorkdirOk] = useState(null);
  const [weckt, setWeckt] = useState(null);
  const [maschine, setMaschine] = useState(null); // Ergebnis des Schreibens auf die Maschine (#75)
  const [meldung, setMeldung] = useState(null); // Ergebnis „Verbrauchsmeldung einrichten" (#74)

  const uebernehme = (d) => {
    setDaten(d);
    setOffen({});
    setZurueck([]);
    setFehler("");
    setRunde((r) => r + 1);
  };
  useEffect(() => {
    getAgentEinstellungen(agent)
      .then(uebernehme)
      .catch((e) => setFehler(String(e.message || e)));
    getAutomatik()
      .then((a) => setWeckt((a.agents?.[agent]?.weckt || []).filter((x) => x !== "task")))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent]);

  const geaendert = Object.keys(offen).length + zurueck.length > 0;
  const wert = (feld) => (feld in offen ? offen[feld] : zurueck.includes(feld) ? daten.felder[feld].yaml : daten.felder[feld].wert);
  const quelle = (feld) =>
    feld in offen ? "dashboard" : zurueck.includes(feld) ? (daten.felder[feld].yaml == null ? "standard" : "yaml") : daten.felder[feld].quelle;
  const setze = (feld, w) => {
    setZurueck((z) => z.filter((x) => x !== feld));
    setOffen((o) => ({ ...o, [feld]: w }));
  };
  const setzeZurueck = (feld) => {
    setOffen((o) => {
      const { [feld]: _weg, ...rest } = o;
      return rest;
    });
    if (daten.felder[feld].quelle === "dashboard") setZurueck((z) => [...new Set([...z, feld])]);
    setRunde((r) => r + 1);
  };

  const speichern = async () => {
    setSpeichert(true);
    setFehler("");
    try {
      const antwort = await saveAgentEinstellungen(agent, offen, zurueck);
      uebernehme(antwort);
      // F14: Projekt-Terminals fragen ihr Konto neu ab (Hinweis „neu starten")
      window.dispatchEvent(new Event("agenten:einstellungen"));
      setMaschine(antwort.maschine || null);
    } catch (e) {
      // Klartext vom Server; die Eingaben bleiben stehen
      setFehler(String(e.message || e));
    } finally {
      setSpeichert(false);
    }
  };

  const zurueckrollen = async (v) => {
    if (
      !(await bestaetigen({
        title: t("Zurückrollen"),
        text: t("Den Stand vor Version {0} wiederherstellen?", v.version),
        ok: t("Zurückrollen"),
      }))
    )
      return;
    try {
      uebernehme(await rolleAgentEinstellungenZurueck(agent, v.version));
    } catch (e) {
      melden({ title: t("Fehler"), text: String(e.message || e) });
    }
  };

  const pruefeWorkdir = async () => {
    setWorkdirOk({ laeuft: true });
    try {
      setWorkdirOk(await pruefeAgentWorkdir(agent, wert("workdir") || ""));
    } catch (e) {
      setWorkdirOk({ vorhanden: false, hinweis: String(e.message || e) });
    }
  };

  const schreibeMaschine = async () => {
    setMaschine({ laeuft: true });
    try {
      setMaschine(await schreibeAgentProfil(agent));
    } catch (e) {
      setMaschine({ fehler: String(e.message || e) });
    }
  };

  const richteMeldungEin = async () => {
    setMeldung({ laeuft: true });
    try {
      setMeldung(await richteVerbrauchsmeldungEin(agent));
    } catch (e) {
      setMeldung({ fehler: String(e.message || e) });
    }
  };

  const wecktUmschalten = async (arten) => {
    setWeckt(arten);
    try {
      await setAutomatikWeckt(agent, arten);
    } catch (e) {
      melden({ title: t("Fehler"), text: String(e.message || e) });
    }
  };

  const feldEingabe = (feld) => {
    const spez = daten.schema[feld];
    const w = wert(feld);
    const k = `${feld}:${runde}`;
    switch (spez.art) {
      case "konto": {
        const konten = daten.konten || [];
        const gewaehlt = konten.find((k) => k.id === (w || "konto1"));
        return (
          <span className="flex items-center gap-2">
            <select value={w ?? ""} onChange={(e) => setze(feld, e.target.value || null)} className={eingabe} data-konto-wahl>
              <option value="">{t("— (Standard: {0})", (konten[0] || {}).name || "Konto 1")}</option>
              {konten.map((k) => (
                <option key={k.id} value={k.id}>
                  {k.name}
                </option>
              ))}
            </select>
            <KontoAbzeichen konto={gewaehlt} />
          </span>
        );
      }
      case "wahl":
        return (
          <>
            <select value={w ?? ""} onChange={(e) => setze(feld, e.target.value || null)} className={eingabe}>
              <option value="">{spez.standard ? t("— (Standard: {0})", spez.standard) : "—"}</option>
              {spez.optionen.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
            {feld === "permission_mode" && w && MODUS_TEXT[w] && (
              <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">{t(MODUS_TEXT[w])}</span>
            )}
          </>
        );
      case "segment":
        return (
          <>
            <span className="inline-flex overflow-hidden rounded border border-slate-300 dark:border-slate-600">
              {spez.optionen.map((o) => (
                <button
                  key={o}
                  type="button"
                  aria-pressed={w === o}
                  // dieselbe Stufe noch einmal nimmt die Wahl zurück
                  onClick={() => setze(feld, w === o ? null : o)}
                  className={`px-3 py-1.5 text-sm ${
                    w === o
                      ? "bg-sky-600 text-white"
                      : "bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
                  }`}
                >
                  {t((SUBAGENTEN_TEXT[o] || [o])[0])}
                </button>
              ))}
            </span>
            {w && SUBAGENTEN_TEXT[w] && (
              <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">{t(SUBAGENTEN_TEXT[w][1])}</span>
            )}
          </>
        );
      case "bool":
        return (
          <select
            value={w === true ? "an" : w === false ? "aus" : ""}
            onChange={(e) => setze(feld, e.target.value === "" ? null : e.target.value === "an")}
            className={eingabe}
          >
            <option value="">{t("— (Standard: {0})", spez.standard ? t("an") : t("aus"))}</option>
            <option value="an">{t("an")}</option>
            <option value="aus">{t("aus")}</option>
          </select>
        );
      case "wahl_liste":
        return <Marken optionen={spez.optionen} gewaehlt={w || []} onUmschalten={(l) => setze(feld, l)} />;
      case "modell_liste": {
        const liste = w || [];
        return (
          <>
            <Marken optionen={MODELL_ALIASE} gewaehlt={liste} onUmschalten={(l) => setze(feld, l)} />
            <input
              key={k}
              defaultValue={liste.filter((m) => !MODELL_ALIASE.includes(m)).join(", ")}
              onChange={(e) =>
                setze(feld, [
                  ...liste.filter((m) => MODELL_ALIASE.includes(m)),
                  ...e.target.value.split(",").map((x) => x.trim()).filter(Boolean),
                ])
              }
              placeholder={t("weitere Modell-IDs, durch Komma getrennt")}
              className={`${eingabe} mt-1 font-mono`}
            />
          </>
        );
      }
      case "tool_liste":
        return (
          <textarea
            key={k}
            defaultValue={(w || []).join("\n")}
            onChange={(e) => setze(feld, e.target.value.split("\n").map((x) => x.trim()).filter(Boolean))}
            rows={Math.min(8, Math.max(2, (w || []).length + 1))}
            spellCheck={false}
            className={`${eingabe} font-mono`}
          />
        );
      case "mcp_tools":
        return (
          <>
            <label className="mb-1 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={w == null} onChange={(e) => setze(feld, e.target.checked ? null : [])} />
              {/* Token-Maschinen bekommen ohne eigene Liste nur die Mailbox-
                  Grundmenge — ein Token geht leichter verloren als ein SSH-Key */}
              {daten.typ === "token" ? t("Grundmenge (Mailbox-Tools) — Standard für Token-Maschinen") : t("alle Tools")}
            </label>
            {w != null && <Marken optionen={daten.mcp_tools} gewaehlt={w} onUmschalten={(l) => setze(feld, l)} />}
          </>
        );
      default:
        return (
          <span className="flex gap-2">
            <input
              key={k}
              defaultValue={w ?? ""}
              inputMode={spez.art === "ganzzahl" || spez.art === "betrag" ? "decimal" : undefined}
              onChange={(e) => {
                setze(feld, e.target.value.trim() === "" ? null : e.target.value);
                if (feld === "workdir") setWorkdirOk(null);
              }}
              className={`${eingabe} ${spez.art === "text" ? "" : "font-mono"}`}
            />
            {feld === "workdir" && (
              <button
                type="button"
                onClick={pruefeWorkdir}
                disabled={!wert("workdir") || workdirOk?.laeuft}
                className="shrink-0 rounded border border-slate-300 px-3 text-sm disabled:opacity-40 dark:border-slate-600"
              >
                {workdirOk?.laeuft ? "…" : t("prüfen")}
              </button>
            )}
          </span>
        );
    }
  };

  const feldZeile = (feld) => {
    const [name, hilfe] = TEXT[feld] || [feld, ""];
    const q = quelle(feld);
    const ruecksetzbar = feld in offen || daten.felder[feld].quelle === "dashboard";
    return (
      <div key={feld} data-feld={feld} className="py-2">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t(name)}</span>
          <span className={`rounded px-1.5 py-0.5 text-[10px] ${QUELLE_FARBE[q]}`} data-quelle={q}>
            {t(QUELLE[q])}
          </span>
          {ruecksetzbar && !zurueck.includes(feld) && (
            <button
              type="button"
              onClick={() => setzeZurueck(feld)}
              title={
                daten.felder[feld].yaml == null
                  ? t("Einstellung entfernen — dann gilt der Standard")
                  : t("Einstellung entfernen — dann gilt wieder agents.yaml: {0}", zeige(daten.felder[feld].yaml))
              }
              className="rounded px-2 py-0.5 text-sm text-slate-400 hover:bg-slate-200 hover:text-slate-700 dark:hover:bg-slate-700"
            >
              ↺
            </button>
          )}
        </div>
        {feldEingabe(feld)}
        {feld === "workdir" && workdirOk && !workdirOk.laeuft && (
          <span className={`mt-1 block text-xs ${workdirOk.vorhanden ? "text-green-600" : "text-red-600"}`}>
            {workdirOk.vorhanden ? `✓ ${t("Verzeichnis gefunden")}` : `✗ ${workdirOk.hinweis}`}
          </span>
        )}
        {feld === "profil_auf_maschine" && (
          <span className="mt-1 flex flex-wrap items-center gap-2 text-xs" data-maschine>
            {daten.felder[feld].wert === true && !(feld in offen) && (
              <button
                type="button"
                onClick={schreibeMaschine}
                disabled={maschine?.laeuft}
                className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40 dark:border-slate-600"
              >
                {maschine?.laeuft ? "…" : t("jetzt schreiben")}
              </button>
            )}
            {maschine && !maschine.laeuft && (
              <span className={maschine.fehler ? "text-red-600 dark:text-red-400" : "text-green-600"}>
                {maschine.fehler
                  ? `✗ ${maschine.fehler}`
                  : maschine.unveraendert
                    ? `✓ ${maschine.hinweis || t("steht dort schon so")}`
                    : `✓ ${t("geschrieben: {0}", [
                        ...Object.entries(maschine.geschrieben || {}).map(([k, v]) => `${k}=${Array.isArray(v) ? `[${v.join(", ")}]` : v}`),
                        ...(maschine.bibliothek || []).map((n) => `agents/${n}.md`),
                      ].join(", "))}`}
              </span>
            )}
          </span>
        )}
        {feld === "verbrauchsmeldung" && !(feld in offen) && (
          <span className="mt-1 block text-xs" data-meldung>
            <button
              type="button"
              onClick={richteMeldungEin}
              disabled={meldung?.laeuft}
              className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40 dark:border-slate-600"
            >
              {meldung?.laeuft ? "…" : daten.felder[feld].wert === false ? t("auf der Maschine abschalten") : t("auf der Maschine einrichten")}
            </button>
            {meldung && !meldung.laeuft && (
              <span className={`ml-2 ${meldung.fehler ? "text-red-600 dark:text-red-400" : "text-green-600"}`}>
                {meldung.fehler
                  ? `✗ ${meldung.fehler}`
                  : meldung.von_hand
                    ? ""
                    : meldung.unveraendert
                      ? `✓ ${t("steht dort schon so")}`
                      : `✓ ${t("eingetragen in {0}", meldung.pfad)}`}
              </span>
            )}
            {meldung?.hinweis && <span className="mt-1 block text-slate-500 dark:text-slate-400">{meldung.hinweis}</span>}
            {meldung?.von_hand && (
              <pre className="mt-1 select-all overflow-auto whitespace-pre-wrap break-all rounded bg-slate-100 p-1.5 font-mono text-[11px] dark:bg-slate-800">
                {JSON.stringify({ env: meldung.env }, null, 2)}
              </pre>
            )}
          </span>
        )}
        {hilfe && <span className="mt-1 block text-xs text-slate-400">{t(hilfe)}</span>}
      </div>
    );
  };

  return (
    <Modal title={`⚙ ${t("Agent bearbeiten")} — ${agent}`} onClose={onClose} wide>
      {!daten ? (
        <p className="text-sm text-slate-400">{fehler || t("lädt…")}</p>
      ) : (
        <div className="text-sm" data-agent-einstellungen>
          <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
            {t("Gespeichert wird in eine eigene Datei über agents.yaml — die handgepflegte Datei bleibt unverändert. ↺ nimmt eine Einstellung wieder heraus.")}{" "}
            {daten.automatik_laeuft
              ? t("Die Automatik läuft: Änderungen greifen ab dem nächsten Lauf (der Watcher startet nach dem laufenden Task neu).")
              : t("Änderungen greifen beim nächsten Start der Automatik.")}{" "}
            {t("Die Dashboard-Tools greifen sofort, ohne Neustart.")}
          </p>
          {GRUPPEN.map(([gruppe, titel], i) => (
            <details key={gruppe} open={i === 0} className="border-t border-slate-200 dark:border-slate-700" data-gruppe={gruppe}>
              <summary className="cursor-pointer select-none py-2 font-semibold text-slate-600 dark:text-slate-300">
                {t(titel)}
                {Object.keys(daten.schema).filter((f) => daten.schema[f].gruppe === gruppe && (f in offen || zurueck.includes(f))).length > 0 && (
                  <span className="ml-2 text-xs font-normal text-sky-600">● {t("geändert")}</span>
                )}
              </summary>
              <div className="pb-2">
                {Object.keys(daten.schema)
                  .filter((f) => daten.schema[f].gruppe === gruppe)
                  // auf eine Token-Maschine kann das Dashboard nichts schreiben
                  .filter((f) => !(f === "profil_auf_maschine" && daten.typ !== "ssh"))
                  .map(feldZeile)}
                {gruppe === "automatik" && weckt && (
                  <div className="py-2" data-feld="weckt">
                    <span className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-200">
                      {t("Was die Automatik außer Tasks weckt")}
                    </span>
                    <Marken optionen={["message", "response", "question"]} gewaehlt={weckt} onUmschalten={wecktUmschalten} />
                    <span className="mt-1 block text-xs text-slate-400">{t("Wirkt sofort, ohne „Speichern“.")}</span>
                  </div>
                )}
              </div>
            </details>
          ))}
          <details className="border-t border-slate-200 dark:border-slate-700" data-gruppe="verlauf">
            <summary className="cursor-pointer select-none py-2 font-semibold text-slate-600 dark:text-slate-300">
              {t("Verlauf ({0})", daten.verlauf.length)}
            </summary>
            <div className="space-y-2 pb-2">
              {daten.verlauf.length === 0 && <p className="text-xs text-slate-400">{t("Noch keine Änderung aus dem Dashboard.")}</p>}
              {daten.verlauf.map((v) => (
                <div key={v.version} className="rounded border border-slate-200 p-2 text-xs dark:border-slate-700">
                  <div className="mb-1 flex flex-wrap items-center gap-2 text-slate-500 dark:text-slate-400">
                    <span className="font-semibold text-slate-700 dark:text-slate-200">{t("Version {0}", v.version)}</span>
                    <span className="font-mono">{(v.zeit || "").slice(0, 16).replace("T", " ")}</span>
                    <span>{v.wer}</span>
                    <button
                      type="button"
                      onClick={() => zurueckrollen(v)}
                      className="ml-auto rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
                    >
                      {t("zurückrollen")}
                    </button>
                  </div>
                  {v.hinweis && <div className="text-slate-500">{v.hinweis}</div>}
                  {(v.aenderungen || []).map((a) => (
                    <div key={a.feld} className="break-words">
                      <span className="text-slate-600 dark:text-slate-300">{t((TEXT[a.feld] || [a.feld])[0])}:</span>{" "}
                      <span className="font-mono text-red-600 line-through dark:text-red-400">{zeige(a.alt)}</span>{" "}
                      → <span className="font-mono text-green-700 dark:text-green-400">{zeige(a.neu)}</span>
                      {a.zurueckgesetzt && <span className="text-slate-400"> ({t("wieder aus der Datei")})</span>}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </details>
          {/* Speichern-Leiste: unten fixiert, bleibt über der Bildschirmtastatur sichtbar */}
          <div
            data-speicherleiste
            className="sticky bottom-0 -mx-4 -mb-4 mt-2 flex flex-wrap items-center gap-2 border-t border-slate-200 bg-white px-4 py-2 dark:border-slate-700 dark:bg-slate-900"
          >
            {fehler ? (
              <span className="min-w-0 flex-1 break-words text-xs text-red-600 dark:text-red-400">{fehler}</span>
            ) : (
              <span className="min-w-0 flex-1 text-xs text-slate-400">
                {geaendert ? t("{0} Änderung(en) noch nicht gespeichert", Object.keys(offen).length + zurueck.length) : t("keine Änderungen")}
              </span>
            )}
            <button
              type="button"
              onClick={speichern}
              disabled={!geaendert || speichert}
              className="rounded bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40"
            >
              {speichert ? "…" : t("Speichern")}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}
