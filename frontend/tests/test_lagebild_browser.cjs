/* Lagebild-Dialog im echten Browser (20.12.2026), Handy-Format.
 *
 * Gegen das fetch-Doppel im Prüfstand (?panel=lagebild): Stand und Fehler
 * des letzten Laufs, Idee von unterwegs abhaken, Vorschlag bestätigen /
 * streichen, Abhängigkeit erledigt, Projekt „unterwegs“ freischalten +
 * Sperrliste speichern, Vorhaben bearbeiten, Seite aufklappen, Lauf starten
 * (läuft → fertig), Doc-Link.
 *
 *   cd frontend && npx vite build --config tests/vite.pruefstand.mjs
 *   python3 -m http.server 8177 --directory /tmp/pruefstand &
 *   docker run --rm --network=host -v "$PWD/tests:/t" -e NODE_PATH=/usr/src/app/node_modules \
 *     --entrypoint node zenika/alpine-chrome:with-puppeteer /t/test_lagebild_browser.cjs
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=lagebild";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780, isMobile: true, hasTouch: true });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && fehlerImLog.push(m.text()));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });

  const text = (sel) => page.$eval(sel, (d) => d.innerText.replace(/\s+/g, " "));
  const aufrufe = () => page.evaluate(() => window.__lb);
  const tippe = async (sel) => { await page.tap(sel); await warte(150); };
  const knopfMit = (bereich, inhalt) => page.evaluateHandle((b, i) =>
    [...document.querySelectorAll(`${b} button`)].find((x) => x.textContent.trim() === i), bereich, inhalt);

  console.log("Öffnen:");
  await tippe("[data-lagebild-knopf]");
  await page.waitForSelector("[data-lagebild]", { timeout: 5000 });
  const status = await text("[data-lagebild-status]");
  pruefe("Stand des letzten Laufs", /Letzter Lauf 21\.12\. 03:04: 1 erneuert, 1 Fehler/.test(status), status);
  pruefe("Fehler des Laufs genannt", (await text("[data-lagebild]")).includes("podcast: Zeit überschritten"));
  pruefe("Doc-Link zum Konto Firma", await page.$$eval("a", (as) => as.some((a) => a.href.includes("ABCdef1234567890") && a.textContent.includes("Firma") && a.target === "_blank")));
  pruefe("Vorhaben mit Kurz-Zeile", (await text("[data-lagebild-vorhaben]")).includes("Engpass ist die Steuernummer."));
  pruefe("Projekte mit Kurz-Zeile", (await text("[data-projekt=app-eins]")).includes("Die App ist im Store-Test."));
  const breite = await page.evaluate(() => document.documentElement.scrollWidth);
  pruefe("kein waagrechtes Scrollen am Handy", breite <= 390, `scrollWidth ${breite}`);

  console.log("Von unterwegs:");
  pruefe("Idee mit Projekt sichtbar", (await text("[data-lagebild-unterwegs]")).includes("app-eins Nachtmodus für die App"));
  await (await knopfMit("[data-lagebild-unterwegs]", "✓")).tap();
  await warte(300);
  pruefe("abgehakt → weg", !(await page.$("[data-lagebild-unterwegs]")));
  pruefe("…und an den Server", (await aufrufe()).some((a) => a.url.endsWith("/unterwegs/aaaaaaaaaaaa") && a.body.erledigt === true));

  console.log("Abhängigkeiten:");
  pruefe("Vorschlag als vermutet", (await text("[data-vorschlag]")).includes("podcast braucht von app-eins: Link zur App (vermutet)"));
  await page.tap("[data-vorschlag] button");
  await warte(300);
  const nachher = await text("[data-lagebild-abh]");
  pruefe("bestätigt → feste Abhängigkeit", !(await page.$("[data-vorschlag]")) && nachher.includes("Link zur App"));
  pruefe("bestätigen schickt von/braucht_von/was", (await aufrufe()).some((a) => a.body?.aktion === "bestaetigen" && a.body.braucht_von === "app-eins" && a.body.was === "Link zur App"));
  await (await knopfMit("[data-lagebild-abh] [data-bestaetigt]", "erledigt")).tap();
  await warte(300);
  pruefe("erledigt → durchgestrichen", await page.$eval("[data-bestaetigt] span", (s) => s.className.includes("line-through")));

  console.log("Projekt einstellen:");
  pruefe("Speichern-Leiste erst nach Änderung", !(await page.$("[data-lagebild-speichern]")));
  await page.select("[data-projekt=firma] select", "konto2");
  await tippe("[data-projekt=firma] button");
  await page.waitForSelector("[data-lagebild-seite=firma]", { timeout: 3000 });
  pruefe("Seite aufgeklappt", (await text("[data-lagebild-seite=firma]")).includes("Seite von firma"));
  await page.type("[data-projekt=firma] input", "fahrplan-intern.md");
  await tippe("[data-lagebild-speichern]");
  await warte(300);
  const put = (await aufrufe()).filter((a) => a.methode === "PUT").pop();
  pruefe("Freischaltung + Sperre gespeichert", put && put.body.projekte.firma.unterwegs === "konto2"
    && put.body.projekte.firma.sperre === "fahrplan-intern.md"
    && put.body.projekte["podcast"].sperre === "folgen/*.yaml", JSON.stringify(put?.body?.projekte));
  pruefe("Leiste danach weg", !(await page.$("[data-lagebild-speichern]")));

  console.log("Vorhaben bearbeiten:");
  await (await knopfMit("[data-lagebild-vorhaben]", "✎")).tap();
  await page.waitForSelector("[data-vorhaben-bearbeiten]");
  await page.$$eval("[data-vorhaben-bearbeiten] label", (ls) => ls.find((l) => l.textContent.trim() === "firma").querySelector("input").click());
  await tippe("[data-lagebild-speichern]");
  await warte(300);
  const put2 = (await aufrufe()).filter((a) => a.methode === "PUT").pop();
  pruefe("Mitglied ergänzt", JSON.stringify(put2.body.vorhaben[0].mitglieder) === JSON.stringify(["app-eins", "podcast", "firma"]), JSON.stringify(put2.body.vorhaben));

  console.log("Lauf:");
  await tippe("[data-lagebild-jetzt]");
  await warte(300);
  pruefe("läuft-Anzeige", (await text("[data-lagebild-status]")).includes("Läuft seit"));
  pruefe("Knopf gesperrt, solange es läuft", await page.$eval("[data-lagebild-jetzt]", (b) => b.disabled));
  await warte(5600);
  pruefe("nach dem Nachsehen wieder fertig", (await text("[data-lagebild-status]")).includes("Letzter Lauf"));
  pruefe("Lauf ohne Einschränkung angestoßen", (await aufrufe()).some((a) => a.url === "/api/lagebild/lauf" && a.body.nur === null));

  pruefe("keine Fehler im Browser-Log", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalle Prüfungen grün");
  process.exit(fehler ? 1 : 0);
})();
