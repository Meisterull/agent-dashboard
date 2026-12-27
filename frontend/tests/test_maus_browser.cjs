/* Maus für die App oder zum Markieren — im echten Browser (Issue #68).
 *
 * Echtes xterm.js mit dem Schalter aus src/termMaus.js, dem Hinweis oben
 * rechts, dem 🖱/✂-Knopf der Tastenleiste und dem Einstellungs-Abschnitt.
 * Geprüft wird die Akzeptanz aus dem Issue: Maus-Reporting per \x1b[?1000h
 * einschalten; im Modus „Markieren" gibt es keine Klasse enable-mouse-events
 * und Ziehen markiert; zurück auf „App" bekommt die App ihre Maus wieder,
 * ohne neu zu zeichnen; ?1000;1049h schaltet weiter den Alternativpuffer;
 * der Hinweis folgt den Stufen aus/kurz/immer und überlebt das Neuladen.
 *
 * Aufruf wie test_agents_browser.cjs, mit ?panel=maus.
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=maus";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  // 🖱/✂ liegt seit 27.12.2026 hinter „⋯“ in der Tastenleiste — aufgeklappt starten
  await page.evaluateOnNewDocument(() => localStorage.setItem("ui.tastenMehr", "1"));
  await page.setViewport({ width: 1000, height: 700 });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && fehlerImLog.push(m.text()));

  const schreibe = (daten) =>
    page.evaluate((d) => new Promise((r) => window.__term.write(d, r)), daten);
  // nach einem write noch einen Durchlauf des Schreibpuffers abwarten (unsere
  // eigenen Folgen werden hinter den laufenden Daten eingereiht)
  const ruhe = () => page.evaluate(() => new Promise((r) => window.__term.write("", () => setTimeout(r, 30))));
  const mausAn = () => page.evaluate(() => window.__term.element.classList.contains("enable-mouse-events"));
  const hinweis = () =>
    page.evaluate(() => {
      const h = document.querySelector("[data-maus-hinweis]");
      return h ? { art: h.dataset.mausHinweis, text: h.innerText } : null;
    });
  const schalter = () => page.$eval("[data-maus-schalter]", (b) => b.dataset.mausSchalter);
  const auswahl = () => page.evaluate(() => window.__term.getSelection());
  const gesendet = () => page.evaluate(() => window.__gesendet.join(""));
  const leeren = () => page.evaluate(() => { window.__gesendet.length = 0; window.__term.clearSelection(); });
  const ziehen = async () => {
    const r = await page.$eval(".xterm-screen", (s) => {
      const b = s.getBoundingClientRect();
      return { x: b.left, y: b.top };
    });
    await page.mouse.move(r.x + 10, r.y + 25);
    await page.mouse.down();
    await page.mouse.move(r.x + 160, r.y + 25, { steps: 6 });
    await page.mouse.up();
    await warte(50);
  };
  const laden = async () => {
    await page.goto(ZIEL, { waitUntil: "networkidle0" });
    await page.waitForFunction(() => window.__term && window.__maus, { timeout: 8000 });
  };

  await laden();
  console.log("Modus App (wie bisher):");
  pruefe("Start: 🖱, kein Hinweis", (await schalter()) === "app" && (await hinweis()) === null);
  await schreibe("\x1b[?1000h\x1b[?1006h");
  await ruhe();
  pruefe("?1000h: die App bekommt die Maus", await mausAn());
  let h = await hinweis();
  pruefe("Hinweis „App steuert die Maus“ erscheint", h?.art === "app" && h.text.includes("App steuert die Maus"), JSON.stringify(h));
  await ziehen();
  pruefe("Ziehen markiert nichts, geht als Maus-Report an die App",
    (await auswahl()) === "" && (await gesendet()).includes("\x1b[<0;"), JSON.stringify(await gesendet()));
  // Rechtsklick + „Einfügen“ (Projekt-Terminal, tmux mouse on): der Klick darf
  // NICHT an die App gehen (tmux öffnete sonst sein Menü und fraß den Text),
  // das Browser-Menü muss trotzdem kommen und der Text im Terminal landen.
  await leeren();
  await page.evaluate(() => {
    window.__kontextmenue = 0;
    document.addEventListener("contextmenu", (e) => { window.__kontextmenue++; e.preventDefault(); });
  });
  {
    const [x, y] = await page.$eval(".xterm-screen", (s) => { const b = s.getBoundingClientRect(); return [b.left + 60, b.top + 40]; });
    await page.mouse.click(x, y, { button: "right" });
    await warte(50);
  }
  pruefe("Rechtsklick geht NICHT als Maus-Report an die App", (await gesendet()) === "", JSON.stringify(await gesendet()));
  pruefe("…das Browser-Menü (contextmenu) kommt trotzdem", (await page.evaluate(() => window.__kontextmenue)) === 1);
  await page.evaluate(() => {
    const ta = window.__term.textarea;
    const dt = new DataTransfer();
    dt.setData("text/plain", "eingefuegt 123");
    ta.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  });
  pruefe("„Einfügen“ landet als Text im Terminal", (await gesendet()) === "eingefuegt 123", JSON.stringify(await gesendet()));
  await leeren();
  await ziehen();
  pruefe("Gegenprobe: Linksklick geht weiter an die App", (await gesendet()).includes("\x1b[<0;"), JSON.stringify(await gesendet()));
  await warte(4300);
  pruefe("Stufe „kurz“: nach 4 s ist der Hinweis weg", (await hinweis()) === null);

  console.log("Modus Markieren:");
  await leeren();
  await page.click("[data-maus-schalter]");
  await ruhe();
  pruefe("Schalter zeigt ✂", (await schalter()) === "markieren");
  pruefe("keine Klasse enable-mouse-events mehr", !(await mausAn()));
  h = await hinweis();
  pruefe("Hinweis nennt den Rückweg", h?.art === "markieren" && h.text.includes("Markieren — Maus für App"), JSON.stringify(h));
  await ziehen();
  const markiert = await auswahl();
  pruefe("Ziehen markiert ganz normal", markiert.length > 5 && "Zeile 2 mit etwas Text".includes(markiert.trim().slice(0, 8)), JSON.stringify(markiert));
  pruefe("…und die App bekommt keinen Maus-Report", !(await gesendet()).includes("\x1b[<"), JSON.stringify(await gesendet()));
  // eine App, die die Maus JETZT (neu) anfordert, bekommt sie auch nicht
  await schreibe("\x1b[?1000l\x1b[?1002h");
  await ruhe();
  pruefe("neue Maus-Anforderung wird zurückgehalten", !(await mausAn()));
  // gemischte Folge: Alternativpuffer schaltet, Maus bleibt aus
  await schreibe("\x1b[?1000;1049h");
  pruefe("?1000;1049h schaltet den Alternativpuffer",
    (await page.evaluate(() => window.__term.buffer.active.type)) === "alternate");
  await ruhe();
  pruefe("…ohne dass die Maus an die App geht", !(await mausAn()));
  // Mausrad im Alternativpuffer: keine Pfeiltasten in die App
  await leeren();
  const mitte = await page.$eval(".xterm-screen", (s) => { const b = s.getBoundingClientRect(); return [b.left + 80, b.top + 60]; });
  await page.mouse.move(...mitte);
  await page.mouse.wheel({ deltaY: -240 });
  await warte(150);
  pruefe("Mausrad schickt keine Pfeiltasten in die App", (await gesendet()) === "", JSON.stringify(await gesendet()));
  pruefe("…und meldet es (Hinweis im Terminal)",
    (await page.evaluate(() => window.__radGesperrt)).length === 1);

  console.log("Zurück auf App:");
  await page.click("[data-maus-schalter]");
  await ruhe();
  pruefe("die App hat die Maus wieder — ohne dass sie neu anfragt", (await mausAn()) && (await schalter()) === "app");
  await leeren();
  await page.mouse.move(...mitte); // der Klick auf den Schalter hat den Zeiger weggeführt
  await page.mouse.wheel({ deltaY: -120 });
  await warte(150);
  pruefe("Mausrad geht wieder als Report an die App", (await gesendet()).includes("\x1b[<64;"), JSON.stringify(await gesendet()));
  await schreibe("\x1b[?1049l");

  console.log("Hinweis-Stufen (je Gerät):");
  await page.$$eval("[data-wahl=hinweis] button", (bs) => bs.find((b) => b.textContent === "immer").click());
  await warte(4300);
  h = await hinweis();
  pruefe("„immer“: der Hinweis bleibt stehen", h?.art === "app", JSON.stringify(h));
  await laden();
  await schreibe("\x1b[?1000h");
  await ruhe();
  pruefe("Stufe überlebt das Neuladen",
    (await page.evaluate(() => localStorage.getItem("term.mausHinweis"))) === "immer" && (await hinweis())?.art === "app");
  // ✕ am Hinweis: Stufe „aus", kurzer Rückweg-Hinweis, treffbar am Handy
  const kreuz = await page.$eval("[data-maus-hinweis] button", (b) => {
    const r = b.getBoundingClientRect();
    return [Math.round(r.width), Math.round(r.height), getComputedStyle(b).pointerEvents];
  });
  pruefe("✕ ist mindestens 32 px groß und nimmt Zeiger an", kreuz[0] >= 32 && kreuz[1] >= 32 && kreuz[2] === "auto", kreuz.join("/"));
  pruefe("der Hinweis selbst lässt Klicks zum Terminal durch",
    (await page.$eval("[data-maus-hinweis]", (d) => getComputedStyle(d).pointerEvents)) === "none");
  await page.click("[data-maus-hinweis] button");
  h = await hinweis();
  pruefe("✕ schaltet auf „aus“ und nennt den Rückweg",
    h?.art === "rueckweg" && h.text.includes("Einstellungen → Terminal")
      && (await page.evaluate(() => localStorage.getItem("term.mausHinweis"))) === "aus", JSON.stringify(h));
  pruefe("die Einstellung zeigt es sofort",
    (await page.$eval("[data-wahl=hinweis] button[aria-pressed=true]", (b) => b.textContent)) === "aus");
  await warte(4300);
  await schreibe("\x1b[?1000l");
  await schreibe("\x1b[?1000h");
  await ruhe();
  pruefe("Stufe „aus“: kein Hinweis mehr, die Maus-Übernahme selbst bleibt", (await hinweis()) === null && (await mausAn()));
  await page.click("[data-maus-schalter]");
  await ruhe();
  await ziehen();
  pruefe("Markieren geht auch ohne Hinweis", (await auswahl()).length > 5 && (await hinweis()) === null);

  console.log("Standard für neue Terminals:");
  await page.$$eval("[data-wahl=standard] button", (bs) => bs.find((b) => b.textContent.includes("Markieren")).click());
  await laden();
  pruefe("neues Terminal startet mit ✂", (await schalter()) === "markieren");
  await schreibe("\x1b[?1000h\x1b[?1006h");
  await ruhe();
  pruefe("…und hält die Maus von Anfang an zurück", !(await mausAn()));
  await ziehen();
  pruefe("…Ziehen markiert", (await auswahl()).length > 5);

  console.log("Handy (Finger):");
  // Der Standard steht noch auf ✂. Im Alternativpuffer (tmux, Claude-Code-
  // Ansicht) würde ein Wisch als Mausrad zu Pfeiltasten — stattdessen meldet
  // der Schalter „Finger", und Terminal.jsx öffnet den Kopier-Modus.
  await page.setViewport({ width: 390, height: 780, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  await laden();
  await schreibe("\x1b[?1000h\x1b[?1006h\x1b[?1049h");
  await ruhe();
  await leeren();
  const wisch = async (dy) => {
    const [x, y] = await page.$eval(".xterm-screen", (s) => { const b = s.getBoundingClientRect(); return [b.left + 120, b.top + 80]; });
    await page.touchscreen.touchStart(x, y);
    for (let i = 1; i <= 20; i++) await page.touchscreen.touchMove(x, y + (dy * i) / 20);
    await page.touchscreen.touchEnd();
    await warte(100);
  };
  await wisch(200);
  const gemeldet = await page.evaluate(() => window.__radGesperrt);
  pruefe("Wisch im Alternativpuffer: keine Pfeiltasten in die App", (await gesendet()) === "", JSON.stringify(await gesendet()));
  pruefe("…sondern EINE Meldung „Finger“ (→ Kopier-Modus)", gemeldet.length === 1 && gemeldet[0].finger === true, JSON.stringify(gemeldet));
  // Normalpuffer mit Verlauf: der Finger blättert weiter im xterm-Verlauf
  await schreibe("\x1b[?1049l" + Array.from({ length: 80 }, (_, i) => `Verlauf ${i}\r\n`).join(""));
  await ruhe();
  const vorher = await page.evaluate(() => window.__term.buffer.active.viewportY);
  await wisch(200);
  const nachher = await page.evaluate(() => window.__term.buffer.active.viewportY);
  pruefe("Normalpuffer: Wischen blättert im eigenen Verlauf", nachher < vorher, `${vorher} → ${nachher}`);
  const leiste = await page.$eval("[data-maus-schalter]", (b) => { const r = b.getBoundingClientRect(); return Math.round(r.height); });
  pruefe("Schalter in der Tastenleiste ist am Handy treffbar", leiste >= 28, `${leiste}px`);


  // Projekt-Terminal (tmux, `mouse on`): tmux blättert je Rad-Meldung 5 Zeilen.
  // Finger und Touchpad dürfen darum nur je 5 Zeilen Weg EINE Meldung schicken —
  // vorher wurde jede Zeile zu einer Meldung, der Verlauf schoss 5× zu schnell.
  console.log("Projekt-Terminal (tmux): Rad-Drossel:");
  const zaehle = async () => ((await gesendet()).match(/\x1b\[<6[45];/g) || []).length;
  for (const tmux of [false, true]) {
    // frühere Schritte haben „Markieren“ als Standard gemerkt — hier gilt „App“
    await page.evaluate(() => localStorage.setItem("term.mausStandard", "app"));
    // Wisch-Tempo 1× = Finger 1:1 (Standard ist 2×, eigener Fall unten)
    await page.evaluate(() => localStorage.setItem("term.wischTempo", "1"));
    await page.goto(ZIEL + (tmux ? "&tmux" : ""), { waitUntil: "networkidle0" });
    await page.waitForFunction(() => window.__term && window.__maus, { timeout: 8000 });
    await schreibe("\x1b[?1000h\x1b[?1006h\x1b[?1049h");
    await ruhe();
    await leeren();
    const zeile = await page.evaluate(() => document.querySelector(".xterm-screen").clientHeight / window.__term.rows);
    const z = Math.round(zeile * 20);
    await wisch(z); // 20 Zeilen Fingerweg
    const n = await zaehle();
    if (tmux) pruefe("tmux: 20 Zeilen Wisch → 4 Rad-Meldungen (× 5 Zeilen in tmux)", n === 4, `${n}`);
    else pruefe("Gegenprobe ohne Drossel: 20 Zeilen Wisch → ~20 Meldungen", n >= 18, `${n}`);
    if (tmux) {
      const roh = await gesendet();
      pruefe("…Richtung nach oben (Finger runter = zurückblättern)", /\x1b\[<64;/.test(roh) && !/\x1b\[<65;/.test(roh), JSON.stringify(roh.slice(0, 40)));
    }
  }
  // Wisch-Tempo (15.12.2026): 3× → 20 Zeilen Fingerweg = 60 Zeilen = 12 Meldungen;
  // ohne Eintrag gilt 2× (Standard). Gelesen beim Aufsetzen, kein Neuladen nötig.
  for (const [wert, soll] of [["3", 12], [null, 8]]) {
    await page.evaluate((w) => (w ? localStorage.setItem("term.wischTempo", w) : localStorage.removeItem("term.wischTempo")), wert);
    await leeren();
    const zeile = await page.evaluate(() => document.querySelector(".xterm-screen").clientHeight / window.__term.rows);
    // gezählt direkt beim Loslassen — danach rollt der Schwung (auch im Tempo) weiter
    const [x, y] = await page.$eval(".xterm-screen", (s) => { const b = s.getBoundingClientRect(); return [b.left + 120, b.top + 80]; });
    await page.touchscreen.touchStart(x, y);
    for (let i = 1; i <= 20; i++) await page.touchscreen.touchMove(x, y + (Math.round(zeile * 20) * i) / 20);
    const n = await zaehle();
    await page.touchscreen.touchEnd();
    await page.touchscreen.touchStart(x, y); // Schwung fangen, damit er den nächsten Fall nicht stört
    await page.touchscreen.touchEnd();
    await warte(100);
    pruefe(`Wisch-Tempo ${wert ? wert + "×" : "Standard (2×)"}: 20 Zeilen Wisch → ${soll} Meldungen`, n === soll, `${n}`);
  }
  await page.evaluate(() => localStorage.setItem("term.wischTempo", "1"));
  // Schwung (15.12.2026): ein schneller Wisch rollt nach dem Loslassen weiter
  // und läuft aus — vorher lief tmux nur genau so weit wie der Finger.
  {
    await leeren();
    const zeile = await page.evaluate(() => document.querySelector(".xterm-screen").clientHeight / window.__term.rows);
    const [x, y] = await page.$eval(".xterm-screen", (s) => { const b = s.getBoundingClientRect(); return [b.left + 120, b.top + 80]; });
    await page.touchscreen.touchStart(x, y);
    for (let i = 1; i <= 6; i++) await page.touchscreen.touchMove(x, y + Math.round(zeile * 20 * i / 6));
    await page.touchscreen.touchEnd();
    const sofort = await zaehle();
    await warte(2500);
    const spaeter = await zaehle();
    pruefe(`Schneller Wisch rollt weiter (${sofort} → ${spaeter} Meldungen à 5 Zeilen)`, spaeter > sofort, `${sofort} → ${spaeter}`);
    const n1 = await zaehle();
    await warte(500);
    pruefe("…und läuft von selbst aus", (await zaehle()) === n1);
    // langsam, Finger ruht vor dem Loslassen → kein Schwung
    await leeren();
    await page.touchscreen.touchStart(x, y);
    for (let i = 1; i <= 10; i++) {
      await page.touchscreen.touchMove(x, y + Math.round(zeile * 10 * i / 10));
      await warte(40);
    }
    await warte(250);
    await page.touchscreen.touchEnd();
    const ruhig = await zaehle();
    await warte(1000);
    pruefe("Langsam gelesen, Finger ruht → kein Weiterrollen", (await zaehle()) === ruhig, `${ruhig} → ${await zaehle()}`);
    // Finger fängt den Schwung
    await leeren();
    await page.touchscreen.touchStart(x, y);
    for (let i = 1; i <= 6; i++) await page.touchscreen.touchMove(x, y + Math.round(zeile * 20 * i / 6));
    await page.touchscreen.touchEnd();
    await warte(80);
    await page.touchscreen.touchStart(x, y);
    const gefangen = await zaehle();
    await warte(600);
    pruefe("Aufsetzen hält den Schwung an", (await zaehle()) === gefangen, `${gefangen} → ${await zaehle()}`);
    await page.touchscreen.touchEnd();
  }
  // Touchpad und Mausrad am PC (Desktop-Ansicht, nicht die Handy-Emulation)
  await page.setViewport({ width: 1000, height: 700 });
  await page.goto(ZIEL + "&tmux", { waitUntil: "networkidle0" });
  await page.waitForFunction(() => window.__term && window.__maus, { timeout: 8000 });
  await schreibe("\x1b[?1000h\x1b[?1006h\x1b[?1049h");
  await ruhe();
  await leeren();
  {
    const zeile = await page.evaluate(() => document.querySelector(".xterm-screen").clientHeight / window.__term.rows);
    const [x, y] = await page.$eval(".xterm-screen", (s) => { const b = s.getBoundingClientRect(); return [b.left + 100, b.top + 80]; });
    await page.mouse.move(x, y);
    for (let i = 0; i < 26; i++) await page.mouse.wheel({ deltaY: zeile / 4 }); // Touchpad: 6½ Zeilen in kleinen Schritten
    await warte(50);
    const t = await zaehle();
    pruefe("Touchpad: 6½ Zeilen in Viertel-Schritten → 1 Meldung", t === 1, `${t}`);
    await leeren();
    await page.mouse.wheel({ deltaY: 100 }); // eine Raste in Chrome
    await warte(50);
    const r = await zaehle();
    pruefe("Mausrad-Raste (100 px) → 1 Meldung wie bisher", r === 1, `${r}`);
  }

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
