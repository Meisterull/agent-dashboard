import { useEffect, useRef, useState } from "react";
import {
  getProjekte, getSkills, skillDatei, skillDateiLoeschen, skillDateiSpeichern, skillInProjekt,
  skillLoeschen, skillNeu, skillsAbgleich, skillsFremde, skillsImport, skillsUebernehmen,
} from "../api";
import { t } from "../sprache";
import Modal from "./Modal";
import { bestaetigen, melden, nachfragen, waehlen } from "./Dialog";

// Einstellungen → Skills (27.12.2026, Stufe B, app/skills.py): EINE
// Bibliothek, die das Dashboard auf jede deiner Maschinen nach
// ~/.claude/skills/ verteilt (beim Speichern sofort, sonst alle 10 min).
// Ein CLAUDE-md-block.md im Skill landet als markierter Block in der
// globalen CLAUDE.md jeder Maschine — gilt dann in JEDER Sitzung.

const BLOCK = "CLAUDE-md-block.md";
const knopf =
  "rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-40 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-800";

function Stand({ stand, maschinen, name }) {
  return (
    <span className="flex flex-wrap gap-1" data-skill-stand={name}>
      {maschinen.map((m) => {
        const s = stand[m.name];
        const konflikt = s?.konflikte?.includes(name);
        const fehler = s?.fehler?.some((f) => f.startsWith(name + ":") || f.startsWith("nicht erreichbar"));
        const zeichen = !s ? "…" : konflikt ? "⚠" : fehler ? "✕" : "✓";
        const farbe = !s ? "text-slate-400" : konflikt || fehler ? "text-amber-600" : "text-emerald-600";
        const titel = !s
          ? t("noch nicht abgeglichen")
          : konflikt
            ? t("Auf {0} liegt ein eigener Skill gleichen Namens — er bleibt unangetastet.", m.name)
            : fehler
              ? (s.fehler || []).join(" · ")
              : t("aktuell auf {0}", m.name);
        return (
          <span key={m.name} title={titel} className={`rounded bg-slate-100 px-1 text-[11px] dark:bg-slate-800 ${farbe}`}>
            {zeichen} {m.name}
          </span>
        );
      })}
    </span>
  );
}

function Editor({ skill, onClose, onGeaendert }) {
  const schreibgeschuetzt = skill.quelle === "dashboard";
  const [dateien, setDateien] = useState(skill.dateien);
  const [pfad, setPfad] = useState("SKILL.md");
  const [text, setText] = useState(null);
  const [geaendert, setGeaendert] = useState(false);
  const [fehler, setFehler] = useState(null);
  const [speichert, setSpeichert] = useState(false);
  const feld = useRef(null);

  useEffect(() => {
    setText(null);
    setFehler(null);
    setGeaendert(false);
    if (!dateien.includes(pfad)) {
      setText("");
      return;
    }
    skillDatei(skill.name, pfad).then((d) => setText(d.text)).catch((e) => setFehler(e.message));
  }, [pfad]);

  const wechseln = async (neu) => {
    if (geaendert && !(await bestaetigen({ title: t("Ungespeichert"), text: t("Änderungen an {0} verwerfen?", pfad), danger: true }))) return;
    setPfad(neu);
  };
  const speichern = async () => {
    setSpeichert(true);
    setFehler(null);
    try {
      const e = await skillDateiSpeichern(skill.name, pfad, feld.current?.value ?? text ?? "");
      setDateien(e.dateien);
      setGeaendert(false);
      onGeaendert();
    } catch (e) {
      setFehler(e.message);
    } finally {
      setSpeichert(false);
    }
  };
  const neueDatei = async () => {
    const n = await nachfragen({
      title: t("Neue Datei"),
      text: t("Pfad im Skill, z. B. scripts/pruefe.py oder referenz.md. „{0}“ = Regeln, die immer gelten (globale CLAUDE.md).", BLOCK),
      label: t("Pfad"),
    });
    if (!n) return;
    setDateien((d) => (d.includes(n) ? d : [...d, n].sort()));
    setPfad(n);
  };
  const dateiWeg = async () => {
    if (!(await bestaetigen({ title: t("Datei löschen"), text: t("{0} aus dem Skill löschen?", pfad), danger: true }))) return;
    try {
      const e = await skillDateiLoeschen(skill.name, pfad);
      setDateien(e.dateien);
      setPfad("SKILL.md");
      onGeaendert();
    } catch (e) {
      setFehler(e.message);
    }
  };

  return (
    <Modal title={`🧩 ${skill.name}`} onClose={onClose} wide>
      <div data-skill-editor className="flex flex-col gap-2 md:flex-row">
        <div className="flex shrink-0 flex-wrap gap-1 md:w-48 md:flex-col">
          {dateien.map((d) => (
            <button
              key={d}
              data-skill-datei={d}
              onClick={() => wechseln(d)}
              className={`truncate rounded px-2 py-1 text-left font-mono text-xs ${
                d === pfad ? "bg-sky-100 text-sky-800 dark:bg-sky-900 dark:text-sky-200" : "hover:bg-slate-100 dark:hover:bg-slate-800"
              }`}
              title={d === BLOCK ? t("Gilt immer: kommt in die globale CLAUDE.md jeder Maschine") : d}
            >
              {d === BLOCK ? "📌 " : ""}
              {d}
            </button>
          ))}
          {!schreibgeschuetzt && (
            <button onClick={neueDatei} data-skill-neue-datei className={knopf}>
              + {t("Datei")}
            </button>
          )}
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          {text === null && !fehler ? (
            <div className="text-xs text-slate-400">{t("lädt…")}</div>
          ) : (
            <textarea
              key={pfad}
              ref={feld}
              defaultValue={text ?? ""}
              readOnly={schreibgeschuetzt}
              onChange={() => setGeaendert(true)}
              spellCheck={false}
              data-skill-text
              className="h-[55dvh] w-full resize-none rounded border border-slate-300 p-2 font-mono text-xs dark:border-slate-600 dark:bg-slate-900"
            />
          )}
          {fehler && <p className="text-xs text-red-600">{fehler}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {schreibgeschuetzt ? (
              <span className="text-xs text-slate-400">{t("Gehört zum Dashboard (Repo) — hier nur zum Lesen.")}</span>
            ) : (
              <>
                <button onClick={speichern} disabled={speichert} data-skill-speichern
                  className="rounded bg-blue-600 px-3 py-1 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40">
                  {speichert ? t("speichert…") : t("Speichern")}
                </button>
                {pfad !== "SKILL.md" && dateien.includes(pfad) && (
                  <button onClick={dateiWeg} className={`${knopf} hover:!text-red-600`}>{t("Datei löschen")}</button>
                )}
                <span className="text-xs text-slate-400">
                  {pfad === BLOCK
                    ? t("Dieser Block steht danach in JEDER Claude-Sitzung auf allen Maschinen.")
                    : t("Wird beim Speichern sofort auf alle Maschinen verteilt.")}
                </span>
              </>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

export default function SkillsEinstellung() {
  const [d, setD] = useState(null);
  const [fehler, setFehler] = useState(null);
  const [offen, setOffen] = useState(null); // Skill im Editor
  const [laeuft, setLaeuft] = useState(false);
  const datei = useRef(null);

  const laden = () => getSkills().then(setD).catch((e) => setFehler(e.message));
  useEffect(() => {
    laden();
  }, []);

  const mitFehler = async (fn) => {
    setFehler(null);
    try {
      await fn();
    } catch (e) {
      setFehler(e.message);
    }
    laden();
  };

  const neu = () =>
    mitFehler(async () => {
      const name = await nachfragen({ title: t("Neuer Skill"), label: t("Name (klein, mit Bindestrich, z. B. rueckfragen-buendeln)") });
      if (!name) return;
      const beschreibung = await nachfragen({
        title: t("Wann soll Claude ihn benutzen?"),
        text: t("Diese Beschreibung liest Claude, um zu entscheiden, ob der Skill gerade passt."),
        label: t("Beschreibung"),
      });
      if (!beschreibung) return;
      const e = await skillNeu(name.trim(), beschreibung);
      setOffen(e);
    });

  const importieren = (f) =>
    mitFehler(async () => {
      try {
        await skillsImport(f);
      } catch (e) {
        if (!/gibt es schon/.test(e.message)) throw e;
        if (!(await bestaetigen({ title: t("Skill ersetzen?"), text: e.message, ok: t("Ersetzen"), danger: true }))) return;
        await skillsImport(f, true);
      }
    });

  const uebernehmen = () =>
    mitFehler(async () => {
      const maschinen = d?.maschinen || [];
      const m = maschinen.length === 1 ? maschinen[0].name : await waehlen({
        title: t("Von welcher Maschine?"), text: t("Skills, die dort liegen, aber noch nicht in der Bibliothek stehen."),
        optionen: maschinen.map((x) => ({ wert: x.name, label: x.name })),
      });
      if (!m) return;
      setLaeuft(true);
      const { skills } = await skillsFremde(m).finally(() => setLaeuft(false));
      if (!skills.length) {
        await melden({ title: t("Nichts zu übernehmen"), text: t("Auf {0} liegen keine Skills außerhalb der Bibliothek.", m) });
        return;
      }
      const namen = [];
      for (const s of skills) {
        const ja = await bestaetigen({
          title: t("„{0}“ übernehmen?", s.name), text: s.description || "",
          ok: t("Übernehmen"),
        });
        if (ja) namen.push(s.name);
      }
      if (namen.length) await skillsUebernehmen(m, namen);
    });

  const inProjekt = (s) =>
    mitFehler(async () => {
      const { projekte } = await getProjekte();
      const ziele = Object.entries(projekte || {}).flatMap(([v, ps]) => ps.map((p) => ({ v, p: p.name })));
      const wahl = await waehlen({
        title: t("In welches Projekt?"),
        text: t("Legt den Skill nach <projekt>/.claude/skills/{0}/ — gilt dann nur dort und wandert mit dem Repo. Ein vorhandener bleibt unangetastet.", s.name),
        optionen: ziele.map((z) => ({ wert: `${z.v}\u0000${z.p}`, label: `${z.p} — ${z.v}` })),
      });
      if (!wahl) return;
      const [v, p] = wahl.split("\u0000");
      const r = await skillInProjekt(s.name, v, p);
      await melden({ title: t("Kopiert"), text: r.ziel });
    });

  const weg = (s) =>
    mitFehler(async () => {
      if (!(await bestaetigen({
        title: t("Skill löschen"),
        text: t("„{0}“ aus der Bibliothek löschen? Er verschwindet beim nächsten Abgleich auch von allen Maschinen (nur, was das Dashboard dort hingelegt hat).", s.name),
        danger: true,
      }))) return;
      await skillLoeschen(s.name);
    });

  const verteilen = () =>
    mitFehler(async () => {
      setLaeuft(true);
      await skillsAbgleich().finally(() => setLaeuft(false));
    });

  const liste = d?.skills || [];
  return (
    <div data-einstellung-skills>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">🧩 {t("Skills (für alle Maschinen)")}</span>
      <p className="mb-2 text-xs text-slate-400">
        {t("Einmal hier pflegen, gilt für jede Claude-Sitzung auf deinen Maschinen (~/.claude/skills). Ein „{0}“ im Skill kommt als markierter Block in die globale CLAUDE.md — der Rest der Datei bleibt, wie er ist. Gäste bekommen nichts.", BLOCK)}
      </p>
      <div className="mb-2 flex flex-wrap gap-1">
        <button onClick={neu} data-skill-neu className={knopf}>+ {t("Neuer Skill")}</button>
        <button onClick={() => datei.current?.click()} data-skill-import className={knopf}>⤒ {t("ZIP importieren")}</button>
        <button onClick={uebernehmen} disabled={laeuft} data-skill-uebernehmen className={knopf}>⇠ {t("Von Maschine übernehmen")}</button>
        <a href="/api/skills/export" download className={knopf}>⤓ {t("Alle als ZIP")}</a>
        <button onClick={verteilen} disabled={laeuft} data-skill-verteilen className={knopf}>
          {laeuft ? t("läuft…") : "↻ " + t("Jetzt verteilen")}
        </button>
        <input
          ref={datei}
          type="file"
          accept=".zip,application/zip"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) importieren(f);
          }}
        />
      </div>
      {fehler && <p className="mb-2 text-xs text-red-600" data-skill-fehler>{fehler}</p>}
      {!d ? (
        <p className="text-xs text-slate-400">{t("lädt…")}</p>
      ) : liste.length === 0 ? (
        <p className="text-xs text-slate-400">{t("Noch keine Skills.")}</p>
      ) : (
        <div className="space-y-1">
          {liste.map((s) => (
            <div key={s.name} data-skill={s.name} className="rounded border border-slate-200 px-2 py-1.5 dark:border-slate-700">
              <div className="flex flex-wrap items-center gap-1">
                <button onClick={() => setOffen(s)} className="font-mono text-sm font-medium text-sky-700 hover:underline dark:text-sky-300">
                  {s.name}
                </button>
                {s.quelle === "dashboard" && (
                  <span className="rounded bg-slate-200 px-1 text-[10px] text-slate-600 dark:bg-slate-700 dark:text-slate-300">{t("Dashboard")}</span>
                )}
                {s.block && (
                  <span title={t("Hat Regeln für die globale CLAUDE.md")} className="rounded bg-amber-100 px-1 text-[10px] text-amber-800 dark:bg-amber-900 dark:text-amber-200">📌 CLAUDE.md</span>
                )}
                <span className="text-[11px] text-slate-400">{t("{0} Datei(en)", s.dateien.length)}</span>
                <span className="ml-auto flex gap-1">
                  <a href={`/api/skills/${encodeURIComponent(s.name)}/export`} download title={t("Als ZIP herunterladen (für claude.ai / Claude Desktop)")} className={knopf}>⤓</a>
                  <button onClick={() => inProjekt(s)} title={t("In ein Projekt kopieren")} className={knopf}>→ {t("Projekt")}</button>
                  {s.quelle !== "dashboard" && (
                    <button onClick={() => weg(s)} title={t("Löschen")} className={`${knopf} hover:!text-red-600`}>✕</button>
                  )}
                </span>
              </div>
              <div className="mt-0.5 line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{s.description}</div>
              <div className="mt-1"><Stand stand={d.stand || {}} maschinen={d.maschinen || []} name={s.name} /></div>
            </div>
          ))}
        </div>
      )}
      {offen && <Editor skill={offen} onClose={() => setOffen(null)} onGeaendert={laden} />}
    </div>
  );
}
