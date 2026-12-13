/* Ordner hochladen (Issue #84) im echten Browser, Handy-Format.
 *
 * Prüfstand ?panel=ordner: Datei-Panel (Workspace) und Chat, XHR + fetch
 * nachgebaut, Drag & Drop mit Ordnern über webkitGetAsEntry nachgespielt.
 * Geprüft: Ordner-Knopf da (iOS: weg), Ordner + lose Datei per Drop → je Datei
 * ein Upload mit relpath (Struktur), Konflikt-Rückfrage mit vier Wegen
 * (umbenennen → projekt-2, zusammenführen/behalten → Vorhandenes gar nicht
 * erst gesendet + Bilanz, zusammenführen/ersetzen, überspringen, Abbrechen =
 * nichts), Einzelfehler und zu große Datei kippen den Ordner nicht, Chat:
 * EIN Chip je Ordner, Upload unter uploads/chat/<Tag>/, der Server bekommt
 * den Ordnerpfad — bei Namensgleichheit frei benannt.
 *
 * Aufruf wie test_dateien_browser.cjs (?panel=ordner).
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=ordner";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

const PROJEKT = { projekt: { "a.txt": "A", sub: { "b.txt": "BB", "c.txt": "CCC" } } };

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const fehlerImLog = [];
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 900 });
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await warte(300);

  const uploads = () => page.evaluate(() => window.__uploads);
  const leeren = () => page.evaluate(() => { window.__uploads = []; window.__aufrufe = []; });
  const drop = async (sel, baum) => {
    await page.evaluate((s, b) => window.__drop(s, b), sel, baum);
    await warte(400);
  };
  const dialogText = () => page.evaluate(() => document.querySelector("[role=dialog], .fixed")?.innerText || "");
  const wahlDa = () => page.evaluate(() => !!document.querySelector("[data-dialog-wahl]"));
  const waehle = async (wert) => {
    await page.click(`[data-wahl="${wert}"]`);
    await warte(500);
  };
  const okKlicken = async () => {
    await page.evaluate(() => {
      const b = [...document.querySelectorAll("button[type=submit]")].find((x) => /OK/.test(x.textContent));
      b?.click();
    });
    await warte(200);
  };

  console.log("Datei-Panel:");
  pruefe("Knopf „Ordner hochladen“ sichtbar", !!(await page.$("[data-ordner-hochladen]")));
  pruefe("Ordner-Input mit webkitdirectory", await page.evaluate(() => !!document.querySelector("input[webkitdirectory]")));

  await drop("[data-dateiliste]", { ...{ neu: { "x.txt": "X", tief: { "y.txt": "Y" } } }, "lose.md": "L" });
  let u = await uploads();
  pruefe("Drop: je Datei ein Upload (3)", u.length === 3, JSON.stringify(u));
  pruefe("Struktur über relpath", JSON.stringify(u.map((x) => x.relpath).sort()) === JSON.stringify([null, "neu/tief/y.txt", "neu/x.txt"].sort()), JSON.stringify(u.map((x) => x.relpath)));
  pruefe("lose Datei ohne relpath, wie bisher", u.some((x) => x.name === "lose.md" && !x.relpath));
  pruefe("kein Konflikt → keine Rückfrage", !(await wahlDa()));

  // Konflikt: „projekt" gibt es schon
  await leeren();
  await page.evaluate(() => (window.__vorhanden = ["projekt"]));
  await drop("[data-dateiliste]", PROJEKT);
  pruefe("Konflikt → Rückfrage mit vier Wegen", (await page.$$("[data-wahl]")).length === 4);
  pruefe("Rückfrage nennt den freien Namen", /projekt-2/.test(await dialogText()));
  pruefe("vor der Wahl wird nichts gesendet", (await uploads()).length === 0);
  await waehle("umbenennen");
  u = await uploads();
  pruefe("umbenennen → alles unter projekt-2/", u.length === 3 && u.every((x) => x.relpath.startsWith("projekt-2/")), JSON.stringify(u.map((x) => x.relpath)));

  await leeren();
  await page.evaluate(() => (window.__vorhanden = ["projekt", "projekt/a.txt"]));
  await drop("[data-dateiliste]", PROJEKT);
  await waehle("behalten");
  u = await uploads();
  pruefe("behalten: Vorhandenes gar nicht gesendet (2 statt 3)", u.length === 2 && !u.some((x) => x.relpath === "projekt/a.txt"), JSON.stringify(u.map((x) => x.relpath)));
  pruefe("behalten: Server bekommt vorhanden=behalten", u.every((x) => x.vorhanden === "behalten"));
  const bilanz = await dialogText();
  pruefe("Bilanz: 2 von 3 hochgeladen, 1 übersprungen", /2 von 3/.test(bilanz) && /1 übersprungen/.test(bilanz), bilanz);
  await okKlicken();

  await leeren();
  await drop("[data-dateiliste]", PROJEKT);
  await waehle("ersetzen");
  u = await uploads();
  pruefe("ersetzen: alle 3, vorhanden=ersetzen", u.length === 3 && u.every((x) => x.vorhanden === "ersetzen"));

  await leeren();
  await drop("[data-dateiliste]", PROJEKT);
  await waehle("ueberspringen");
  u = await uploads();
  pruefe("überspringen: nichts gesendet", u.length === 0);
  pruefe("überspringen: Bilanz sagt es", /3 nicht hochgeladen/.test(await dialogText()));
  await okKlicken();

  await leeren();
  await drop("[data-dateiliste]", PROJEKT);
  await page.evaluate(() => {
    const b = [...document.querySelectorAll("button")].find((x) => x.textContent.trim() === "Abbrechen");
    b?.click();
  });
  await warte(400);
  pruefe("Abbrechen in der Rückfrage: nichts gesendet, keine Bilanz", (await uploads()).length === 0 && !(await wahlDa()) && !/hochgeladen/.test(await dialogText()));

  // Einzelfehler + zu große Datei kippen den Ordner nicht
  await leeren();
  await page.evaluate(() => (window.__vorhanden = []));
  await drop("[data-dateiliste]", { paket: { "gut.txt": "G", "kaputt.txt": "K", "riesig.bin": "x".repeat(1024 * 1024 + 10), "auch-gut.txt": "A" } });
  u = await uploads();
  pruefe("zu große Datei wird gar nicht gesendet", !u.some((x) => x.relpath === "paket/riesig.bin"));
  pruefe("nach dem Fehler geht es weiter", u.some((x) => x.relpath === "paket/auch-gut.txt"), JSON.stringify(u.map((x) => x.relpath)));
  const fb = await dialogText();
  pruefe("Bilanz nennt 2 von 4 + beide Fehler", /2 von 4/.test(fb) && /kaputt\.txt: Platte voll/.test(fb) && /riesig\.bin/.test(fb), fb);
  await okKlicken();

  console.log("Chat:");
  await leeren();
  await page.evaluate(() => (window.__vorhanden = ["projekt"]));
  await drop("[data-chat-eingabe]", { ...PROJEKT, "bild.png": "P" });
  const chips = await page.evaluate(() => [...document.querySelectorAll("[data-anhang]")].map((c) => c.innerText));
  pruefe("ein Chip je Ordner (mit Anzahl) + Datei-Chip", chips.length === 2 && chips.some((c) => /📁 projekt \(3 Dateien\)/.test(c)), JSON.stringify(chips));
  await page.type("[data-chat-eingabe] textarea", "Bitte ablegen");
  await page.evaluate(() => {
    const b = [...document.querySelectorAll("[data-chat-eingabe] button")].find((x) => x.textContent.trim() === "Senden");
    b.click();
  });
  await warte(800);
  u = await uploads();
  const tag = new Date().toISOString().slice(0, 10);
  pruefe("Chat: Upload unter uploads/chat/<Tag>", u.length === 4 && u.every((x) => x.path === `uploads/chat/${tag}`), JSON.stringify(u.map((x) => x.path)));
  pruefe("Chat: Ordner frei benannt (projekt-2), behalten", u.filter((x) => x.relpath).every((x) => x.relpath.startsWith("projekt-2/") && x.vorhanden === "behalten"), JSON.stringify(u.map((x) => x.relpath)));
  const stream = await page.evaluate(() => window.__aufrufe.find((a) => a.pfad === "/api/chat/stream"));
  pruefe("Chat: Server bekommt Ordnerpfad + Datei", !!stream && stream.body.files.includes(`uploads/chat/${tag}/projekt-2`) && stream.body.files.includes(`uploads/chat/${tag}/bild.png`) && stream.body.files.length === 2, JSON.stringify(stream?.body?.files));

  console.log("Terminal (Eingang):");
  await leeren();
  const erg = await page.evaluate(() => window.__eingang({ projekt: { "a.txt": "A", sub: { "b.txt": "B" } }, "bild.png": "P" }));
  u = await uploads();
  const ordnerUp = u.filter((x) => x.relpath);
  pruefe("Ordner-Dateien in den frei benannten Eingangsordner",
    ordnerUp.length === 2 && ordnerUp.every((x) => x.path === "/home/u/.agent-dashboard/eingang/heute/projekt-2" && x.vorhanden === "behalten"),
    JSON.stringify(u));
  pruefe("relpath ohne den obersten Ordner", JSON.stringify(ordnerUp.map((x) => x.relpath).sort()) === JSON.stringify(["a.txt", "sub/b.txt"]));
  pruefe("lose Datei über /eingang wie bisher", u.some((x) => x.url.includes("/eingang?datei=bild.png")));
  pruefe("in die Eingabe: Datei + Ordner je einmal",
    JSON.stringify(erg.pfade) === JSON.stringify(["/home/u/.agent-dashboard/eingang/heute/bild.png", "/home/u/.agent-dashboard/eingang/heute/projekt-2"]),
    JSON.stringify(erg.pfade));

  await page.close();

  console.log("iOS:");
  const ios = await browser.newPage();
  await ios.setUserAgent("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1");
  ios.on("pageerror", (e) => fehlerImLog.push(String(e)));
  await ios.goto(ZIEL, { waitUntil: "networkidle0" });
  await warte(300);
  pruefe("kein toter Ordner-Knopf auf iOS", !(await ios.$("[data-ordner-hochladen]")));
  pruefe("Datei-Upload bleibt (⇪)", await ios.evaluate(() => [...document.querySelectorAll("button")].some((b) => b.textContent.trim() === "⇪")));
  await ios.close();

  pruefe("keine Seitenfehler", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `${fehler} Fehler` : "alles grün");
  process.exit(fehler ? 1 : 0);
})();
