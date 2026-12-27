// Schnellbefehle (⚡ in der Tastenleiste, 27.12.2026). Eigene Liste in den
// Settings (`schnellbefehle`: [{text, senden}]) — leer = VORGABE. Die festen
// Tasten-Folgen (Esc Esc, ⇧Tab, Strg+C) stehen immer darunter.

export const VORGABE = [
  { text: "weiter", senden: true },
  { text: "ja", senden: true },
  { text: "/clear", senden: true },
  { text: "/compact", senden: true },
  { text: "/restart", senden: true },
];

// [titel, Folge von Tasten für encodeKey]
export const TASTEN = [
  ["Esc Esc (zurückspulen)", [["esc"], ["esc"]]],
  ["⇧Tab (Modus wechseln)", [["tab", { shift: true }]]],
  ["Strg+C (abbrechen)", [["c", { ctrl: true }]]],
  ["Strg+X Y (Freigabe: diese Sitzung)", [["x", { ctrl: true }], ["y"]]],
  ["Strg+X O (Freigabe: einmal)", [["x", { ctrl: true }], ["o"]]],
];

/** Liste aus den Settings prüfen; Unbrauchbares fällt still weg. */
export function liste(settings) {
  const roh = Array.isArray(settings?.schnellbefehle) ? settings.schnellbefehle : [];
  const gut = roh
    .filter((e) => e && typeof e.text === "string" && e.text.trim())
    .map((e) => ({ text: e.text.slice(0, 2000), senden: !!e.senden }));
  return gut.length ? gut : VORGABE;
}
