/* Erinnerungen an den Menschen im echten Browser (Issue #70).
 *
 * Was ein Agent mit remind(fuer="mensch") hinterlegt — und was bei einem
 * Agenten fällig wird, bei dem niemand ist —, steht im Banner, bis der Mensch
 * „erledigt" sagt oder verschiebt. Geprüft im Handy-Format: Banner, die drei
 * Knöpfe, die Liste „Meine Erinnerungen" und das Verschieben per Auswahl.
 *
 * Aufruf wie test_agents_browser.cjs, mit ?panel=erinnerungen.
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=erinnerungen";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz ? `  ${zusatz}` : ""}`);
};
const text = (page) => page.$eval("body", (b) => b.innerText);
const klick = (page, beschriftung, nr = 0) =>
  page.$$eval(
    "button",
    (bs, b, n) => bs.filter((x) => x.textContent.trim() === b)[n].click(),
    beschriftung,
    nr,
  );
const posts = (page) => page.evaluate(() => window.__posts);
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780 });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && fehlerImLog.push(m.text()));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.waitForFunction(() => document.body.innerText.includes("Erinnerungen für dich"), { timeout: 8000 });

  console.log("Banner:");
  let t = await text(page);
  pruefe("zwei fällige Erinnerungen", /Erinnerungen für dich \(2\)/.test(t));
  pruefe("Text der Erinnerung an den Menschen", t.includes("Zählerstand im Serverraum ablesen"));
  pruefe("„dort liest niemand“ ist erklärt",
    t.includes("erp wollte sich erinnern — dort liest gerade niemand: Nachtlauf nachkontrollieren"));
  pruefe("Kommendes steht NICHT im Banner", !t.includes("Zertifikat läuft ab"));
  pruefe("kein waagerechtes Scrollen (390 px)",
    !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)));
  const hoehen = await page.$$eval("button", (bs) =>
    bs.filter((b) => /Erledigt|später|Morgen/.test(b.textContent)).map((b) => Math.round(b.getBoundingClientRect().height)));
  pruefe("Knöpfe sind am Handy treffbar (≥ 28 px)", hoehen.every((h) => h >= 28), hoehen.join("/"));

  await klick(page, "✓ Erledigt", 0);
  await page.waitForFunction(() => !document.body.innerText.includes("Zählerstand im Serverraum"), { timeout: 5000 });
  pruefe("„Erledigt“ schließt die Erinnerung",
    (await posts(page)).includes("/api/erinnerungen/mensch/zabbix/erin-0000000001 erledigt"), (await posts(page)).join(" | "));
  await klick(page, "Morgen erneut", 0);
  await page.waitForFunction(() => !document.body.innerText.includes("Erinnerungen für dich"), { timeout: 5000 });
  pruefe("„Morgen erneut“ verschiebt, das Banner verschwindet",
    (await posts(page)).includes("/api/erinnerungen/mensch/erp/erin-0000000002 morgen"));

  console.log("Liste „Meine Erinnerungen“:");
  // ohne Banner: der Push-Tipp bzw. 🔔 im Agenten-Panel öffnet die Liste
  await page.evaluate(() => window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: "erinnerungen" })));
  await page.waitForFunction(() => document.body.innerText.includes("Meine Erinnerungen"), { timeout: 5000 });
  await page.waitForFunction(() => document.body.innerText.includes("Zertifikat läuft ab"), { timeout: 5000 });
  t = await text(page);
  pruefe("Kommendes: offene und verschobene", /Kommend \(2\)/.test(t) && t.includes("verschoben auf"));
  pruefe("Erledigtes erst auf Wunsch", !t.includes("Zählerstand im Serverraum"));
  pruefe("Hinweis auf stumm geschalteten Agenten", t.includes("Kein Push für: erp."));
  // Verschieben per Auswahl statt Datumsfeld
  const optionen = await page.$$eval("select", (ss) => [...ss[0].options].map((o) => o.textContent));
  pruefe("Auswahl: 1 h, morgen, Montag, eigener Termin",
    ["in 1 Stunde", "morgen 8 Uhr", "nächsten Montag 8 Uhr", "eigener Termin …"].every((o) => optionen.includes(o)), optionen.join("|"));
  // die offene Erinnerung (Zertifikat) auf nächsten Montag legen
  await page.evaluate(() => {
    const karte = [...document.querySelectorAll("div.rounded.border")].find((d) => d.innerText.includes("Zertifikat läuft ab"));
    const s = karte.querySelector("select");
    s.value = "montag";
    s.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await page.waitForFunction(() => window.__posts.some((p) => p.endsWith("erin-0000000003 montag")), { timeout: 5000 });
  pruefe("Auswahl „nächsten Montag“ schickt die Aktion", true);
  await page.$eval("input[type=checkbox]", (c) => c.click());
  await page.waitForFunction(() => document.body.innerText.includes("Zählerstand im Serverraum"), { timeout: 5000 });
  pruefe("„auch Erledigte zeigen“ blendet sie ein", /Erledigt \(1\)/.test(await text(page)));
  pruefe("Liste passt aufs Handy",
    !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)));

  // Handy mit Touch (19.12.2026): das Banner stand mit allen Erinnerungen
  // ausgeklappt über dem Chat — vom Chat war nichts mehr zu sehen.
  console.log("Handy: Banner eingeklappt:");
  await page.setViewport({ width: 390, height: 780, hasTouch: true, isMobile: true });
  await page.evaluate(() => localStorage.clear());
  await page.goto(ZIEL + "&viele", { waitUntil: "networkidle0" });
  await page.waitForSelector("[data-erinnerungen-umschalten]");
  // eingeklappt (26.12.2026): keine eigene Zeile, nur „⏰ n“ in der Kopfleiste
  const banner = () => page.evaluate(() => {
    const b = document.querySelector("[data-erinnerungen-banner]");
    return b ? { zustand: b.dataset.erinnerungenBanner, h: Math.round(b.getBoundingClientRect().height), text: b.innerText }
      : { zustand: "zu", h: 0, text: "" };
  });
  let b = await banner();
  pruefe("am Handy ohne Eintrag eingeklappt", b.zustand === "zu", b.zustand);
  pruefe("eingeklappt keine eigene Zeile", b.h === 0, b.h);
  const abz = await page.$eval("[data-erinnerungen-umschalten]", (x) => x.textContent.trim());
  pruefe("…Abzeichen mit Zahl (⏰ 8)", abz === "⏰ 8", abz);
  pruefe("…ohne Knöpfe", !(await page.$$eval("button", (bs) => bs.some((x) => x.textContent.includes("Erledigt")))));
  await page.tap("[data-erinnerungen-umschalten]");
  await warte(150);
  b = await banner();
  pruefe("Tipp klappt auf", b.zustand === "auf" && b.text.includes("Erledigt"), b.zustand);
  pruefe("aufgeklappt höchstens ~45 % der Höhe (8 lange Erinnerungen)", b.h <= 780 * 0.45, b.h);
  const scrollt = await page.$eval("[data-erinnerungen-banner] > div:last-child", (l) => l.scrollHeight > l.clientHeight);
  pruefe("…und scrollt in sich", scrollt);
  await page.reload({ waitUntil: "networkidle0" });
  await page.waitForSelector("[data-erinnerungen-banner]");
  pruefe("aufgeklappt: Kopf mit Zahl", (await banner()).text.includes("Erinnerungen für dich (8)"));
  pruefe("Zustand je Gerät gemerkt (nach Neuladen auf)", (await banner()).zustand === "auf");
  await page.tap("[data-erinnerungen-umschalten]");
  await warte(100);
  pruefe("wieder zu (Abzeichen)", (await banner()).zustand === "zu");
  await page.tap("[data-erinnerungen-umschalten]");
  await warte(100);
  await page.tap("[data-erinnerungen-einklappen]");
  await warte(100);
  pruefe("Kopf im Banner klappt auch zu", (await banner()).zustand === "zu");

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
