import { useEffect, useState } from "react";
import Modal from "./Modal";
import { bestaetigen } from "./Dialog";
import EinrichtungsAssistent from "./EinrichtungsAssistent";
import { t } from "../sprache";
import {
  getConnections,
  deleteConnection,
  getConnectionPubkey,
  getProjekte,
  putProjekte,
  getKonten,
  getContainerSchalter,
  setContainerSchalter,
} from "../api";

// Verbindungen verwalten: löschen, Key erneut anzeigen, Projekte, Container.
// Angelegt und eingerichtet wird über den Assistenten (Issue #79,
// EinrichtungsAssistent.jsx) — derselbe Dialog prüft und repariert bestehende
// Maschinen (🧭). Handgepflegte Einträge aus agents.yaml sind hier nur sichtbar.
// Nach Änderungen wird "connections:changed" gefeuert — Terminal- und
// Datei-Panel laden ihre Verbindungsliste dann neu.

function notifyChanged() {
  window.dispatchEvent(new CustomEvent("connections:changed"));
}

function SetupHint({ result }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard
      ?.writeText(result.setup_command)
      .then(() => setCopied(true))
      .catch(() => {});
  };
  return (
    <div className="rounded border border-emerald-300 bg-emerald-50 p-2 text-xs dark:border-emerald-800 dark:bg-emerald-950">
      <p className="mb-1 font-medium text-emerald-800 dark:text-emerald-300">
        {t(
          "„{0}“ angelegt. Einmalig auf dem Zielrechner ausführen (als der SSH-Benutzer):",
          result.name,
        )}
      </p>
      <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded bg-white p-1.5 font-mono text-[10px] dark:bg-slate-900">
        {result.setup_command}
      </pre>
      <button
        onClick={copy}
        className="mt-1 rounded border border-emerald-400 px-2 py-0.5 text-emerald-700 hover:bg-emerald-100 dark:text-emerald-300 dark:hover:bg-emerald-900"
      >
        {copied ? t("kopiert ✓") : t("Befehl kopieren")}
      </button>
    </div>
  );
}

// Projekt-Terminals (11.10.2026): je Verbindung eine Liste {name, pfad,
// befehl}, gespeichert über PUT /api/projekte/<verbindung> (projekte.yaml).
// Nach dem Speichern "projekte:changed" — das Terminal-Panel lädt dann neu.
// Zeilen sind uncontrolled (defaultValue, GBoard-Regel wie unten) mit
// stabilen Schlüsseln, damit Entfernen in der Mitte keine Werte verrutscht.
let zeilenZaehler = 0;
const neueZeile = (p = {}) => ({
  id: ++zeilenZaehler,
  name: p.name || "",
  pfad: p.pfad || "",
  befehl: p.befehl || "claude --continue",
  konto: p.konto || "",
});

function ProjekteEditor({ verbindung, projekte, konten, onGespeichert }) {
  const [auf, setAuf] = useState(false);
  const [zeilen, setZeilen] = useState(() => projekte.map(neueZeile));
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState(false);
  const [fehler, setFehler] = useState(null);

  const setze = (id, feld) => (e) =>
    setZeilen((z) => z.map((r) => (r.id === id ? { ...r, [feld]: e.target.value } : r)));
  const entferne = (id) => setZeilen((z) => z.filter((r) => r.id !== id));

  async function speichern() {
    setBusy(true);
    setFehler(null);
    setOk(false);
    try {
      const res = await putProjekte(
        verbindung,
        zeilen.map(({ name, pfad, befehl, konto }) => ({
          name: name.trim(),
          pfad: pfad.trim(),
          befehl: befehl.trim(),
          ...(konto ? { konto } : {}),
        })),
      );
      setZeilen(res.projekte.map(neueZeile));
      setOk(true);
      onGespeichert();
      window.dispatchEvent(new CustomEvent("projekte:changed"));
    } catch (err) {
      setFehler(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  const feld =
    "min-w-0 rounded border border-slate-300 px-1.5 py-1 font-mono text-[11px] dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100";
  return (
    <div className="ml-2 border-l border-slate-200 pl-2 dark:border-slate-700">
      <button
        onClick={() => setAuf((a) => !a)}
        data-test={`projekte-editor-${verbindung}`}
        className="text-[11px] text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
      >
        {auf ? "▾" : "▸"} 📁 {t("Projekte")} ({zeilen.length})
      </button>
      {auf && (
        <div className="mb-2 mt-1 space-y-1">
          {zeilen.map((z) => (
            <div key={z.id} className="grid grid-cols-[6rem_1fr_1fr_5.5rem_auto] items-center gap-1">
              <input defaultValue={z.name} onChange={setze(z.id, "name")} placeholder={t("Name")} className={feld} />
              <input defaultValue={z.pfad} onChange={setze(z.id, "pfad")} placeholder={t("Pfad auf dem Zielrechner")} className={feld} />
              <input defaultValue={z.befehl} onChange={setze(z.id, "befehl")} placeholder={t("Startbefehl")} className={feld} />
              {/* F14: Claude-Konto dieses Projekts, leer = wie der Agent */}
              <select
                value={z.konto}
                onChange={setze(z.id, "konto")}
                title={t("Claude-Konto dieses Projekts")}
                className={feld}
                data-projekt-konto={z.name}
              >
                <option value="">{t("wie Agent")}</option>
                {(konten || []).map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.name}
                  </option>
                ))}
              </select>
              <button
                onClick={() => entferne(z.id)}
                title={t("Projekt entfernen")}
                className="rounded px-1 text-slate-400 hover:bg-red-100 hover:text-red-600 dark:hover:bg-red-950 dark:hover:text-red-400"
              >
                🗑
              </button>
            </div>
          ))}
          <div className="flex items-center gap-2">
            <button
              onClick={() => setZeilen((z) => [...z, neueZeile()])}
              className="rounded border border-slate-300 px-1.5 py-0.5 text-[11px] text-slate-500 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-800"
            >
              {t("+ Projekt")}
            </button>
            <button
              onClick={speichern}
              disabled={busy}
              className="rounded bg-blue-600 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-blue-700 disabled:opacity-40"
            >
              {busy ? t("speichert…") : ok ? t("gespeichert ✓") : t("Speichern")}
            </button>
            {fehler && <span className="text-[11px] text-red-600 dark:text-red-400">{fehler}</span>}
          </div>
        </div>
      )}
    </div>
  );
}

// Container-Schalter je Verbindung (Issue #49): Docker / Proxmox. Wirkt sofort;
// "container:changed" lässt App.jsx das Container-Fenster ein-/ausblenden.
function ContainerHaken({ verbindung, schalter, onGeaendert }) {
  const [fehler, setFehler] = useState(null);
  const s = schalter || { docker: false, proxmox: false };
  const umschalten = async (art) => {
    setFehler(null);
    try {
      await setContainerSchalter(verbindung, { [art]: !s[art] });
      onGeaendert();
      window.dispatchEvent(new Event("container:changed"));
    } catch (e) {
      setFehler(String(e.message || e));
    }
  };
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500 dark:text-slate-400" data-container-haken={verbindung}>
      <span>{t("Container-Fenster:")}</span>
      <label className="flex cursor-pointer items-center gap-1">
        <input type="checkbox" checked={s.docker} onChange={() => umschalten("docker")} />
        {t("Docker")}
      </label>
      <label className="flex cursor-pointer items-center gap-1" title={t("LXC-Container mit Shell/Dateien/Logs, VMs nur zur Ansicht; braucht root bzw. sudo für pct/qm")}>
        <input type="checkbox" checked={s.proxmox} onChange={() => umschalten("proxmox")} />
        {t("Proxmox")}
      </label>
      {fehler && <span className="text-red-600 dark:text-red-400">{fehler}</span>}
    </div>
  );
}

export default function ConnectionsModal({ onClose }) {
  const [connections, setConnections] = useState([]);
  const [result, setResult] = useState(null); // {name, public_key, setup_command}
  const [error, setError] = useState(null);
  // Assistent (Issue #79): null = zu, {name: null} = neue Maschine,
  // {name} = bestehende prüfen / reparieren
  const [assistent, setAssistent] = useState(null);
  const [projekte, setProjekte] = useState(null); // null = noch nicht geladen
  const [konten, setKonten] = useState([]); // F14: Auswahl je Projekt
  const [cSchalter, setCSchalter] = useState(null);
  const loadSchalter = () =>
    getContainerSchalter()
      .then((d) => setCSchalter(d.schalter || {}))
      .catch(() => setCSchalter({}));

  const load = () =>
    getConnections()
      .then((d) => setConnections(d.connections))
      .catch(() => setConnections([]));
  const loadProjekte = () =>
    Promise.all([getProjekte(), getKonten().catch(() => ({ konten: [] }))])
      .then(([d, k]) => {
        setKonten(k.konten || []);
        setProjekte(d.projekte || {});
      })
      .catch(() => setProjekte({}));
  useEffect(() => {
    load();
    loadProjekte();
    loadSchalter();
  }, []);

  async function onDelete(c) {
    if (
      !(await bestaetigen({
        title: t("Verbindung löschen"),
        text: t("Verbindung „{0}“ löschen (samt Schlüssel)?", c.name),
        ok: t("Löschen"),
        danger: true,
      }))
    )
      return;
    setError(null);
    try {
      await deleteConnection(c.name);
      load();
      notifyChanged();
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  async function showKey(c) {
    setError(null);
    try {
      setResult(await getConnectionPubkey(c.name));
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  // Der Assistent ersetzt den Dialog, solange er offen ist — zwei Dialoge
  // übereinander wären am Handy nicht bedienbar.
  if (assistent)
    return (
      <EinrichtungsAssistent
        name={assistent.name}
        onGeaendert={() => {
          load();
          notifyChanged();
        }}
        onClose={() => {
          setAssistent(null);
          load();
          loadSchalter();
        }}
      />
    );

  return (
    <Modal title={t("SSH-Verbindungen")} onClose={onClose}>
      <div className="space-y-4 text-sm">
        <div>
          <div className="mb-1 text-xs font-semibold text-slate-500 dark:text-slate-400">
            {t("Vorhanden")}
          </div>
          {connections.length === 0 && (
            <p className="text-xs text-slate-400">{t("keine Verbindungen")}</p>
          )}
          {connections.length > 0 && (
            <p className="mb-1 text-[11px] text-slate-400">
              {t("Projekt-Terminals: je Projekt eine dauerhafte Claude-Code-Sitzung (tmux) im Projektordner — Knopf 📁 in der Terminal-Leiste.")}
            </p>
          )}
          {connections.map((c) => (
            <div key={c.name} className="border-b border-slate-100 py-1 text-xs dark:border-slate-800">
            <div className="flex items-center gap-2">
              <span className="font-mono font-medium">{c.name}</span>
              <span className="min-w-0 flex-1 truncate text-slate-400">
                {c.typ === "token" ? t("meldet sich selbst (Token)") : `${c.user}@${c.host}:${c.port}`}
              </span>
              <button
                onClick={() => setAssistent({ name: c.name })}
                title={t("Einrichtung prüfen / reparieren")}
                data-einrichten={c.name}
                className="shrink-0 rounded border border-slate-300 px-1.5 py-0.5 text-slate-500 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-800"
              >
                🧭
              </button>
              {c.source === "ui" ? (
                <>
                  {c.typ !== "token" && (
                  <button
                    onClick={() => showKey(c)}
                    title={t("Public Key / Einrichtungsbefehl anzeigen")}
                    className="shrink-0 rounded border border-slate-300 px-1.5 py-0.5 text-slate-500 hover:bg-slate-100 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-800"
                  >
                    {t("Key")}
                  </button>
                  )}
                  <button
                    onClick={() => onDelete(c)}
                    title={t("Verbindung löschen")}
                    className="shrink-0 rounded px-1 py-0.5 text-slate-400 hover:bg-red-100 hover:text-red-600 dark:hover:bg-red-950 dark:hover:text-red-400"
                  >
                    🗑
                  </button>
                </>
              ) : (
                <span
                  title={t("in agents.yaml gepflegt — dort von Hand ändern")}
                  className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                >
                  agents.yaml
                </span>
              )}
            </div>
            {cSchalter && c.typ !== "token" && (
              <ContainerHaken verbindung={c.name} schalter={cSchalter[c.name]} onGeaendert={loadSchalter} />
            )}
            {projekte && c.typ !== "token" && (
              <ProjekteEditor
                verbindung={c.name}
                projekte={projekte[c.name] || []}
                konten={konten}
                onGespeichert={loadProjekte}
              />
            )}
            </div>
          ))}
        </div>

        {result && <SetupHint result={result} />}
        {error && (
          <p className="rounded bg-red-100 px-2 py-1.5 text-xs text-red-700 dark:bg-red-950 dark:text-red-300">
            {error}
          </p>
        )}

        <div>
          <button
            onClick={() => setAssistent({ name: null })}
            data-neue-maschine
            className="rounded bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-700"
          >
            ＋ {t("Neue Maschine einrichten")}
          </button>
          <p className="mt-1 text-[11px] text-slate-400">
            {t("Schritt für Schritt: Schlüssel, Host-Key, Prüfungen, MCP-Kanal, Inbox-Wache und eine Testnachricht.")}
          </p>
        </div>
      </div>
    </Modal>
  );
}
