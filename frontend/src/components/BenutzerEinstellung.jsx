import { useEffect, useState } from "react";
import { t } from "../sprache";
import { benutzerAendern, benutzerLoeschen, benutzerNeu, getBenutzer } from "../api";
import { bestaetigen } from "./Dialog";

// Gast-Benutzer (25.12.2026, app/benutzer.py): eigener Name + Passwort, sieht
// nur die angehakten Projekte (Terminal + Dateien). Jeder Gast arbeitet als
// eigener Linux-Benutzer auf der Maschine — die Zeile zum Einrichten (sudo)
// zeigt der Dialog, sobald Projekte angehakt sind. Felder uncontrolled (GBoard).
export default function BenutzerEinstellung() {
  const [stand, setStand] = useState(null);
  const [meldung, setMeldung] = useState(null);
  const [busy, setBusy] = useState(false);
  const [neu, setNeu] = useState({ name: "", passwort: "", quelle: "", konto: "" });
  const [kopiert, setKopiert] = useState(null);

  const laden = () =>
    getBenutzer()
      .then((d) => {
        setStand(d);
        setNeu((n) => ({ ...n, quelle: n.quelle || d.quellen[0]?.name || "" }));
      })
      .catch((e) => setMeldung({ fehler: String(e.message || e) }));
  useEffect(() => {
    laden();
  }, []);

  const tu = async (fn) => {
    setBusy(true);
    setMeldung(null);
    try {
      await fn();
      await laden();
    } catch (e) {
      setMeldung({ fehler: String(e.message || e) });
    } finally {
      setBusy(false);
    }
  };

  if (!stand) return meldung ? <p className="text-xs text-red-600">{meldung.fehler}</p> : null;
  const feld = "min-w-0 rounded border border-slate-300 px-2 py-1.5 text-xs dark:border-slate-600 dark:bg-slate-800";
  const projekteVon = (quelle) => stand.quellen.find((q) => q.name === quelle)?.projekte || [];

  const anlegen = () =>
    tu(async () => {
      await benutzerNeu({ ...neu, name: neu.name.trim() });
      setNeu((n) => ({ ...n, name: "", passwort: "" }));
      document.querySelectorAll("[data-benutzer-neu] input").forEach((i) => (i.value = ""));
    });

  // writeText scheitert am Handy gern (Berechtigung, Fokus im Dialog) — dann
  // über ein unsichtbares Textfeld (wie copyFallback in Terminal.jsx).
  const kopieren = async (text, name) => {
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, text.length);
      try {
        ok = document.execCommand("copy");
      } catch {
        ok = false;
      }
      ta.remove();
    }
    setKopiert(ok ? name : `!${name}`);
    setTimeout(() => setKopiert(null), 2500);
  };

  return (
    <div data-benutzer-einstellung>
      <span className="mb-1 block font-medium text-slate-600 dark:text-slate-300">{t("Benutzer")}</span>
      <p className="mb-2 text-xs text-slate-400">
        {t("Gäste melden sich mit Name und Passwort an und sehen nur die angehakten Projekte — Terminal und Dateien, sonst nichts. Jeder Gast arbeitet auf der Maschine als eigener Linux-Benutzer; die Zeile zum Einrichten führst du dort einmal mit sudo aus (und nach neuen Freigaben noch einmal).")}
      </p>

      <div className="space-y-2">
        {stand.benutzer.map((b) => (
          <div key={b.name} data-benutzer={b.name} className="rounded border border-slate-200 p-2 text-xs dark:border-slate-700">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{b.name}</span>
              <span className="text-slate-400">
                {b.linux}@{b.quelle} · {stand.konten.find((k) => k.id === b.konto)?.name || t("Konto 1")}
              </span>
              <span className="flex-1" />
              <label className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={b.an}
                  disabled={busy}
                  onChange={(e) => tu(() => benutzerAendern(b.name, { an: e.target.checked }))}
                />
                {t("aktiv")}
              </label>
              <button
                type="button"
                disabled={busy}
                data-benutzer-loeschen
                onClick={async () => {
                  if (
                    await bestaetigen({
                      title: t("Benutzer löschen"),
                      text: t("„{0}“ und die Verbindung {1} werden entfernt, offene Terminals beendet. Der Linux-Benutzer {2} bleibt auf der Maschine (ohne Schlüssel kommt dort niemand mehr herein).", b.name, b.verbindung, b.linux),
                      ok: t("Löschen"),
                    })
                  )
                    tu(() => benutzerLoeschen(b.name));
                }}
                className="rounded px-1.5 py-0.5 text-red-600 hover:bg-red-50 disabled:opacity-40 dark:hover:bg-red-950"
              >
                {t("löschen")}
              </button>
            </div>
            <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
              {projekteVon(b.quelle).map((p) => (
                <label key={p} className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    data-freigabe={p}
                    checked={b.projekte.includes(p)}
                    disabled={busy}
                    onChange={(e) =>
                      tu(() =>
                        benutzerAendern(b.name, {
                          projekte: e.target.checked
                            ? [...b.projekte, p]
                            : b.projekte.filter((x) => x !== p),
                        }),
                      )
                    }
                  />
                  {p}
                </label>
              ))}
            </div>
            {b.eigene?.length > 0 && (
              <div data-eigene={b.name} className="mt-1 text-slate-400">
                {t("Eigene Projekte (in ihrem Home):")} {b.eigene.join(", ")}
              </div>
            )}
            <div className="mt-1 flex gap-1">
              <input
                type="password"
                autoComplete="new-password"
                placeholder={t("neues Passwort")}
                data-passwort={b.name}
                className={`${feld} flex-1`}
              />
              <button
                type="button"
                disabled={busy}
                onClick={(e) => {
                  const feldEl = e.currentTarget.previousSibling;
                  const pw = feldEl.value;
                  tu(async () => {
                    await benutzerAendern(b.name, { passwort: pw });
                    feldEl.value = "";
                    setMeldung({ ok: t("Passwort von {0} geändert — alte Anmeldungen gelten nicht mehr.", b.name) });
                  });
                }}
                className="rounded border border-slate-300 px-2 text-xs dark:border-slate-600"
              >
                {t("setzen")}
              </button>
              <button
                type="button"
                title={t("Claude-Anmeldung für {0} (einmal, im Terminal)", b.name)}
                onClick={() =>
                  window.dispatchEvent(
                    new CustomEvent("terminal:oeffnen", {
                      detail: { name: b.verbindung, sid: `k:${b.konto || "konto1"}` },
                    }),
                  )
                }
                className="rounded border border-slate-300 px-2 text-xs dark:border-slate-600"
              >
                {t("Claude anmelden")}
              </button>
            </div>
            {b.befehl && b.projekte.length > 0 && (
              <div className="mt-1">
                <div className="flex items-center gap-1 text-slate-400">
                  {t("Auf {0} einmal ausführen:", b.quelle)}
                  <button type="button" onClick={() => kopieren(b.befehl, b.name)} className="rounded px-1 hover:bg-slate-100 dark:hover:bg-slate-800">
                    {kopiert === b.name ? "✓" : kopiert === `!${b.name}` ? t("bitte lange drücken und markieren") : "⧉"}
                  </button>
                </div>
                <code data-befehl={b.name} className="block select-all break-all rounded bg-slate-100 p-1 font-mono text-[10px] dark:bg-slate-800">
                  {b.befehl}
                </code>
              </div>
            )}
          </div>
        ))}
      </div>

      {stand.quellen.length > 0 ? (
        <div data-benutzer-neu className="mt-2 grid grid-cols-2 gap-1 sm:grid-cols-[1fr_1fr_1fr_1fr_auto]">
          <input
            placeholder={t("Name (klein, z. B. erika)")}
            autoComplete="off"
            onChange={(e) => setNeu((n) => ({ ...n, name: e.target.value }))}
            className={feld}
          />
          <input
            type="password"
            autoComplete="new-password"
            placeholder={t("Passwort (≥ 8 Zeichen)")}
            onChange={(e) => setNeu((n) => ({ ...n, passwort: e.target.value }))}
            className={feld}
          />
          <select value={neu.quelle} onChange={(e) => setNeu((n) => ({ ...n, quelle: e.target.value }))} className={feld} aria-label={t("Maschine")}>
            {stand.quellen.map((q) => (
              <option key={q.name} value={q.name}>{q.name}</option>
            ))}
          </select>
          <select value={neu.konto} onChange={(e) => setNeu((n) => ({ ...n, konto: e.target.value }))} className={feld} aria-label={t("Claude-Konto")}>
            <option value="">{t("Konto 1")}</option>
            {stand.konten.filter((k) => k.id !== "konto1").map((k) => (
              <option key={k.id} value={k.id}>{k.name}</option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !neu.name.trim() || neu.passwort.length < 8}
            onClick={anlegen}
            className="col-span-2 rounded bg-blue-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40 sm:col-span-1"
          >
            {t("Gast anlegen")}
          </button>
        </div>
      ) : (
        <p className="mt-2 text-xs text-slate-400">{t("Erst eine SSH-Verbindung mit Projekt-Terminals anlegen.")}</p>
      )}
      {meldung?.fehler && <p className="mt-1 text-xs text-red-600 dark:text-red-400">{meldung.fehler}</p>}
      {meldung?.ok && <p className="mt-1 text-xs text-emerald-600 dark:text-emerald-400">{meldung.ok}</p>}
    </div>
  );
}
