// Mehrere Terminal-Fenster nebeneinander — die reine Logik, ohne React, damit
// sie sich ohne Browser prüfen lässt (frontend/tests/test_terminalfenster.mjs).
//
// Das Terminal-Panel lässt sich „verdoppeln": Jedes weitere Fenster ist ein
// eigenes Panel im Fenster-Manager mit derselben Verbindungsleiste. Die offenen
// Terminals (Tabs) gehören ALLEN Fenstern gemeinsam — jeder Tab trägt die
// Nummer des Fensters, in dem er liegt. Getrennte Listen je Fenster wären die
// einfachere Bauweise gewesen, aber eine SSH-Session hängt serverseitig an
// genau EINEM Client (ssh_bridge: der zweite übernimmt mit Close-Code 4000):
// Zwei Fenster, die beim Laden beide „alle laufenden Sessions" öffnen,
// nähmen sie sich gegenseitig weg, und ⧉ vergäbe in beiden dieselbe Nummer.

// Fenster 1 heißt wie bisher "terminal" — gespeicherte Anordnungen und
// Ansichten bleiben gültig. Weitere: "terminal:2", "terminal:3", …
export const MAX_FENSTER = 4;
export const panelId = (n) => (n === 1 ? "terminal" : `terminal:${n}`);
export const istTerminalPanel = (id) => id === "terminal" || /^terminal:\d+$/.test(id);
export const nummerVon = (id) => (id === "terminal" ? 1 : Number(id.split(":")[1]));

export const DEFAULT_SID = "main";
export const keyOf = (t) => `${t.name}:${t.sid}`;

// --- Projekt-Terminals (11.10.2026) ------------------------------------------
// Ein Projekt-Tab hat die sid "p:<projekt>" — der Server (app/projekte.py)
// startet dafür eine tmux-Sitzung im Projektpfad statt einer nackten Shell.
// Die Nummern-Logik (freieSid) bleibt davon unberührt: "p:…" kollidiert nie
// mit "2", "3", …; laufende Projekt-Sessions kommen beim Mount wie alle
// anderen zurück (tabsFuerKlick/Auto-Reopen kennen nur name+sid).
export const PROJEKT_PRAEFIX = "p:";
export const projektSid = (projekt) => PROJEKT_PRAEFIX + projekt;
export const istProjektSid = (sid) =>
  typeof sid === "string" && sid.startsWith(PROJEKT_PRAEFIX) && sid.length > PROJEKT_PRAEFIX.length;
export const projektVon = (sid) => (istProjektSid(sid) ? sid.slice(PROJEKT_PRAEFIX.length) : null);

// Container-Shells (Issue #49, ContainerPanel.jsx): sid "c:docker:<name>" bzw.
// "c:lxc:<vmid>" — die Brücke startet dafür `docker exec -it` / `pct enter`
// (backend/app/container.py). Kollidiert wie "p:…" nie mit "2", "3", ….
export const CONTAINER_PRAEFIX = "c:";
export const containerSid = (quelle, ziel) => `${CONTAINER_PRAEFIX}${quelle}:${ziel}`;
export function containerVon(sid) {
  if (typeof sid !== "string" || !sid.startsWith(CONTAINER_PRAEFIX)) return null;
  const [quelle, ...rest] = sid.slice(CONTAINER_PRAEFIX.length).split(":");
  const ziel = rest.join(":");
  return quelle && ziel ? { quelle, ziel } : null;
}

// Beschriftung eines Tabs: "werkstatt", "werkstatt ·2", "werkstatt · zeitalter",
// "server · 🐳 nginx", "pve · 📦 101".
export function tabLabel(name, sid) {
  if (sid === DEFAULT_SID) return name;
  if (istProjektSid(sid)) return `${name} · ${projektVon(sid)}`;
  const c = containerVon(sid);
  if (c) return `${name} · ${c.quelle === "docker" ? "🐳" : "📦"} ${c.ziel}`;
  // Anmeldung eines Claude-Kontos (F14, Einrichtungs-Assistent)
  if (String(sid).startsWith("k:")) return `${name} · 🔑 ${String(sid).slice(2)}`;
  return `${name} ·${sid}`;
}

// Projekt in Fenster `n` öffnen: Liegt der Tab schon in einem anderen Fenster,
// wird er hierher geholt (eine Session hat serverseitig genau EINEN Client —
// ein zweiter Tab nähme ihn dem ersten weg); sonst kommt er neu dazu. Gibt
// die neue Tab-Liste zurück.
export function tabsFuerProjekt(name, projekt, n, open) {
  return tabsFuerSid(name, projektSid(projekt), n, open);
}

// Dasselbe für eine beliebige feste sid (Container-Shell, Issue #49).
export function tabsFuerSid(name, sid, n, open) {
  const da = open.find((t) => t.name === name && t.sid === sid);
  if (da) return da.fenster === n ? open : open.map((t) => (t === da ? { ...t, fenster: n } : t));
  return [...open, { name, sid, fenster: n }];
}

// Gespeicherte Fensterliste säubern: 1 ist immer dabei, keine Dopplungen,
// nur ganze Zahlen ≥ 2, höchstens MAX_FENSTER.
export function fensterListe(roh) {
  const extra = Array.isArray(roh)
    ? [...new Set(roh.filter((n) => Number.isInteger(n) && n >= 2))].sort((a, b) => a - b)
    : [];
  return [1, ...extra].slice(0, MAX_FENSTER);
}

// Kleinste freie Nummer für ein neues Fenster.
export function neueNummer(liste) {
  let n = 2;
  while (liste.includes(n)) n += 1;
  return n;
}

// Kleinste freie sid ("2", "3", …) für ein weiteres Terminal auf `name`.
// Auch serverseitig laufende zählen — sonst würde eine abgehängte Session
// ungewollt übernommen statt eine neue Shell zu starten.
export function freieSid(name, open, running) {
  const belegt = new Set([...open, ...running].filter((t) => t.name === name).map((t) => t.sid));
  let n = 2;
  while (belegt.has(String(n))) n += 1;
  return String(n);
}

// Klick auf eine Verbindung in Fenster `n`, in dem sie noch keinen Tab hat.
// Reihenfolge der Antworten:
//   1. laufende Sessions, die in KEINEM Fenster offen sind → hier anhängen
//   2. ist die Verbindung nur anderswo offen → hier ein WEITERES Terminal
//      (neue sid) — nie dem Nachbarfenster die Session wegnehmen
//   3. sonst ein frisches "main"
export function tabsFuerKlick(name, n, open, running) {
  const frei = running.filter(
    (r) => r.name === name && !open.some((o) => keyOf(o) === keyOf(r)),
  );
  if (frei.length) return frei.map((r) => ({ name, sid: r.sid, fenster: n }));
  if (open.some((o) => o.name === name))
    return [{ name, sid: freieSid(name, open, running), fenster: n }];
  return [{ name, sid: DEFAULT_SID, fenster: n }];
}

// Tabs, deren Fenster es nicht (mehr) gibt, wandern ins erste. Gibt dieselbe
// Liste zurück, wenn nichts zu tun war (React-Zustand bleibt dann unberührt).
export function heimholen(open, liste) {
  if (open.every((t) => liste.includes(t.fenster))) return open;
  return open.map((t) => (liste.includes(t.fenster) ? t : { ...t, fenster: 1 }));
}

// --- Platz im Fenster-Manager ------------------------------------------------
// Rechtecke in Prozent der Arbeitsfläche, wie in workspaceLayout.js.
export const TEIL_LUECKE = 0.6;
const rund = (v) => Math.round(v * 10) / 10;
const nah = (a, b) => Math.abs(a - b) < 0.35;

// Ein neues Terminal-Fenster `neuId` legt sich NEBEN die vorhandenen.
// `vorhandene` = [{id, rect}] der Terminal-Fenster, die schon einen Platz haben.
//   1. Liegen sie in einer Zeile (gleiche Oberkante und Höhe), wird die ganze
//      Zeile gleichmäßig neu aufgeteilt — drei Fenster sind dann Drittel und
//      nicht eine Hälfte und zwei Viertel.
//   2. Sonst wird das letzte in der Breite halbiert.
// Würde ein Fenster dabei schmaler als `minBreite` Prozent, gibt es null —
// dann nimmt der Fenster-Manager den Standardplatz.
export function nebeneinander(vorhandene, neuId, minBreite = 12) {
  if (!vorhandene.length) return null;
  const erster = vorhandene[0].rect;
  const inZeile = vorhandene.every(({ rect }) => nah(rect.y, erster.y) && nah(rect.h, erster.h));
  const reihe = inZeile
    ? [...vorhandene].sort((a, b) => a.rect.x - b.rect.x)
    : [vorhandene[vorhandene.length - 1]];
  const links = Math.min(...reihe.map(({ rect }) => rect.x));
  const rechts = Math.max(...reihe.map(({ rect }) => rect.x + rect.w));
  const anzahl = reihe.length + 1;
  const breite = (rechts - links - TEIL_LUECKE * (anzahl - 1)) / anzahl;
  if (breite < minBreite) return null;
  const { y, h } = reihe[0].rect;
  const out = {};
  [...reihe.map(({ id }) => id), neuId].forEach((id, i) => {
    out[id] = { x: rund(links + i * (breite + TEIL_LUECKE)), y, w: rund(breite), h };
  });
  return out;
}

// Ein Terminal-Fenster wird geschlossen: Der Nachbar in derselben Zeile, der
// direkt anliegt, bekommt dessen Breite dazu — sonst bliebe ein Loch, und das
// erste Fenster wäre nach „verdoppeln, wieder schließen" nur noch halb so
// breit. `andere` = [{id, rect}] der übrigen Terminal-Fenster. Gibt
// {id, rect} des verbreiterten Nachbarn zurück oder null.
export function platzZurueck(rect, andere) {
  const inZeile = andere.filter((a) => nah(a.rect.y, rect.y) && nah(a.rect.h, rect.h));
  const beruehrt = (a, b) => Math.abs(a - b) < TEIL_LUECKE + 0.5;
  const links = inZeile.find((a) => beruehrt(a.rect.x + a.rect.w, rect.x));
  if (links)
    return { id: links.id, rect: { ...links.rect, w: rund(rect.x + rect.w - links.rect.x) } };
  const rechts = inZeile.find((a) => beruehrt(rect.x + rect.w, a.rect.x));
  if (rechts)
    return {
      id: rechts.id,
      rect: { ...rechts.rect, x: rect.x, w: rund(rechts.rect.x + rechts.rect.w - rect.x) },
    };
  return null;
}
