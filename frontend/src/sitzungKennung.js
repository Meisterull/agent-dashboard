// Kennung „was läuft" (Issue #75): aus dem, was eine Sitzung gemeldet hat,
// eine kurze Marke wie `opus·high` — für Agenten-Kopf und Terminal-Tab.
// Gibt es nichts Gemeldetes, gibt es KEINE Marke: das Dashboard zeigt dann
// „unbekannt" statt einer Vermutung. Reines Modul, geprüft in
// tests/test_kennung.mjs.

/** "claude-opus-5-5" → "opus"; ein Alias bleibt, Unbekanntes wird gekürzt. */
export function modellKurz(modell) {
  const name = String(modell || "").trim();
  if (!name) return "";
  const m = /^claude-([a-z]+)(?:-|$)/.exec(name);
  if (m) return m[1];
  return name.length > 16 ? `${name.slice(0, 15)}…` : name;
}

/** Marke einer Sitzung oder "" (nichts Brauchbares gemeldet). */
export function kennung(sitzung) {
  if (!sitzung) return "";
  const modell = modellKurz(sitzung.modell);
  const stufe = sitzung.effort || "";
  if (!modell && !stufe) return "";
  return [modell || "?", stufe].filter(Boolean).join("·");
}

/** Die gemeldete Sitzung zu einem Projekt-Terminal: gleicher Name oder ein
 *  Pfad, der auf den Projektnamen endet. */
export function sitzungFuerProjekt(sitzungen, projekt) {
  if (!projekt) return null;
  return (
    (sitzungen || []).find((s) => {
      const p = String(s.projekt || "").replace(/\/+$/, "");
      return p === projekt || p.endsWith(`/${projekt}`);
    }) || null
  );
}
