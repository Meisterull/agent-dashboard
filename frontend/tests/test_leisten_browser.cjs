/* Aufgeräumte Oberfläche (27.12.2026): Kopfleiste, ⚡ Schnellbefehle, Teilen.
 *
 * Kopfleiste (?panel=leisten): sichtbar nur ⏳ n, ⚙ und ☰; ⏳ zählt
 * wartende Projekte (gleiche Frage auf zwei Namen desselben Rechners = eine)
 * und öffnet den Wähler; ☰ hält Lagebild, Fenster, Wachhalten, Hell/Dunkel,
 * Abmelden.
 * ⚡ (?panel=link, echtes Terminal.jsx): Strg+Leertaste öffnet die Liste,
 * Enter tippt „weiter“ und schickt ⏎ hinterher; Tasten-Folgen (Esc Esc).
 * Teilen (?panel=leisten&teilen=<id>): das zuletzt gewählte Projekt ist
 * vorbelegt, die Datei geht in den Eingang, der Pfad wird fürs Terminal
 * vorgemerkt (nicht gesendet), der Cache wird geleert.
 *
 * Aufruf: siehe CLAUDE.md (Prüfstand, Chrome aus dem Container).
 */
const puppeteer = require("puppeteer");

const BASIS = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html";
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  const skriptfehler = [];
  page.on("pageerror", (e) => skriptfehler.push(e.message));
  await page.setViewport({ width: 390, height: 740, isMobile: true, hasTouch: true });
  let fehler = 0;
  const pruefe = (was, ok, zusatz = "") => {
    if (!ok) fehler++;
    console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz !== "" ? `  ${typeof zusatz === "string" ? zusatz : JSON.stringify(zusatz)}` : ""}`);
  };
  const ereignisse = () => page.evaluate(() => window.__ereignisse.map((e) => e.typ));

  console.log("Kopfleiste:");
  await page.goto(BASIS + "?panel=leisten", { waitUntil: "networkidle0" });
  await page.waitForSelector("[data-hauptmenue]");
  await warte(300);
  const kopf = await page.$eval("header", (h) => ({
    hoehe: Math.round(h.getBoundingClientRect().height), breit: h.scrollWidth <= h.clientWidth,
    knoepfe: [...h.querySelectorAll("button")].filter((b) => b.offsetParent).map((b) => b.textContent.trim()),
  }));
  pruefe("nur ⏳ 2, ⚙ und ☰ sichtbar", JSON.stringify(kopf.knoepfe) === JSON.stringify(["⏳ 2", "⚙️", "☰"]), kopf.knoepfe);
  pruefe("eine Zeile, kein Überlauf", kopf.hoehe <= 52 && kopf.breit, kopf);
  await page.tap("[data-warten-abzeichen]");
  pruefe("⏳ öffnet die Sammelstelle", (await ereignisse()).includes("sammelstelle:auf"));
  await page.tap("[data-hauptmenue]");
  await warte(100);
  const menue = await page.$$eval("[data-hauptmenue-liste] [data-menue]", (bs) => bs.filter((b) => b.offsetParent).map((b) => b.dataset.menue));
  pruefe("☰: Lagebild, Fenster, Farbe, Abmelden (Ansicht nur am PC)",
    ["lagebild", "fenster", "farbe", "abmelden"].every((m) => menue.includes(m)) && !menue.includes("ansicht"), menue);
  const im = await page.$eval("[data-hauptmenue-liste]", (l) => { const r = l.getBoundingClientRect(); return r.left >= 0 && r.right <= 390; });
  pruefe("Menü ganz im Bild", im);
  await page.tap('[data-menue="farbe"]');
  await warte(100);
  pruefe("Hell/Dunkel schaltet, Menü bleibt offen",
    (await page.$eval("[data-theme]", (d) => d.dataset.theme)) === "dark" && !!(await page.$("[data-hauptmenue-liste]")));
  await page.tap('[data-menue="fenster"]');
  await warte(100);
  pruefe("Fenster klappt die Hakenliste auf", (await page.$$("[data-hauptmenue-liste] [data-fenster]")).length === 2);
  await page.tap('[data-menue="lagebild"]');
  await warte(100);
  const ev = await page.evaluate(() => window.__ereignisse.find((e) => e.typ === "dashboard:zeige"));
  pruefe("Lagebild öffnet den Dialog (dashboard:zeige) und schließt das Menü",
    ev?.detail === "lagebild" && !(await page.$("[data-hauptmenue-liste]")));
  // der Lagebild-Dialog liegt jetzt offen über allem — neu laden
  await page.reload({ waitUntil: "networkidle0" });
  await page.waitForSelector("[data-hauptmenue]");
  await page.tap("[data-hauptmenue]");
  await warte(100);
  await page.tap('[data-menue="abmelden"]');
  pruefe("Abmelden", (await ereignisse()).includes("abmelden"));
  await page.setViewport({ width: 1200, height: 800 });
  await warte(100);
  await page.click("[data-hauptmenue]");
  await warte(100);
  pruefe("PC: ☰ hat den Tab-/Fenster-Modus",
    await page.$eval('[data-menue="ansicht"]', (b) => !!b.offsetParent).catch(() => false));
  await page.click('[data-menue="ansicht"]');
  pruefe("…und schaltet ihn", (await ereignisse()).includes("ansicht"));

  console.log("Teilen:");
  await page.setViewport({ width: 390, height: 740, isMobile: true, hasTouch: true });
  await page.evaluate(async () => {
    localStorage.setItem("ui.teilenZiel", "server/wiki");
    const c = await caches.open("geteilt");
    await c.put("/geteilt/test1/0", new Response(new Blob(["x".repeat(1234)]), { headers: { "Content-Type": "image/png" } }));
    await c.put("/geteilt/test1/meta", new Response(JSON.stringify({ text: "Schau mal", namen: ["foto 1.png"] })));
  });
  await page.goto(BASIS + "?panel=leisten&teilen=test1", { waitUntil: "networkidle0" });
  await page.waitForSelector("[data-teilen-dialog]");
  await warte(200);
  pruefe("Adresse ohne ?teilen (Neuladen fragt nicht erneut)", !page.url().includes("teilen="), page.url());
  pruefe("zeigt Datei und Text", await page.$eval("[data-teilen-inhalt]", (p) => p.textContent.includes("foto 1.png") && p.textContent.includes("Schau mal")));
  pruefe("zuletzt gewähltes Projekt vorbelegt", (await page.$eval("[data-teilen-ziel]", (s) => s.value)) === "server/wiki");
  const optionen = await page.$$eval("[data-teilen-ziel] option", (os) => os.map((o) => o.value));
  pruefe("alle Projekte + Chat zur Wahl", JSON.stringify(optionen) === JSON.stringify(["werkstatt/bot", "werkstatt/zeitalter", "server/wiki", "chat"]), optionen);
  await page.select("[data-teilen-ziel]", "werkstatt/bot");
  await page.tap("[data-teilen-los]");
  await warte(400);
  const nach = await page.evaluate(async () => ({
    uploads: window.__uploads,
    oeffnen: window.__ereignisse.find((e) => e.typ === "terminal:oeffnen")?.detail,
    vorgemerkt: window.__abholen("werkstatt", "p:bot"),
    zu: !document.querySelector("[data-teilen-dialog]"),
    cache: (await (await caches.open("geteilt")).keys()).length,
    zuletzt: localStorage.getItem("ui.teilenZiel"),
  }));
  pruefe("Datei geht in den Eingang von werkstatt", nach.uploads.length === 1 && nach.uploads[0].url.includes("/api/remote/werkstatt/eingang") && nach.uploads[0].size === 1234, nach.uploads);
  pruefe("Projekt-Terminal wird geöffnet", nach.oeffnen?.name === "werkstatt" && nach.oeffnen?.sid === "p:bot", nach.oeffnen);
  pruefe("Pfad (in Anführung, Leerzeichen!) + Text vorgemerkt, ohne Enter",
    nach.vorgemerkt === "'/home/u/eingang/heute/foto 1.png' Schau mal", nach.vorgemerkt);
  pruefe("Dialog zu, Cache leer, Wahl gemerkt", nach.zu && nach.cache === 0 && nach.zuletzt === "werkstatt/bot", nach);
  await page.goto(BASIS + "?panel=leisten&teilen=weg99", { waitUntil: "networkidle0" });
  await warte(300);
  pruefe("verschwundenes Geteiltes: Hinweis statt Absturz",
    await page.$eval("[data-teilen-dialog]", (d) => d.textContent.includes("nicht mehr da") && d.querySelector("[data-teilen-los]").disabled).catch(() => false));

  console.log("⚡ Schnellbefehle (echtes Terminal):");
  await page.setViewport({ width: 1000, height: 700 });
  await page.goto(BASIS + "?panel=link", { waitUntil: "networkidle0" });
  await page.waitForSelector(".xterm");
  await warte(400);
  await page.click(".xterm");
  const daten = () => page.evaluate(() => window.__gesendet.map((x) => JSON.parse(x)).filter((x) => x.type === "data").map((x) => x.data).join(""));
  await page.evaluate(() => { window.__gesendet.length = 0; });
  await page.keyboard.down("Control");
  await page.keyboard.press("Space");
  await page.keyboard.up("Control");
  await warte(200);
  pruefe("Strg+Leertaste öffnet die Liste", !!(await page.$("[data-schnellbefehle]")));
  pruefe("…und schickt kein NUL ans Terminal", !(await daten()).includes("\u0000"), JSON.stringify(await daten()));
  const liste = await page.$$eval("[data-schnell]", (bs) => bs.map((b) => b.dataset.schnell));
  pruefe("Vorgabe: weiter, ja, /clear, /compact, /restart … Esc Esc", ["weiter", "ja", "/clear", "/compact", "/restart"].every((x) => liste.includes(x)) && liste.some((x) => x.startsWith("Esc Esc")) && liste.some((x) => x.startsWith("Strg+X Y")), liste);
  await page.keyboard.press("Enter");
  await warte(400);
  pruefe("Enter: „weiter“ + ⏎ gesendet, Liste zu", (await daten()) === "weiter\r" && !(await page.$("[data-schnellbefehle]")), JSON.stringify(await daten()));
  await page.evaluate(() => { window.__gesendet.length = 0; });
  await page.click("[data-schnell-knopf]");
  await warte(150);
  await page.$$eval("[data-schnell]", (bs) => bs.find((b) => b.dataset.schnell.startsWith("Esc Esc")).click());
  await warte(400);
  pruefe("Esc Esc als zwei Tasten", (await daten()) === "\x1b\x1b", JSON.stringify(await daten()));
  await page.evaluate(() => { window.__gesendet.length = 0; });
  await page.click("[data-schnell-knopf]");
  await warte(150);
  await page.keyboard.press("Escape");
  await warte(150);
  pruefe("Esc schließt die Liste, nichts gesendet", !(await page.$("[data-schnellbefehle]")) && (await daten()) === "", JSON.stringify(await daten()));

  console.log("Freigabe-Frage des Auto-Modus:");
  await page.setViewport({ width: 390, height: 780, isMobile: true, hasTouch: true });
  await page.goto(BASIS + "?panel=link&freigabe", { waitUntil: "networkidle0" });
  await page.waitForSelector("[data-freigabe-leiste]", { timeout: 15000 }).catch(() => {});
  pruefe("Leiste mit Ja / Nur einmal / Nein erscheint", !!(await page.$("[data-freigabe='y']")) && !!(await page.$("[data-freigabe='o']")) && !!(await page.$("[data-freigabe='nein']")));
  const leiste = await page.$eval("[data-freigabe-leiste]", (l) => { const r = l.getBoundingClientRect(); return { r: r.right, h: r.height }; }).catch(() => ({}));
  pruefe("…passt aufs Handy", leiste.r <= 390, leiste);
  await page.evaluate(() => { window.__gesendet.length = 0; });
  await page.click("[data-freigabe='y']");
  await warte(400);
  const fg = await page.evaluate(() => window.__gesendet.map((x) => JSON.parse(x)).filter((x) => x.type === "data").map((x) => x.data).join(""));
  pruefe("„Ja, für diese Sitzung“ schickt Strg+X, dann y", fg === "\x18y", JSON.stringify(fg));
  pruefe("…und die Leiste geht weg", !(await page.$("[data-freigabe-leiste]")));

  pruefe("keine Skriptfehler", skriptfehler.length === 0, skriptfehler.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Fehler` : "\nAlles grün");
  process.exit(fehler ? 1 : 0);
})();
