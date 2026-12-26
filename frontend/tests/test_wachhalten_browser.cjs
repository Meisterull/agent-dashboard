/* Bildschirm wachhalten (13.12.2026) im echten Browser, Handy-Format mit Touch.
 *
 * navigator.wakeLock ist im Prüfstand nachgebaut (?panel=wachhalten). Geprüft:
 * Standard am Touch-Gerät = an, Knopf schaltet aus/an (Freigabe/Anforderung),
 * Wahl überlebt ein Neuladen, verborgen → frei, sichtbar → neu angefordert,
 * Einstellungs-Haken und Knopf bleiben im Gleichschritt, Ablehnung des
 * Browsers zeigt ⚠️ statt eines Absturzes, ohne API kein Knopf. Am PC
 * (ohne Touch) ist der Standard aus.
 *
 * Aufruf wie test_agents_browser.cjs:
 *   node tests/test_wachhalten_browser.cjs http://127.0.0.1:8177/pruefstand.html?panel=wachhalten
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=wachhalten";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const fehlerImLog = [];

  async function seite(url, touch) {
    const page = await browser.newPage();
    await page.setViewport({ width: 390, height: 780, hasTouch: touch, isMobile: touch });
    page.on("pageerror", (e) => fehlerImLog.push(String(e)));
    await page.goto(url, { waitUntil: "networkidle0" });
    await warte(200);
    return page;
  }
  const zustand = (page) =>
    page.evaluate(() => {
      const k = document.querySelector("[data-wachhalten-knopf]");
      const h = document.querySelector("[data-einstellung-wachhalten] input[type=checkbox]");
      return {
        knopf: k ? k.textContent : null,
        gedrueckt: k ? k.getAttribute("aria-pressed") : null,
        haken: h ? h.checked : null,
        angefordert: window.__wl.angefordert,
        frei: window.__wl.frei,
        gespeichert: localStorage.getItem("ui.wachhalten"),
        text: document.body.innerText,
      };
    });

  console.log("Handy (Touch):");
  let page = await seite(ZIEL, true);
  await page.evaluate(() => localStorage.removeItem("ui.wachhalten"));
  await page.reload({ waitUntil: "networkidle0" });
  await warte(200);
  let z = await zustand(page);
  pruefe("Standard am Touch-Gerät: an (👁)", z.knopf === "👁" && z.gedrueckt === "true", JSON.stringify(z));
  pruefe("Sperre beim Start angefordert", z.angefordert === 1, `angefordert=${z.angefordert}`);
  pruefe("Haken in den Einstellungen gesetzt", z.haken === true);

  await page.tap("[data-wachhalten-knopf]");
  await warte(100);
  z = await zustand(page);
  pruefe("Knopf → aus (💤), Sperre freigegeben", z.knopf === "💤" && z.frei === 1, JSON.stringify(z));
  pruefe("Wahl gespeichert (aus)", z.gespeichert === "aus");
  pruefe("Haken folgt dem Knopf", z.haken === false);
  pruefe("Tippen im ausgeschalteten Zustand fordert nichts an", z.angefordert === 1);

  await page.reload({ waitUntil: "networkidle0" });
  await warte(200);
  z = await zustand(page);
  pruefe("nach Neuladen weiter aus, keine Anforderung", z.knopf === "💤" && z.angefordert === 0, JSON.stringify(z));

  await page.click("[data-einstellung-wachhalten] input[type=checkbox]");
  await warte(100);
  z = await zustand(page);
  pruefe("Haken in den Einstellungen → an, Knopf folgt", z.knopf === "👁" && z.angefordert === 1, JSON.stringify(z));

  await page.evaluate(() => window.__sichtbar(false));
  await warte(100);
  z = await zustand(page);
  pruefe("verborgen → Browser gibt frei, Wahl bleibt an", z.frei === 1 && z.knopf === "👁" && z.gespeichert === "an", JSON.stringify(z));
  await page.evaluate(() => window.__sichtbar(true));
  await warte(100);
  z = await zustand(page);
  pruefe("wieder sichtbar → neu angefordert", z.angefordert === 2, `angefordert=${z.angefordert}`);

  // Doppelte Anforderung vermeiden: sichtbar ohne vorheriges Verbergen
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await warte(100);
  z = await zustand(page);
  pruefe("bei bestehender Sperre keine zweite", z.angefordert === 2, `angefordert=${z.angefordert}`);

  // Rennen: verbergen, dann Sichtbar-Ereignis und Tipp im selben Takt
  await page.evaluate(() => {
    window.__sichtbar(false);
    window.__sichtbar(true);
    window.dispatchEvent(new Event("pointerdown"));
  });
  await warte(150);
  z = await zustand(page);
  pruefe("Sichtbar + Tipp gleichzeitig → genau eine neue Sperre", z.angefordert === 3, `angefordert=${z.angefordert}`);
  await page.close();

  console.log("Browser lehnt ab:");
  page = await seite(ZIEL + "&ablehnen", true);
  await page.evaluate(() => localStorage.setItem("ui.wachhalten", "an"));
  await page.reload({ waitUntil: "networkidle0" });
  await warte(200);
  z = await zustand(page);
  pruefe("Ablehnung → ⚠️ im Knopf", z.knopf === "⚠️", JSON.stringify(z));
  pruefe("Ablehnung erklärt in den Einstellungen", /abgelehnt \(NotAllowedError\)/.test(z.text));
  await page.evaluate(() => (window.__ablehnen = false));
  await page.tap("body");
  await warte(150);
  z = await zustand(page);
  pruefe("nächster Tipp versucht es erneut → 👁", z.knopf === "👁" && z.angefordert === 1, JSON.stringify(z));
  await page.close();

  console.log("PC (ohne Touch):");
  page = await seite(ZIEL, false);
  await page.evaluate(() => localStorage.removeItem("ui.wachhalten"));
  await page.reload({ waitUntil: "networkidle0" });
  await warte(200);
  z = await zustand(page);
  pruefe("Standard am PC: aus (💤), nichts angefordert", z.knopf === "💤" && z.angefordert === 0, JSON.stringify(z));
  await page.close();

  console.log("Browser ohne Wake Lock:");
  page = await seite(ZIEL + "&ohne", true);
  const ohne = await page.evaluate(() => ({
    knopf: !!document.querySelector("[data-wachhalten-knopf]"),
    text: document.body.innerText,
  }));
  pruefe("kein Knopf", !ohne.knopf);
  pruefe("Hinweis in den Einstellungen", /kann den Bildschirm nicht wachhalten/.test(ohne.text));
  await page.close();

  pruefe("keine Seitenfehler", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `${fehler} Fehler` : "alles grün");
  process.exit(fehler ? 1 : 0);
})();
