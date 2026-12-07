/* Übersicht „Gesundheit" im echten Browser (Issue #77), Handy und PC.
 *
 * Je Maschine eine Karte mit acht Angaben und Ampeln (die achte, Issue #82:
 * die Claude-Sitzungen der Maschine samt Knopf „Frische Sitzung“). Geprüft wird, was der
 * Mensch sehen soll: erst der gemerkte Stand, dann EINE Abfrage der Maschinen
 * (kein Dauer-Poll), „liest: niemand" samt Alter der ältesten Post, der seit
 * elf Tagen hängende Watcher-Task, die veraltete Claude-Code-Version mit dem
 * Knopf zum Aktualisieren — und der Sprung ins Postfach des Agenten.
 *
 * Aufruf wie test_agents_browser.cjs (?panel=agenten).
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=agenten";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780 });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && fehlerImLog.push(m.text()));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.waitForFunction(() => document.body.innerText.includes("PMNB029"), { timeout: 8000 });

  const karte = (agent) => page.$eval(`[data-gesundheit] [data-agent=${agent}]`, (d) => d.innerText.replace(/\s+/g, " "));
  const ampel = (agent, spalte) => page.$eval(`[data-agent=${agent}] [data-spalte=${spalte}] [data-ampel]`, (s) => s.dataset.ampel);
  const gesamt = (agent) => page.$eval(`[data-agent=${agent}] > div [data-ampel]`, (s) => s.dataset.ampel);
  const abrufe = () => page.evaluate(() => window.__gesundheit || []);

  console.log("Öffnen (Handy):");
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "🩺").click());
  await page.waitForSelector("[data-gesundheit]", { timeout: 5000 });
  await page.waitForFunction(() => document.querySelector("[data-agent=zabbix]").innerText.includes("2.1.300"), { timeout: 8000 });
  const liste = await abrufe();
  pruefe("erst der gemerkte Stand, dann EINE Abfrage der Maschinen",
    liste.length === 2 && !liste[0].includes("frisch") && liste[1].includes("frisch=1"), liste.join(" | "));
  await warte(1500);
  pruefe("kein Dauer-Poll", (await abrufe()).length === 2, (await abrufe()).join(" | "));

  console.log("Was man sieht:");
  const z = await karte("zabbix");
  pruefe("„liest: niemand“ und das Alter der ältesten Post",
    /Liest das Postfach niemand/.test(z) && z.includes("5× task, 2× message · älteste seit 16 Tage"), z);
  pruefe("der hängende Watcher-Task fällt auf", z.includes("in Arbeit: Watcher · 11 Tage"), z);
  pruefe("Ampeln: liest rot, Post rot, Claude Code gelb (veraltet)",
    (await ampel("zabbix", "liest")) === "rot" && (await ampel("zabbix", "post")) === "rot" && (await ampel("zabbix", "claude")) === "gelb");
  pruefe("Gesamt-Ampel der Karte zeigt das Schlimmste", (await gesamt("zabbix")) === "rot" && (await gesamt("PMNB029")) === "gruen");
  const p = await karte("PMNB029");
  pruefe("gesunde Maschine: Version, Abo, Tunnel, Sitzung liest",
    p.includes("2.1.337") && p.includes("max · bis 2099-01-01") && p.includes("Tunnel steht") && /Liest das Postfach Sitzung/.test(p), p);
  const o = await karte("orchestrator");
  pruefe("reines Postfach: nur die Post-Angaben", o.includes("nur ein Postfach") && o.includes("5× message"), o);
  pruefe("keine Mail-Adresse in der Übersicht", !/@[a-z]/i.test(await page.$eval("[data-gesundheit]", (d) => d.innerText)));
  pruefe("Karten passen aufs Handy (390 px)",
    !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1))
      && (await page.$$eval("[data-gesundheit] [data-spalte]", (ss) => ss.every((s) => s.getBoundingClientRect().right <= window.innerWidth))));
  pruefe("Hinweis-Zustand steht dabei", (await page.$eval("[data-gesundheit]", (d) => d.innerText)).includes("„niemand liest“ ist aus"));

  console.log("Knöpfe:");
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "jetzt prüfen").click());
  await page.waitForFunction(() => (window.__gesundheit || []).length === 3, { timeout: 5000 });
  pruefe("„jetzt prüfen“ fragt die Maschinen erneut", (await abrufe())[2].includes("frisch=1"));
  await page.$$eval("[data-agent=zabbix] button", (bs) => bs.find((b) => b.textContent.trim() === "Claude Code aktualisieren").click());
  await page.waitForFunction(() => document.body.innerText.includes("„claude update“ ausführen?"), { timeout: 5000 });
  pruefe("vor der Bestätigung kein Update", !(await abrufe()).some((a) => a.includes("claude-update")));
  await page.$$eval("button", (bs) => bs.filter((b) => ["Aktualisieren", "Refresh"].includes(b.textContent.trim())).pop().click());
  await page.waitForFunction(() => document.querySelector("[data-agent=zabbix]").innerText.includes("Claude Code ist aktuell"), { timeout: 5000 });
  pruefe("Update läuft per Knopf, die Ausgabe steht an der Karte", (await abrufe()).some((a) => a === "POST /api/gesundheit/zabbix/claude-update"));
  pruefe("ein reines Postfach hat keinen Update-Knopf",
    !(await page.$$eval("[data-agent=orchestrator] button", (bs) => bs.some((b) => b.textContent.includes("aktualisieren")))));

  console.log("Claude-Sitzungen (Issue #82):");
  const zs = await karte("zabbix");
  pruefe("Spalte zeigt die größte Sitzung: Kontext, Alter, Anzahl",
    zs.includes("Claude-Sitzung Kontext 470k · 13 Tage · 2 Sitzungen"), zs);
  pruefe("Sitzungs-Ampel rot, ohne Befund grau",
    (await ampel("zabbix", "sitzung")) === "rot" && (await ampel("PMNB029", "sitzung")) === "grau");
  pruefe("ohne Sitzungs-Befund: „noch nicht geprüft“", (await karte("PMNB029")).includes("Claude-Sitzung noch nicht geprüft"));
  await page.$eval("[data-agent=zabbix] [data-sitzungen] summary", (s) => s.click());
  const zeilen = await page.$$eval("[data-agent=zabbix] [data-sitzung]", (ds) => ds.map((d) => d.innerText.replace(/\s+/g, " ")));
  pruefe("aufgeklappt: je Sitzung Projekt, Kontext, Alter, Kompaktierungen, Subagenten",
    zeilen.length === 2 && zeilen[0].includes("gehaeuse") && zeilen[0].includes("Kontext 470k") && zeilen[0].includes("seit 13 Tage")
      && zeilen[0].includes("22 Kompaktierungen") && zeilen[0].includes("41 Subagenten") && zeilen[1].includes("arbeitet"), zeilen.join(" | "));
  await page.$$eval("[data-agent=zabbix] [data-sitzung] button", (bs) => bs[0].click());
  await page.waitForFunction(() => document.body.innerText.includes("dann folgt /clear."), { timeout: 5000 });
  pruefe("„Frische Sitzung“ fragt erst nach", !(await page.evaluate(() => window.__frisch)));
  await page.$$eval("button", (bs) => bs.filter((b) => ["Frische Sitzung", "Fresh session"].includes(b.textContent.trim())).pop().click());
  await page.waitForSelector("[data-frisch-ergebnis]", { timeout: 5000 });
  pruefe("nach dem Ja: die richtige Sitzung geht an den Server, das Ergebnis steht an der Zeile",
    (await page.evaluate(() => window.__frisch?.sitzung)) === "5e551011-aaaa-4bbb-8ccc-000000000001"
      && (await page.$eval("[data-frisch-ergebnis]", (s) => s.innerText)).includes("Helfer gestartet"));
  pruefe("Sitzungszeilen passen aufs Handy",
    await page.$$eval("[data-agent=zabbix] [data-sitzung]", (ds) => ds.every((d) => d.getBoundingClientRect().right <= window.innerWidth)));
  pruefe("Ampel-Schwellen stehen dabei", (await page.$eval("[data-gesundheit]", (d) => d.innerText)).includes("Sitzungs-Ampel: gelb ab 300k"));

  console.log("PC-Breite:");
  await page.setViewport({ width: 1280, height: 800 });
  await warte(200);
  const oben = await page.$$eval("[data-agent=PMNB029] [data-spalte]", (ss) => ss.map((s) => Math.round(s.getBoundingClientRect().top)));
  pruefe("am PC stehen die acht Angaben nebeneinander", oben.length === 8 && new Set(oben).size === 1, oben.join("/"));

  console.log("Sprung ins Postfach:");
  await page.$$eval("[data-agent=erp] button, [data-agent=zabbix] button", (bs) => bs.find((b) => b.textContent.trim() === "zabbix").click());
  await page.waitForFunction(() => !document.querySelector("[data-gesundheit]"), { timeout: 5000 });
  pruefe("Klick auf den Agenten schließt die Übersicht", true);

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
