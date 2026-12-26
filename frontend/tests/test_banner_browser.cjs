/*
 * Banner über der Arbeitsfläche (19.12.2026): Rückfragen, Freigaben und
 * Erinnerungen standen am Handy ausgeklappt über dem Chat — bei mehreren war
 * vom Chat nichts mehr zu sehen. Geprüft: am Handy (Touch) eingeklappt, eine
 * Zeile je Banner; aufgeklappt gedeckelt und scrollbar; ein halb getippter
 * Antwort-Entwurf übersteht das Ein- und Ausklappen; am PC aufgeklappt.
 *
 *   cd frontend && npx vite build --config tests/vite.pruefstand.mjs
 *   python3 -m http.server 8177 --directory /tmp/pruefstand
 *   docker run --rm --network=host -e NODE_PATH=/usr/src/app/node_modules -v "$PWD/tests:/t" \
 *     zenika/alpine-chrome:with-puppeteer node /t/test_banner_browser.cjs "http://127.0.0.1:8177/pruefstand.html?panel=banner"
 */
const puppeteer = require("puppeteer");
const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=banner";
let fehler = 0;
const pruefe = (was, ok, info = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${ok ? "" : "  " + (typeof info === "string" ? info : JSON.stringify(info))}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));
const BANNER = ["rueckfragen", "freigaben", "erinnerungen"];

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  const lage = () => page.evaluate((namen) => {
    const out = {};
    for (const n of namen) {
      const b = document.querySelector(`[data-${n}-banner]`);
      out[n] = b ? { zustand: b.getAttribute(`data-${n}-banner`), h: Math.round(b.getBoundingClientRect().height) }
        // Erinnerungen eingeklappt (26.12.2026): keine Zeile, nur „⏰ n“ in der Kopfleiste
        : n === "erinnerungen" && document.querySelector("[data-erinnerungen-umschalten]") ? { zustand: "zu", h: 0 } : null;
    }
    out.chat = Math.round(document.querySelector("[data-arbeitsflaeche]").getBoundingClientRect().height);
    return out;
  }, BANNER);
  const bereit = async () => {
    await page.waitForFunction((namen) => namen.every((n) => document.querySelector(`[data-${n}-banner]`)
      || (n === "erinnerungen" && document.querySelector("[data-erinnerungen-umschalten]"))), { timeout: 8000 }, BANNER);
    await warte(100);
  };

  console.log("Handy (Touch, 390×780):");
  await page.setViewport({ width: 390, height: 780, hasTouch: true, isMobile: true });
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.evaluate(() => localStorage.clear());
  await page.reload({ waitUntil: "networkidle0" });
  await bereit();
  let l = await lage();
  pruefe("alle drei eingeklappt", BANNER.every((n) => l[n].zustand === "zu"), l);
  pruefe("je eine Zeile (≤ 48 px)", BANNER.every((n) => l[n].h <= 48), l);
  pruefe("Chat behält den größten Teil (≥ 60 %)", l.chat >= 780 * 0.6, l);
  pruefe("Erinnerungen eingeklappt ohne eigene Zeile, Abzeichen ⏰ 4", l.erinnerungen.h === 0
    && (await page.$eval("[data-erinnerungen-umschalten]", (b) => b.textContent.trim())) === "⏰ 4", l);
  pruefe("kein waagerechtes Scrollen", !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)));

  // Rückfragen aufklappen, Entwurf tippen, zu- und wieder aufklappen
  await page.tap('[data-banner-umschalten="rueckfragen"]');
  await warte(100);
  l = await lage();
  pruefe("Rückfragen: Tipp klappt auf", l.rueckfragen.zustand === "auf", l);
  pruefe("…gedeckelt (≤ 45 % der Höhe, 4 lange Fragen)", l.rueckfragen.h <= 780 * 0.45, l);
  await page.type("[data-rueckfragen-banner] input", "halber Entwurf");
  await page.tap('[data-banner-umschalten="rueckfragen"]');
  await warte(100);
  pruefe("…wieder zu", (await lage()).rueckfragen.zustand === "zu");
  await page.tap('[data-banner-umschalten="rueckfragen"]');
  await warte(100);
  const entwurf = await page.$eval("[data-rueckfragen-banner] input", (i) => i.value);
  pruefe("Antwort-Entwurf übersteht das Einklappen", entwurf === "halber Entwurf", entwurf);

  await page.tap('[data-banner-umschalten="freigaben"]');
  await warte(100);
  l = await lage();
  const erlauben = await page.$$eval("[data-freigaben-banner] button", (bs) => bs.some((b) => b.textContent.includes("Erlauben") && b.offsetParent));
  pruefe("Freigaben: Tipp klappt auf, Knöpfe sichtbar", l.freigaben.zustand === "auf" && erlauben, l);
  pruefe("…gedeckelt", l.freigaben.h <= 780 * 0.45, l);

  await page.reload({ waitUntil: "networkidle0" });
  await bereit();
  l = await lage();
  pruefe("je Banner gemerkt (Rückfragen/Freigaben auf, Erinnerungen zu)",
    l.rueckfragen.zustand === "auf" && l.freigaben.zustand === "auf" && l.erinnerungen.zustand === "zu", l);

  console.log("PC (ohne Touch, 1200×800):");
  const pc = await browser.newPage();
  pc.on("pageerror", (e) => fehlerImLog.push(String(e)));
  await pc.setViewport({ width: 1200, height: 800 });
  await pc.goto(ZIEL, { waitUntil: "networkidle0" });
  await pc.evaluate(() => localStorage.clear());
  await pc.reload({ waitUntil: "networkidle0" });
  await pc.waitForFunction(() => document.querySelector("[data-erinnerungen-banner]"), { timeout: 8000 });
  await warte(100);
  const z = await pc.evaluate(() => ["rueckfragen", "freigaben", "erinnerungen"].map((n) => {
    const b = document.querySelector(`[data-${n}-banner]`);
    return [b.getAttribute(`data-${n}-banner`), Math.round(b.getBoundingClientRect().height)];
  }));
  pruefe("am PC aufgeklappt wie bisher", z.every(([zu]) => zu === "auf"), z);
  pruefe("…jedes gedeckelt (≤ 45 %)", z.every(([, h]) => h <= 800 * 0.45), z);

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
