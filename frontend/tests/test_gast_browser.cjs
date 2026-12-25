/* Gast-Benutzer im echten Browser (25.12.2026), Handy-Format.
 *
 * ?panel=gast: Gast-Ansicht gegen ein fetch-Doppel — nur Projekt-Terminals
 * (sid p:<projekt> der Gast-Verbindung, nie eine freie Shell), Dateien ab dem
 * Projektordner (↑ endet dort), kein Austausch, keine Admin-Aufrufe, Abmelden.
 * ?panel=benutzer: Benutzer-Verwaltung — Gast anlegen, Projekt anhaken →
 * Einrichtungs-Zeile, Claude-Anmeldung öffnet k:<konto>, abschalten, löschen.
 *
 *   cd frontend && npx vite build --config tests/vite.pruefstand.mjs
 *   python3 -m http.server 8177 --directory /tmp/pruefstand &
 *   docker run --rm --network=host -v "$PWD/tests:/t" -e NODE_PATH=/usr/src/app/node_modules \
 *     --entrypoint node zenika/alpine-chrome:with-puppeteer /t/test_gast_browser.cjs
 */
const puppeteer = require("puppeteer");

const BASIS = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

// Text des gerade sichtbaren Projekts (Terminal oder Dateien)
const sichtbar = (page) =>
  page.evaluate(() => {
    const el = [...document.querySelectorAll("[data-gast-ansicht] .absolute")].find((d) => d.offsetParent);
    const teil = el && [...el.children].find((c) => !c.classList.contains("hidden"));
    return teil ? teil.innerText : "";
  });
const hochGesperrt = (page) =>
  page.evaluate(() => {
    const el = [...document.querySelectorAll("[data-gast-ansicht] .absolute")].find((d) => d.offsetParent);
    return [...el.querySelectorAll("button")].find((b) => b.textContent.trim() === "↑" && b.offsetParent)?.disabled;
  });

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780, isMobile: true, hasTouch: true });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/403/.test(m.text()) && fehlerImLog.push(m.text()));
  const tippe = async (sel) => {
    await page.tap(sel);
    await warte(250);
  };

  console.log("Gast-Ansicht:");
  await page.goto(BASIS + "?panel=gast", { waitUntil: "networkidle0" });
  await warte(600);
  const knoepfe = await page.$$eval("[data-projekt]", (b) => b.map((x) => x.textContent));
  pruefe("zwei Projekte als Knöpfe", JSON.stringify(knoepfe) === '["fotobuch","karten"]', JSON.stringify(knoepfe));
  let urls = await page.evaluate(() => window.__wsUrls);
  pruefe(
    "Terminals nur als Projekt-sid der Gast-Verbindung",
    urls.length >= 1 && urls.every((u) => /\/ws\/ssh\/gast-erika\?sid=p(%3A|:)(fotobuch|karten)$/.test(u)),
    JSON.stringify(urls),
  );
  const termText = await sichtbar(page);
  pruefe("Terminal zeigt das Projekt", termText.includes("Willkommen in p:fotobuch"), termText.slice(0, 80));

  await tippe('[data-ansicht="dateien"]');
  await warte(300);
  let text = await sichtbar(page);
  pruefe("Dateien ab dem Projektordner", text.includes("/home/ich/fotobuch") && text.includes("README.md"), text.slice(0, 200));
  pruefe("keine Quellen-Leiste (Workspace)", !text.includes("Workspace"));
  pruefe("kein Austausch-Knopf 📥/📤", !text.includes("📥") && !text.includes("📤"));
  pruefe("↑ an der Projektwurzel gesperrt", (await hochGesperrt(page)) === true);
  await page.evaluate(() => {
    const el = [...document.querySelectorAll("[data-gast-ansicht] .absolute")].find((d) => d.offsetParent);
    const z = [...el.querySelectorAll("*")].find((b) => b.children.length === 0 && b.textContent.trim() === "arbeit" && b.offsetParent);
    z?.click();
  });
  await warte(400);
  text = await sichtbar(page);
  pruefe("Unterordner geöffnet, ↑ frei", text.includes("notiz.txt") && (await hochGesperrt(page)) === false, text.slice(0, 200));

  await tippe('[data-projekt="karten"]');
  await warte(400);
  text = await sichtbar(page);
  pruefe("Projektwechsel: Dateien von karten", text.includes("/home/ich/karten"), text.slice(0, 120));
  const aufrufe = await page.evaluate(() => window.__gast.map((a) => a.url));
  const fremd = aufrufe.filter((u) => !u.startsWith("/api/ich") && !u.startsWith("/api/remote/gast-erika/files"));
  pruefe("keine Admin-Aufrufe (connections, austausch, settings, events)", fremd.length === 0, JSON.stringify(fremd));
  const drinnen = aufrufe
    .filter((u) => u.startsWith("/api/remote/"))
    .every((u) => /path=%2Fhome%2Fich%2F(fotobuch|karten)/.test(u));
  pruefe("Dateiabrufe nur in den Projektordnern", drinnen, JSON.stringify(aufrufe));
  await tippe("[data-abmelden]");
  pruefe("Abmelden", await page.evaluate(() => window.__abgemeldet === true));

  console.log("Benutzer-Verwaltung:");
  await page.goto(BASIS + "?panel=benutzer", { waitUntil: "networkidle0" });
  await warte(300);
  const neu = await page.$$("[data-benutzer-neu] input");
  await neu[0].type("erika");
  await neu[1].type("lang-genug-1");
  const auswahl = await page.$$("[data-benutzer-neu] select");
  await auswahl[1].select("konto2");
  await tippe("[data-benutzer-neu] button");
  await warte(300);
  pruefe("Gast angelegt", !!(await page.$('[data-benutzer="erika"]')));
  pruefe("ohne Projekt keine Einrichtungs-Zeile", !(await page.$('[data-befehl="erika"]')));
  const post = await page.evaluate(() => window.__bn.find((a) => a.methode === "POST")?.body);
  pruefe(
    "Anlegen schickt Name, Passwort, Maschine, Konto",
    post && post.name === "erika" && post.passwort === "lang-genug-1" && post.quelle === "server" && post.konto === "konto2",
    JSON.stringify(post),
  );
  await tippe('[data-benutzer="erika"] [data-freigabe="fotobuch"]');
  await warte(300);
  const befehl = await page.$eval('[data-befehl="erika"]', (d) => d.textContent).catch(() => "");
  pruefe("Projekt angehakt → sudo-Zeile mit dem Projektordner", befehl.includes("sudo bash") && befehl.includes("/home/ich/fotobuch"), befehl);
  await page.evaluate(() =>
    [...document.querySelectorAll('[data-benutzer="erika"] button')].find((b) => b.textContent.includes("Claude anmelden")).click(),
  );
  const term = await page.evaluate(() => window.__terminal);
  pruefe("Claude anmelden öffnet k:konto2 auf der Gast-Verbindung", term && term.name === "gast-erika" && term.sid === "k:konto2", JSON.stringify(term));
  await tippe('[data-benutzer="erika"] input[type=checkbox]:not([data-freigabe])');
  await warte(300);
  const aus = await page.evaluate(() => window.__bn.filter((a) => a.methode === "PUT").pop()?.body);
  pruefe("abschalten schickt an:false", aus && aus.an === false, JSON.stringify(aus));
  await tippe('[data-benutzer="erika"] [data-benutzer-loeschen]');
  await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Löschen")?.click());
  await warte(400);
  pruefe("gelöscht", !(await page.$('[data-benutzer="erika"]')));
  const breite = await page.evaluate(() => document.documentElement.scrollWidth);
  pruefe("am Handy kein Querscrollen", breite <= 390, String(breite));

  pruefe("keine Fehler im Browser-Log", fehlerImLog.length === 0, JSON.stringify(fehlerImLog));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalle Prüfungen grün");
  process.exit(fehler ? 1 : 0);
})();
