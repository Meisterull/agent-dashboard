import { useEffect, useState } from "react";
import Modal from "./Modal";
import { bestaetigen, melden } from "./Dialog";
import { deleteRolle, getRolle, getRollen, saveRolle } from "../api";
import { EFFORT_STUFEN, effortAusText, setzeEffort } from "../rollenText";
import { t } from "../sprache";

// Rollen für Task-Läufe (Dashboard-Paket St.1): eine Rolle ist eine
// Markdown-Datei (config/rollen/<name>.md) mit Frontmatter (beschreibung,
// optional permission_mode/allowed_tools, model, effort) und dem
// Rollen-Prompt darunter. Die Reasoning-Stufe (Issue #72) lässt sich über den
// Schalter am Editor setzen — er ändert nur die `effort:`-Zeile im Kopf.
// „Aus Vorlage anlegen" füllt den Editor mit einem Vorschlag; aktiv wird
// eine Rolle erst mit „Speichern".
//
// Review 02.09. (P0-4): Der Text lebt im STATE und wird per defaultValue +
// key-Remount ins textarea gemountet — die frühere imperative Ref-Zuweisung
// lief ins Leere, solange das Feld noch nicht im DOM war: erste Auswahl
// zeigte ein leeres Feld, und „Speichern" überschrieb die Rollen-Datei mit
// Leertext. defaultValue statt value zugleich wegen der GBoard-Regel
// (kontrollierte Text-Inputs verdoppeln Android-Wortvorschläge, s. Chat.jsx).

const VORLAGE = `---
beschreibung: Wofür diese Rolle ist (ein Satz)
# Modell und Reasoning-Stufe dieser Rolle (optional):
# model: sonnet
# effort: medium
# Rechte wirken als SCHNITTMENGE mit agents.yaml — nur einschränken:
# permission_mode: default
# allowed_tools: []
---

Du arbeitest in einer besonderen Rolle. Beschreibe hier, worauf der Lauf
achten soll.
`;

const NAME_RE = /^[a-z0-9][a-z0-9_-]{0,63}$/;
// Kurze Beschriftungen: am Handy stehen alle fünf Stufen in EINER Zeile.
const STUFE_KURZ = { low: "low", medium: "med", high: "high", xhigh: "xhigh", max: "max" };

export default function RollenDialog({ onClose }) {
  const [rollen, setRollen] = useState(null); // null = lädt
  const [vorlagen, setVorlagen] = useState([]); // Vorschläge (Issue #72)
  const [name, setName] = useState(null); // ausgewählte Rolle
  const [text, setText] = useState(""); // Editor-Inhalt (Quelle der Wahrheit)
  const [version, setVersion] = useState(0); // remountet textarea/Eingabe
  const [neu, setNeu] = useState(""); // Spiegel des "Neue Rolle"-Felds
  const [laedt, setLaedt] = useState(false);
  const [speichert, setSpeichert] = useState(false);

  const liste = async () => {
    try {
      const d = await getRollen();
      setRollen(d.rollen);
      setVorlagen(d.vorlagen || []);
    } catch (e) {
      setRollen([]);
      melden({ title: t("Fehler"), text: t("Laden fehlgeschlagen: {0}", e.message) });
    }
  };
  useEffect(() => {
    liste();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const auswaehlen = async (n) => {
    setLaedt(true);
    try {
      const d = await getRolle(n);
      setName(n);
      setText(d.text);
      setVersion((v) => v + 1);
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Laden fehlgeschlagen: {0}", e.message) });
    } finally {
      setLaedt(false);
    }
  };

  const anlegen = () => {
    const n = neu.trim().toLowerCase();
    if (!NAME_RE.test(n)) {
      melden({ title: t("Rollen"), text: t("Ungültiger Name — erlaubt: kleinbuchstaben, ziffern, - und _") });
      return;
    }
    setName(n);
    setText(VORLAGE);
    setNeu("");
    setVersion((v) => v + 1); // remountet auch das (uncontrolled) Namensfeld
  };

  // Vorlage in den Editor legen — gespeichert (und damit wählbar) wird sie
  // erst über „Speichern".
  const ausVorlage = (v) => {
    setName(v.name);
    setText(v.text);
    setVersion((x) => x + 1);
  };

  // Stufen-Schalter: ändert nur die effort-Zeile im Kopf; dieselbe Stufe
  // noch einmal nimmt sie wieder heraus.
  const stufe = effortAusText(text);
  const setzeStufe = (s) => {
    setText((alt) => setzeEffort(alt, s === effortAusText(alt) ? null : s));
    setVersion((x) => x + 1); // textarea ist uncontrolled → neu mounten
  };

  const speichern = async () => {
    if (!name) return;
    if (!text.trim()) {
      // P0-4: nie still eine Rollen-Datei mit Leertext überschreiben.
      melden({ title: t("Rollen"), text: t("Leerer Text wird nicht gespeichert — zum Entfernen die Rolle löschen.") });
      return;
    }
    setSpeichert(true);
    try {
      await saveRolle(name, text);
      await liste();
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Speichern fehlgeschlagen: {0}", e.message) });
    } finally {
      setSpeichert(false);
    }
  };

  const loeschen = async (n) => {
    if (
      !(await bestaetigen({
        title: t("Rolle löschen"),
        text: t("Rolle „{0}“ endgültig löschen?", n),
        ok: t("Löschen"),
        danger: true,
      }))
    )
      return;
    try {
      await deleteRolle(n);
      if (name === n) {
        setName(null);
        setText("");
      }
      await liste();
    } catch (e) {
      melden({ title: t("Fehler"), text: t("Löschen fehlgeschlagen: {0}", e.message) });
    }
  };

  const gespeichertVorhanden = (rollen || []).some((r) => r.name === name);

  return (
    <Modal title={t("Rollen")} onClose={onClose}>
      <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
        {t(
          "Eine Rolle gibt einem Task-Lauf einen Prompt und kann seine Rechte einschränken — als Schnittmenge mit agents.yaml, nie erweiternd.",
        )}
      </p>
      <div className="flex gap-2">
        <input
          key={`neu:${version}`}
          defaultValue=""
          maxLength={64}
          onChange={(e) => setNeu(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && anlegen()}
          placeholder={t("neue-rolle (kleinbuchstaben, - und _)")}
          className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1.5 font-mono text-sm dark:border-slate-600 dark:bg-slate-800"
        />
        <button
          onClick={anlegen}
          disabled={!neu.trim()}
          className="shrink-0 rounded bg-slate-800 px-3 py-1.5 text-sm text-white disabled:opacity-40 dark:bg-slate-700"
        >
          {t("Anlegen")}
        </button>
      </div>

      {vorlagen.some((v) => !(rollen || []).some((r) => r.name === v.name)) && (
        <div className="mt-2" data-rollen-vorlagen>
          <div className="mb-1 text-xs text-slate-500 dark:text-slate-400">{t("Aus Vorlage anlegen:")}</div>
          <div className="flex flex-wrap gap-1.5">
            {vorlagen
              .filter((v) => !(rollen || []).some((r) => r.name === v.name))
              .map((v) => (
                <button
                  key={v.name}
                  onClick={() => ausVorlage(v)}
                  title={`${v.beschreibung} — ${v.model} · ${v.effort}`}
                  className="rounded border border-slate-300 px-2 py-1 text-left text-xs hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
                >
                  <span className="font-mono">{v.name}</span>
                  <span className="ml-1 text-slate-400">
                    {v.model} · {v.effort}
                  </span>
                </button>
              ))}
          </div>
        </div>
      )}

      {rollen === null ? (
        <p className="mt-4 text-sm text-slate-400">{t("lädt…")}</p>
      ) : rollen.length === 0 && !name ? (
        <p className="mt-4 text-sm text-slate-500 dark:text-slate-400">
          {t("Noch keine Rolle angelegt — oben einen Namen vergeben, die Vorlage ist vorausgefüllt.")}
        </p>
      ) : (
        <ul className="mt-3 flex flex-col gap-1.5">
          {rollen.map((r) => (
            <li
              key={r.name}
              className={`flex items-center gap-2 rounded border px-2.5 py-1.5 ${
                r.name === name
                  ? "border-blue-400 dark:border-blue-600"
                  : "border-slate-200 dark:border-slate-700"
              }`}
            >
              <button onClick={() => auswaehlen(r.name)} className="min-w-0 flex-1 text-left">
                <div className="truncate font-mono text-sm">{r.name}</div>
                <div className="truncate text-xs text-slate-500 dark:text-slate-400">
                  {r.fehler
                    ? t("Datei fehlerhaft: {0}", r.fehler)
                    : r.beschreibung || t("ohne Beschreibung")}
                  {(r.model || r.effort) && !r.fehler && (
                    <span className="ml-1 font-mono text-slate-400">
                      · {[r.model, r.effort].filter(Boolean).join(" · ")}
                    </span>
                  )}
                  {(r.permission_mode || r.allowed_tools) && !r.fehler && (
                    <span className="ml-1 text-indigo-500 dark:text-indigo-400">
                      · {t("schränkt Rechte ein")}
                    </span>
                  )}
                </div>
              </button>
              <button
                onClick={() => loeschen(r.name)}
                title={t("Rolle „{0}“ endgültig löschen?", r.name)}
                className="shrink-0 rounded px-1.5 py-1 text-xs text-slate-400 hover:text-red-600"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}

      {name && (
        <div className="mt-3">
          <div className="mb-1 flex items-center gap-2">
            <span className="font-mono text-sm">{name}</span>
            {!gespeichertVorhanden && (
              <span className="text-xs text-amber-600 dark:text-amber-400">{t("noch nicht gespeichert")}</span>
            )}
            <span className="flex-1" />
            <button
              onClick={speichern}
              disabled={speichert || laedt || !text.trim()}
              className="rounded bg-blue-600 px-3 py-1 text-sm font-medium text-white disabled:opacity-40 hover:bg-blue-700"
            >
              {speichert ? "…" : t("Speichern")}
            </button>
          </div>
          {/* Reasoning-Stufe (Issue #72): fünf Stufen, einzeilig auch am Handy */}
          <div className="mb-1 flex items-center gap-2" data-rollen-effort>
            <span className="shrink-0 text-xs text-slate-500 dark:text-slate-400">{t("Reasoning")}</span>
            <span className="inline-flex min-w-0 overflow-hidden rounded border border-slate-300 dark:border-slate-600">
              {EFFORT_STUFEN.map((s) => (
                <button
                  key={s}
                  type="button"
                  aria-pressed={stufe === s}
                  onClick={() => setzeStufe(s)}
                  title={s}
                  className={`px-2 py-1 text-xs ${
                    stufe === s
                      ? "bg-sky-600 text-white"
                      : "bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
                  }`}
                >
                  {STUFE_KURZ[s]}
                </button>
              ))}
            </span>
          </div>
          <p className="mb-1 text-[11px] text-slate-400">
            {t("Höhere Stufe = gründlicher, kostet aber mehr Tokens. low: Doku, Zusammenfassungen · medium: Routine · high: Features, Bugfixes · xhigh/max: Fehlersuche, Architektur. Ohne Stufe gilt die des Agenten bzw. der Maschine.")}
          </p>
          <textarea
            key={`${name}:${version}`}
            defaultValue={text}
            onChange={(e) => setText(e.target.value)}
            rows={12}
            spellCheck={false}
            className="w-full rounded border border-slate-300 p-2 font-mono text-xs leading-snug dark:border-slate-600 dark:bg-slate-900"
          />
        </div>
      )}
    </Modal>
  );
}
