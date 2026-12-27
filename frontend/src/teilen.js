// Teilen aus anderen Apps (27.12.2026). Der Service Worker legt Geteiltes im
// Cache „geteilt“ ab und öffnet /?teilen=<id>; hier wird es abgeholt.
// Außerdem: vorgemerkter Text für ein Terminal, das erst noch aufgeht.

const CACHE = "geteilt";

export async function geteiltLesen(id) {
  if (!/^[a-z0-9]{4,20}$/.test(id || "") || !("caches" in window)) return null;
  const cache = await caches.open(CACHE);
  const meta = await cache.match(`/geteilt/${id}/meta`);
  if (!meta) return null;
  const { text = "", namen = [] } = await meta.json();
  const dateien = [];
  for (const [i, name] of namen.entries()) {
    const r = await cache.match(`/geteilt/${id}/${i}`);
    if (r) dateien.push(new File([await r.blob()], name, { type: r.headers.get("Content-Type") || "" }));
  }
  return { text, dateien };
}

export async function geteiltWeg(id) {
  if (!("caches" in window)) return;
  const cache = await caches.open(CACHE);
  for (const r of await cache.keys())
    if (new URL(r.url).pathname.startsWith(`/geteilt/${id}/`)) await cache.delete(r);
}

// Pfade so ins Terminal, wie Drag & Drop sie liefert (Terminal.jsx)
export const alsPfade = (pfade) =>
  pfade.map((p) => (/[\s'"]/.test(p) ? `'${p.replace(/'/g, "'\\''")}'` : p)).join(" ");

// name:sid → Text; Terminal.jsx holt ihn beim Einhängen ab bzw. bekommt ihn
// per Ereignis, wenn es schon da ist.
const vorgemerkt = new Map();
export function einfuegen(name, sid, text) {
  vorgemerkt.set(`${name}:${sid}`, text);
  window.dispatchEvent(new CustomEvent("terminal:einfuegen", { detail: { name, sid } }));
}
export function abholen(name, sid) {
  const k = `${name}:${sid}`;
  const text = vorgemerkt.get(k);
  vorgemerkt.delete(k);
  return text;
}
