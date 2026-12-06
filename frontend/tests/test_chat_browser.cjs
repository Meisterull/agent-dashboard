/* Chat: Modell und Reasoning-Stufe je Unterhaltung (Issue #80, Teil A) im
 * echten Browser, Handy und PC.
 *
 * EIN kompakter Knopf im Chat-Kopf (keine zusätzliche Zeile) öffnet die Wahl;
 * sie gilt für diese Unterhaltung, wird mit der Nachricht geschickt und an
 * einer bestehenden Unterhaltung sofort gemerkt; an jeder Antwort stehen
 * Modell und Stufe. Ältere Antworten bekommen keine erfundene Angabe.
 *
 * Aufruf wie test_agents_browser.cjs, aber ?panel=chat.
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=chat";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780, hasTouch: true, isMobile: true });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && fehlerImLog.push(m.text()));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
  await page.reload({ waitUntil: "networkidle0" });

  const bis = (bedingung, ...args) => page.waitForFunction(bedingung, { timeout: 6000 }, ...args);
  const knopf = () => page.$eval("[data-chat-wahl]", (b) => b.innerText.replace(/\s+/g, " ").trim());
  const aufrufe = (methode, teil) => page.evaluate((m, t) => window.__aufrufe.filter((a) => a.methode === m && a.url.includes(t)), methode, teil);
  const passt = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  const stufe = (s) => page.click(`[data-wahl-stufen] [data-stufe=${s}]`);

  console.log("Knopf im Chat-Kopf (Handy):");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("kimi-k2.6:cloud"));
  pruefe("zeigt das Standard-Modell", (await knopf()).includes("kimi-k2.6:cloud") && !(await knopf()).includes("·"), await knopf());
  const kopf = await page.evaluate(() => {
    const k = document.querySelector("[data-chat-wahl]").parentElement;
    const r = (e) => e.getBoundingClientRect();
    return { hoehe: Math.round(r(k).height), zeilen: new Set([...k.children].filter((c) => r(c).width > 0 && !c.matches("[data-chat-wahl-dialog]")).map((c) => Math.round(r(c).top + r(c).height / 2))).size,
      verlauf: Math.round(r(k.querySelector("select")).width) };
  });
  pruefe("EIN kompakter Knopf, keine zusätzliche Zeile; die Verlaufs-Auswahl bleibt bedienbar",
    kopf.zeilen === 1 && kopf.hoehe < 44 && kopf.verlauf >= 80 && (await passt()), JSON.stringify(kopf));

  console.log("Wählen vor der ersten Nachricht:");
  await page.click("[data-chat-wahl]");
  await page.waitForSelector("[data-chat-wahl-dialog]");
  const modelle = await page.$$eval("[data-wahl-modell] option", (os) => os.map((o) => o.textContent.trim()));
  pruefe("Modelle des Providers, „Standard“ nennt das globale Modell",
    modelle[0] === "Standard (kimi-k2.6:cloud)" && modelle.includes("kimi-k3:cloud") && modelle.length === 5, modelle.join(" | "));
  pruefe("Stufen des Modells: Standard, aus, low, medium, high",
    (await page.$$eval("[data-wahl-stufen] [data-stufe]", (bs) => bs.map((b) => b.dataset.stufe).join(","))) === "standard,aus,low,medium,high");
  await page.select("[data-wahl-modell]", "kimi-k3:cloud");
  await bis(() => window.__aufrufe.some((a) => a.url.includes("einstellung?model=kimi-k3")));
  await stufe("high");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("high"));
  pruefe("Knopf zeigt Modell · Stufe", (await knopf()).includes("kimi-k3:cloud · high"), await knopf());
  pruefe("ohne Unterhaltung wird nichts gespeichert (keine leere Unterhaltung)", (await aufrufe("PUT", "/einstellung")).length === 0);
  pruefe("der Dialog passt am Handy in die Breite", await passt());
  await page.$$eval("[data-chat-wahl-dialog] button", (bs) => bs.find((b) => b.textContent.trim() === "Schließen").click());

  console.log("Senden:");
  await page.type("textarea", "Was liegt an?");
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Senden").click());
  await bis(() => document.querySelector("[data-herkunft]"));
  const gesendet = (await aufrufe("POST", "/api/chat/stream"))[0].body;
  pruefe("die Wahl geht mit der Nachricht", gesendet.model === "kimi-k3:cloud" && gesendet.reasoning === "high" && gesendet.message === "Was liegt an?", JSON.stringify(gesendet));
  pruefe("an der Antwort stehen Modell und Stufe",
    (await page.$eval("[data-herkunft]", (d) => d.innerText.trim())) === "kimi-k3:cloud · high");

  console.log("Ändern an der laufenden Unterhaltung:");
  await page.click("[data-chat-wahl]");
  await page.waitForSelector("[data-chat-wahl-dialog]");
  await stufe("aus");
  await bis(() => window.__aufrufe.some((a) => a.methode === "PUT"));
  let put = (await aufrufe("PUT", "/api/chat/neu1/einstellung")).pop();
  pruefe("wird sofort an der Unterhaltung gemerkt", put && put.body.model === "kimi-k3:cloud" && put.body.reasoning === "aus", JSON.stringify(put));
  pruefe("„aus“ steht als Wort am Knopf", (await knopf()).includes("kimi-k3:cloud · aus"), await knopf());
  await page.select("[data-wahl-modell]", "stumm:latest");
  await page.waitForSelector("[data-keine-stufen]");
  put = (await aufrufe("PUT", "/api/chat/neu1/einstellung")).pop();
  pruefe("Modell ohne Denk-Stufen: Hinweis statt Knöpfe, die Stufe fällt auf Standard zurück",
    put.body.model === "stumm:latest" && put.body.reasoning === "" && !(await knopf()).includes("·"), JSON.stringify(put.body) + " " + (await knopf()));
  await page.select("[data-wahl-modell]", "glm-5.2:cloud");
  await page.waitForSelector("[data-wahl-stufen]");
  await stufe("medium");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("medium"));

  console.log("Neu laden, wechseln:");
  await page.reload({ waitUntil: "networkidle0" });
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("glm-5.2:cloud"));
  pruefe("nach dem Neuladen steht die Wahl der Unterhaltung wieder da", (await knopf()).includes("glm-5.2:cloud · medium"), await knopf());
  pruefe("die Antwort von vorhin trägt weiter ihre eigene Angabe",
    (await page.$eval("[data-herkunft]", (d) => d.innerText.trim())) === "kimi-k3:cloud · high");
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Neu").click());
  await bis(() => !document.querySelector("[data-chat-wahl]").innerText.includes("glm"));
  pruefe("„Neu“ beginnt wieder mit dem Standard", (await knopf()).includes("kimi-k2.6:cloud") && !(await knopf()).includes("·"), await knopf());
  await page.select("div.relative > select", "alt");
  await bis(() => document.body.innerText.includes("Antwort von vor dem Umbau"));
  const angaben = await page.$$eval("[data-herkunft]", (ds) => ds.map((d) => d.innerText.trim()));
  pruefe("alte Antworten bekommen keine erfundene Angabe; „nicht unterstützt“ steht dabei",
    angaben.length === 1 && angaben[0] === "stumm:latest · high (vom Modell nicht unterstützt)", angaben.join(" | "));

  console.log("PC:");
  await page.setViewport({ width: 1280, height: 800 });
  await page.reload({ waitUntil: "networkidle0" });
  await bis(() => document.querySelector("[data-chat-wahl]"));
  pruefe("am PC steht der Titel neben dem Knopf",
    await page.evaluate(() => [...document.querySelectorAll("span")].some((s) => s.textContent.trim() === "Chat mit Orchestrator" && s.getBoundingClientRect().width > 0)));

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
