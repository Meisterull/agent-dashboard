/* Terminal-Fenster verdoppeln — im echten Browser (07.10.2026).
 *
 * Die Logik hat eigene Tests (test_terminalfenster.mjs). Hier steht, was nur
 * der Browser zeigt: ◫ legt wirklich ein zweites Fenster NEBEN das erste, das
 * zweite nimmt dem ersten keine Session weg, ⇄ legt einen Tab hinüber, ein
 * Neuladen bringt Fenster und Zuordnung zurück, und ✕ holt die Tabs heim.
 *
 * Aufruf wie test_workspace_browser.cjs (Chrome aus dem Container):
 *
 *   cd frontend && npx vite build --config tests/vite.pruefstand.mjs
 *   python3 -m http.server 8178 --directory /tmp/pruefstand &
 *   docker run --rm --network=host -e NODE_PATH=/usr/src/app/node_modules \
 *     -v "$PWD/tests:/t" zenika/alpine-chrome:with-puppeteer \
 *     node /t/test_terminalfenster_browser.cjs "http://127.0.0.1:8178/pruefstand.html?panel=terminalfenster"
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8178/pruefstand.html?panel=terminalfenster";
const BILD = process.argv[3] || null;
const EPS = 1;
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz ? `  ${typeof zusatz === "string" ? zusatz : JSON.stringify(zusatz)}` : ""}`);
};

const kasten = (page) =>
  page.$$eval("section[data-panel-id]", (secs) =>
    secs.map((s) => {
      const r = s.getBoundingClientRect();
      return { id: s.dataset.panelId, x: r.x, y: r.y, w: r.width, h: r.height };
    }));
const ueberlappungen = (k) => {
  const raus = [];
  for (let i = 0; i < k.length; i++) for (let j = i + 1; j < k.length; j++) {
    const a = k[i], b = k[j];
    if (a.x + a.w > b.x + EPS && b.x + b.w > a.x + EPS && a.y + a.h > b.y + EPS && b.y + b.h > a.y + EPS)
      raus.push(`${a.id}×${b.id}`);
  }
  return raus;
};
/* Die Tab-Beschriftungen eines Terminal-Fensters (aktive und inaktive Tabs
   tragen die Titelzeile user@host, die Verbindungsknöpfe ohne Tab auch —
   Tabs erkennt man am × daneben). */
// Tab-Namen eines Fensters — ohne die Kennung „was läuft" (#75), die als
// eigenes Element im Tab-Knopf steht.
const tabs = (page, id) =>
  page.$eval(`section[data-panel-id="${id}"]`, (s) => {
    const name = (b) => {
      const k = b.cloneNode(true);
      k.querySelectorAll("[data-tab-kennung], [data-konto]").forEach((x) => x.remove());
      return k.textContent.trim();
    };
    return [...s.querySelectorAll("button")].filter((b) => b.textContent.trim() === "×")
      .map((b) => b.previousElementSibling.textContent.trim() === "⇄"
        ? name(b.previousElementSibling.previousElementSibling)
        : name(b.previousElementSibling));
  });
// Projektliste (📁) hängt als Portal am body, nicht im Panel
const projektKlick = (page, name) =>
  page.$eval("[data-projektliste]", (l, name) => {
    const b = [...l.querySelectorAll("button")].find((x) => x.querySelector("span")?.textContent.trim() === name);
    if (!b) throw new Error(`kein Projekt „${name}“`);
    b.click();
  }, name);

const klick = (page, id, text) =>
  page.$eval(`section[data-panel-id="${id}"]`, (s, text) => {
    const b = [...s.querySelectorAll("button")].find((x) => x.textContent.trim() === text);
    if (!b) throw new Error(`kein Knopf „${text}“`);
    b.click();
  }, text);

(async () => {
  const browser = await puppeteer.launch({
    executablePath: "/usr/bin/chromium-browser",
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1600, height: 900 });
  const skriptfehler = [];
  page.on("pageerror", (e) => skriptfehler.push(String(e)));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.evaluate(() => localStorage.clear());
  await page.reload({ waitUntil: "networkidle0" });
  await page.waitForSelector('section[data-panel-id="terminal"]');
  await warte(300);

  console.log("Ausgangslage:");
  pruefe("ein Terminal-Fenster", (await kasten(page)).filter((k) => k.id.startsWith("terminal")).length === 1);
  pruefe("die laufenden Sessions kommen von selbst zurück", JSON.stringify(await tabs(page, "terminal")) === '["server","server ·2"]', await tabs(page, "terminal"));
  const vorher = (await kasten(page)).find((k) => k.id === "terminal");

  console.log("Verdoppeln:");
  await page.click('section[data-panel-id="terminal"] [data-test="terminal-verdoppeln"]');
  await page.waitForSelector('section[data-panel-id="terminal:2"]');
  await warte(300);
  let k = await kasten(page);
  const a = k.find((x) => x.id === "terminal"), b = k.find((x) => x.id === "terminal:2");
  pruefe("das zweite Fenster liegt rechts neben dem ersten, gleiche Höhe", Math.abs(a.y - b.y) < EPS && Math.abs(a.h - b.h) < EPS && b.x >= a.x + a.w - EPS, { a, b });
  pruefe("beide teilen sich den Platz des alten", Math.abs(a.x - vorher.x) < EPS && Math.abs(b.x + b.w - (vorher.x + vorher.w)) < 3 && Math.abs(a.w - b.w) < 3, { vorher, a, b });
  pruefe("nichts überschneidet sich", ueberlappungen(k).length === 0, ueberlappungen(k).join(" "));
  pruefe("das neue Fenster ist leer, das alte behält seine Tabs",
    (await tabs(page, "terminal:2")).length === 0 && (await tabs(page, "terminal")).length === 2);
  if (BILD) await page.screenshot({ path: BILD });

  console.log("Kein Wegnehmen:");
  await klick(page, "terminal:2", "server");
  await warte(150);
  pruefe("„server“ im zweiten Fenster öffnet ein NEUES Terminal (·3)", JSON.stringify(await tabs(page, "terminal:2")) === '["server ·3"]', await tabs(page, "terminal:2"));
  pruefe("das erste Fenster behält main und ·2", JSON.stringify(await tabs(page, "terminal")) === '["server","server ·2"]', await tabs(page, "terminal"));
  await klick(page, "terminal:2", "werkstatt");
  await warte(150);
  await klick(page, "terminal", "werkstatt");
  await warte(150);
  pruefe("zweite Verbindung: main rechts, ·2 links",
    (await tabs(page, "terminal:2")).includes("werkstatt") && (await tabs(page, "terminal")).includes("werkstatt ·2"),
    { links: await tabs(page, "terminal"), rechts: await tabs(page, "terminal:2") });
  const alle = [...await tabs(page, "terminal"), ...await tabs(page, "terminal:2")];
  pruefe("kein Terminal ist in zwei Fenstern zugleich", new Set(alle).size === alle.length, alle);

  console.log("Hinüberlegen (⇄):");
  await page.$eval('section[data-panel-id="terminal"]', (s) => {
    const tab = [...s.querySelectorAll("button")].find((x) => x.textContent.trim() === "server ·2");
    tab.nextElementSibling.click();          // der ⇄-Knopf direkt daneben
  });
  await warte(200);
  pruefe("„server ·2“ liegt jetzt im zweiten Fenster",
    !(await tabs(page, "terminal")).includes("server ·2") && (await tabs(page, "terminal:2")).includes("server ·2"),
    { links: await tabs(page, "terminal"), rechts: await tabs(page, "terminal:2") });

  console.log("Neuladen:");
  await page.reload({ waitUntil: "networkidle0" });
  await page.waitForSelector('section[data-panel-id="terminal:2"]');
  await warte(300);
  pruefe("das zweite Fenster ist wieder da, an seinem Platz", ueberlappungen(await kasten(page)).length === 0
    && Math.abs((await kasten(page)).find((x) => x.id === "terminal:2").x - b.x) < EPS);
  pruefe("die laufenden Sessions liegen, wo sie zuletzt lagen",
    JSON.stringify(await tabs(page, "terminal")) === '["server"]' && JSON.stringify(await tabs(page, "terminal:2")) === '["server ·2"]',
    { links: await tabs(page, "terminal"), rechts: await tabs(page, "terminal:2") });

  console.log("Fenster anordnen:");
  await page.evaluate(() => window.dispatchEvent(new Event("workspace:reset")));
  await warte(300);
  k = await kasten(page);
  const a2 = k.find((x) => x.id === "terminal"), b2 = k.find((x) => x.id === "terminal:2");
  pruefe("ordnet die Terminal-Fenster nebeneinander an, ohne Überschneidung",
    ueberlappungen(k).length === 0 && Math.abs(a2.y - b2.y) < EPS && b2.x >= a2.x + a2.w - EPS, ueberlappungen(k).join(" "));

  console.log("Schließen (✕):");
  await page.click('section[data-panel-id="terminal:2"] [data-test="terminal-fenster-zu"]');
  await warte(300);
  pruefe("das zweite Fenster ist weg", !(await kasten(page)).some((x) => x.id === "terminal:2"));
  {
    const allein = (await kasten(page)).find((x) => x.id === "terminal");
    pruefe("das erste Fenster ist wieder so breit wie zwei", Math.abs(allein.w - (b2.x + b2.w - a2.x)) < 3, { allein, a2, b2 });
  }
  pruefe("seine Terminals sind im ersten gelandet", JSON.stringify((await tabs(page, "terminal")).sort()) === '["server","server ·2"]', await tabs(page, "terminal"));
  pruefe("das erste Fenster hat kein ✕", !(await page.$('section[data-panel-id="terminal"] [data-test="terminal-fenster-zu"]')));

  console.log("Obergrenze:");
  /* Vier Fenster brauchen in der mittleren Spalte je 240 px (Mindestbreite) —
     auf einem breiten Bildschirm, wie ihn hat, wer vier Terminals will. */
  await page.setViewport({ width: 2200, height: 1000 });
  await warte(200);
  for (let i = 0; i < 3; i++) {
    await page.click('section[data-panel-id="terminal"] [data-test="terminal-verdoppeln"]');
    await warte(250);
  }
  k = await kasten(page);
  {
    const reihe = k.filter((x) => x.id.startsWith("terminal"));
    pruefe("alle vier gleich breit in einer Zeile", reihe.every((x) => Math.abs(x.w - reihe[0].w) < 3 && Math.abs(x.y - reihe[0].y) < EPS), reihe);
  }
  pruefe("vier Terminal-Fenster, überschneidungsfrei", k.filter((x) => x.id.startsWith("terminal")).length === 4 && ueberlappungen(k).length === 0, ueberlappungen(k).join(" "));
  pruefe("mehr geht nicht: ◫ ist verschwunden", !(await page.$('[data-test="terminal-verdoppeln"]')));

  console.log("Projekt-Terminals:");
  /* Nur werkstatt hat Projekte (fetch-Doppel) → nur dort ein 📁. Ein Tipp auf
     ein Projekt öffnet den Tab „werkstatt · zeitalter"; derselbe Tipp in einem
     anderen Fenster holt den Tab dorthin, statt ihn zu doppeln. */
  pruefe("📁 nur an der Verbindung mit Projekten",
    !!(await page.$('section[data-panel-id="terminal"] [data-test="projekte-werkstatt"]'))
    && !(await page.$('section[data-panel-id="terminal"] [data-test="projekte-server"]')));
  await page.click('section[data-panel-id="terminal"] [data-test="projekte-werkstatt"]');
  await warte(150);
  await projektKlick(page, "zeitalter");
  await warte(250);
  pruefe("Projekt-Tab „werkstatt · zeitalter“ im ersten Fenster",
    (await tabs(page, "terminal")).includes("werkstatt · zeitalter"), await tabs(page, "terminal"));
  // „Was läuft" (Issue #75): die gemeldete Sitzung des Projekts steht als
  // Kennung am Tab. (Das Öffnen eines Projekt-Tabs ließ die ganze Oberfläche
  // abstürzen, solange das Panel die Sitzungen nicht aus dem Vorrat bekam.)
  await warte(300);
  pruefe("PC: Konto „Firma“ mit Namen im Tab",
    await page.$eval('section[data-panel-id="terminal"] [data-tab-aktiv] [data-konto="konto2"]', (k) => k.textContent.includes("Firma")).catch(() => false));
  pruefe("PC: ⏻ an jedem Tab",
    (await page.$$eval('section[data-panel-id="terminal"] [data-test="session-beenden"]', (bs) => bs.filter((b) => b.offsetParent).length)) === (await tabs(page, "terminal")).length);
  pruefe("Projekt-Tab trägt die Kennung der gemeldeten Sitzung (opus·high)",
    (await page.$$eval('section[data-panel-id="terminal"] [data-tab-kennung]', (ks) => ks.map((k) => k.textContent.trim()).join(","))) === "opus·high");
  await page.click('section[data-panel-id="terminal:2"] [data-test="projekte-werkstatt"]');
  await warte(150);
  await projektKlick(page, "zeitalter");
  await warte(250);
  pruefe("im zweiten Fenster geöffnet = herübergeholt, nicht gedoppelt",
    (await tabs(page, "terminal:2")).includes("werkstatt · zeitalter")
    && !(await tabs(page, "terminal")).includes("werkstatt · zeitalter"),
    { eins: await tabs(page, "terminal"), zwei: await tabs(page, "terminal:2") });
  pruefe("Projektmenü ist nach der Wahl zu", !(await page.$("[data-projektliste]")));

  // Handy hochkant, 19 Projekte, 📁 am rechten Rand (15.12.2026): die Liste
  // lief rechts aus dem Bild und war unten abgeschnitten, nicht scrollbar —
  // videolader (Nr. 12) war so gar nicht erreichbar.
  console.log("Handy: lange Projektliste:");
  await page.setViewport({ width: 390, height: 640, isMobile: true, hasTouch: true });
  await page.evaluate(() => localStorage.clear());
  await page.goto(ZIEL + "&viele", { waitUntil: "networkidle0" });
  await page.waitForSelector('[data-test="projekte-werkstatt"]');
  await warte(300);
  await page.tap('[data-test="projekte-werkstatt"]');
  await warte(150);
  const liste = await page.$eval("[data-projektliste]", (l) => {
    const r = l.getBoundingClientRect();
    return { links: r.left, rechts: r.right, unten: r.bottom, oben: r.top, scrollH: l.scrollHeight, h: l.clientHeight, n: l.querySelectorAll("button").length };
  });
  pruefe("19 Projekte in der Liste", liste.n === 19, liste.n);
  pruefe("Liste ganz im Bild (links/rechts)", liste.links >= 0 && liste.rechts <= 390, JSON.stringify(liste));
  pruefe("Liste endet über dem unteren Rand", liste.unten <= 640 && liste.oben >= 0, JSON.stringify(liste));
  pruefe("…und scrollt (mehr Inhalt als Höhe)", liste.scrollH > liste.h, JSON.stringify(liste));
  // mit dem Finger hinunterwischen bis videolader
  const lr = await page.$eval("[data-projektliste]", (l) => { const r = l.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height - 20, r.top + 20]; });
  for (let k = 0; k < 3; k++) {
    await page.touchscreen.touchStart(lr[0], lr[1]);
    for (let i = 1; i <= 8; i++) await page.touchscreen.touchMove(lr[0], lr[1] - ((lr[1] - lr[2]) * i) / 8);
    await page.touchscreen.touchEnd();
    await warte(150);
  }
  const gescrollt = await page.$eval("[data-projektliste]", (l) => l.scrollTop);
  pruefe("Wischen scrollt die Liste", gescrollt > 0, gescrollt);
  pruefe("Liste nach dem Wischen noch offen", !!(await page.$("[data-projektliste]")));
  const sicht = await page.$eval("[data-projektliste]", (l) => {
    const b = [...l.querySelectorAll("button")].find((x) => x.textContent.includes("videolader"));
    b.scrollIntoView({ block: "nearest" });
    const r = b.getBoundingClientRect(), lr = l.getBoundingClientRect();
    return r.top >= lr.top && r.bottom <= lr.bottom;
  });
  pruefe("videolader erreichbar", sicht);
  await projektKlick(page, "videolader");
  await warte(250);
  pruefe("Tipp öffnet „werkstatt · videolader“", JSON.stringify(await tabs(page, "terminal")).includes("werkstatt · videolader"), await tabs(page, "terminal"));

  // Tab-Leiste am Handy (19.12.2026): mit sechs Tabs brach sie auf zwei
  // Reihen um, Namen über drei Zeilen, ⇄ × ⏻ an jedem Tab, ⏻ als Kästchen.
  console.log("Handy: Tab-Leiste:");
  for (const p of ["zeitalter", "bot", "projekt-3", "projekt-4"]) {
    await page.tap('[data-test="projekte-werkstatt"]');
    await warte(120);
    await projektKlick(page, p);
    await warte(200);
  }
  const leiste = await page.$eval("[data-tab-leiste]", (l) => {
    const r = l.getBoundingClientRect();
    const tabsH = [...l.querySelectorAll("button")].filter((b) => b.textContent.includes("·")).map((b) => Math.round(b.getBoundingClientRect().height));
    return { h: Math.round(r.height), scrollW: l.scrollWidth, w: l.clientWidth, tabsH };
  });
  pruefe("Leiste bleibt eine Zeile (≤ 40 px)", leiste.h <= 40, leiste);
  pruefe("Tab-Namen brechen nicht um", leiste.tabsH.every((h) => h <= 32), leiste);
  pruefe("…dafür waagerecht wischbar", leiste.scrollW > leiste.w, leiste);
  const knoepfe = await page.$$eval('[data-test="session-beenden"]', (bs) => bs.filter((b) => b.offsetParent).length);
  pruefe("⇄ × ⏻ nur am aktiven Tab", knoepfe === 1, knoepfe);
  const aktivSichtbar = await page.$eval("[data-tab-leiste]", (l) => {
    const t = l.querySelector("[data-tab-aktiv]").getBoundingClientRect(), r = l.getBoundingClientRect();
    return t.left >= r.left - 1 && t.right <= r.right + 1;
  });
  pruefe("aktiver Tab ist ins Bild gerollt", aktivSichtbar);
  pruefe("⏻ und ⧉ als SVG, keine Schriftzeichen",
    await page.$eval('[data-test="session-beenden"]', (b) => !!b.querySelector("svg") && !/[⏻⧉]/.test(b.textContent))
    && (await page.$$eval('[data-test="terminal-weiteres"]', (bs) => bs.every((b) => b.querySelector("svg")))));
  // Konto (F14): im Tab, nicht mehr über dem Terminal
  await page.$$eval("[data-tab-leiste] button", (bs) => bs.find((b) => b.textContent.includes("zeitalter")).click());
  await warte(400);
  const konto = await page.evaluate(() => ({
    imTab: !!document.querySelector('[data-tab-leiste] [data-tab-aktiv] [data-konto="konto2"]'),
    ueberTerminal: !!document.querySelector('[data-projekt-konto]'),
    nameSichtbar: (() => { const s = document.querySelector('[data-tab-leiste] [data-konto="konto2"] span'); return s ? !!s.offsetParent : null; })(),
  }));
  pruefe("Konto-Abzeichen im Tab, nicht über dem Terminal", konto.imTab && !konto.ueberTerminal, konto);
  pruefe("…am Handy nur als Punkt", konto.nameSichtbar === false, konto);

  pruefe("keine Skriptfehler", skriptfehler.length === 0, skriptfehler.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Fehler` : "\nAlles grün");
  process.exit(fehler ? 1 : 0);
})();
