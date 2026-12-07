/* Leitstand im Chat (Issue #80 B) im echten Browser, Handy.
 *
 * Mit eingerichtetem Leitstand beginnt eine neue Unterhaltung dort; im
 * 🧠/🖥-Dialog lässt sich vor der ersten Nachricht auf den eingebauten
 * Orchestrator umschalten, danach steht es fest. Leitstand-Antworten tragen
 * Maschine, Modell, Stufe, Kosten und den Knopf zum Übernehmen der Sitzung.
 * Ohne Leitstand bleibt alles wie vorher (kein „Wer antwortet").
 *
 * Aufruf: browsertest.sh test_leitstand_browser.cjs chat "&leitstand=1"
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=chat&leitstand=1";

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
  const bis = (f, ...a) => page.waitForFunction(f, { timeout: 6000 }, ...a);
  const knopf = () => page.$eval("[data-chat-wahl]", (b) => b.innerText.replace(/\s+/g, " ").trim());
  const senden = async (text) => {
    await page.type("textarea", text);
    await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Senden").click());
  };
  const gesendet = () => page.evaluate(() => window.__aufrufe.filter((a) => a.pfad === "/api/chat/stream").map((a) => a.body));

  console.log("Neue Unterhaltung:");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("werkstatt"));
  pruefe("beginnt beim Leitstand (Knopf zeigt 🖥 und die Maschine)", (await knopf()).startsWith("🖥") && (await knopf()).includes("werkstatt"), await knopf());
  await page.click("[data-chat-wahl]");
  await page.waitForSelector("[data-wahl-art]");
  pruefe("„Wer antwortet“: Leitstand oder eingebauter Orchestrator",
    (await page.$$eval("[data-wahl-art] button", (bs) => bs.map((b) => b.textContent.trim()).join("|"))) === "Leitstand (werkstatt)|Eingebauter Orchestrator");
  const modelle = await page.$$eval("[data-wahl-modell] option", (os) => os.map((o) => o.textContent.trim()));
  pruefe("Modelle von Claude Code, Standard = Profil der Maschine",
    modelle.join("|") === "Standard (Profil der Maschine)|opus|sonnet|haiku", modelle.join("|"));
  pruefe("Stufen low … max, kein „aus“",
    (await page.$$eval("[data-wahl-stufen] [data-stufe]", (bs) => bs.map((b) => b.dataset.stufe).join(","))) === "standard,low,medium,high,xhigh,max");
  await page.select("[data-wahl-modell]", "sonnet");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("sonnet"));
  await page.click("[data-wahl-stufen] [data-stufe=xhigh]");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("xhigh"));
  pruefe("Knopf: Maschine · Modell · Stufe", (await knopf()).includes("werkstatt · sonnet · xhigh"), await knopf());
  await page.$$eval("[data-chat-wahl-dialog] button", (bs) => bs.find((b) => b.textContent.trim() === "Schließen").click());

  console.log("Senden:");
  await senden("Was läuft bei erp?");
  await bis(() => document.querySelector("[data-herkunft]"));
  const b1 = (await gesendet())[0];
  pruefe("geht als Leitstand-Nachricht mit Modell und Stufe", b1.art === "leitstand" && b1.model === "sonnet" && b1.reasoning === "xhigh", JSON.stringify(b1));
  const herkunft = await page.$eval("[data-herkunft]", (d) => d.innerText.replace(/\s+/g, " ").trim());
  pruefe("Antwort trägt Maschine, Modell, Stufe und Kosten", herkunft.startsWith("🖥 werkstatt · claude-sonnet-5-5 · xhigh · 0.03 $"), herkunft);
  pruefe("Werkzeug-Aufruf steht dabei", (await page.$eval("body", (b) => b.innerText)).includes("send_task"));
  await page.evaluate(() => { window.__kopiert = null; navigator.clipboard.writeText = async (x) => { window.__kopiert = x; }; });
  await page.click("[data-uebernehmen]");
  await bis(() => window.__kopiert);
  pruefe("„Sitzung übernehmen“ kopiert den Befehl für das Terminal",
    (await page.evaluate(() => window.__kopiert)) === "claude --resume 9a2d20b8-b893-43c0-8867-a80963446b17");
  await page.click("[data-chat-wahl]");
  await page.waitForSelector("[data-art-fest]");
  pruefe("danach steht fest, wer antwortet", (await page.$eval("[data-art-fest]", (d) => d.innerText)).includes("Leitstand auf werkstatt"));
  await page.$$eval("[data-chat-wahl-dialog] button", (bs) => bs.find((b) => b.textContent.trim() === "Schließen").click());
  await senden("Und weiter?");
  await bis(() => document.querySelectorAll("[data-herkunft]").length === 2);
  pruefe("Folgenachricht schickt keine Art mehr mit (sie steht an der Unterhaltung)", (await gesendet())[1].art === undefined, JSON.stringify((await gesendet())[1]));

  console.log("Freigabe im Chat:");
  await senden("Lege die Datei an (braucht freigabe)");
  await page.waitForSelector("[data-chat-freigabe]", { timeout: 6000 });
  const fg = await page.$eval("[data-chat-freigabe]", (d) => d.innerText.replace(/\s+/g, " "));
  pruefe("die laufende Antwort zeigt die Anfrage mit Befehl und Knöpfen",
    fg.includes("möchte ausführen: Bash") && fg.includes("echo hallo > probe.txt") && fg.includes("Erlauben") && fg.includes("Ablehnen"), fg);
  pruefe("statt „Orchestrator denkt…“ steht, wer arbeitet", (await page.$eval("body", (b) => b.innerText)).includes("Leitstand auf werkstatt arbeitet…"));
  await page.$$eval("[data-chat-freigabe] button", (bs) => bs.find((b) => b.textContent.trim() === "Erlauben").click());
  await bis(() => document.body.innerText.includes("Freigabe erlaubt"));
  pruefe("Erlauben lässt den Lauf weiterlaufen; die Anfrage verschwindet",
    !(await page.$("[data-chat-freigabe]")) && (await page.evaluate(() => window.__aufrufe.some((a) => a.pfad === "/api/freigaben/orchestrator/frei-000000000001" && a.body.erlauben === true))));

  console.log("Neue Unterhaltung, eingebauter Orchestrator:");
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Neu").click());
  await bis(() => !document.querySelector("[data-herkunft]"));
  await page.click("[data-chat-wahl]");
  await page.waitForSelector("[data-wahl-art] [data-art=eingebaut]");
  await page.click("[data-wahl-art] [data-art=eingebaut]");
  await bis(() => document.querySelector("[data-chat-wahl]").innerText.includes("kimi"));
  pruefe("Umschalten: Knopf zeigt 🧠 und das Ollama-Modell", (await knopf()).startsWith("🧠") && (await knopf()).includes("kimi-k2.6:cloud"), await knopf());
  pruefe("…mit „aus“ unter den Stufen", (await page.$$eval("[data-wahl-stufen] [data-stufe]", (bs) => bs.map((b) => b.dataset.stufe))).includes("aus"));
  await page.$$eval("[data-chat-wahl-dialog] button", (bs) => bs.find((b) => b.textContent.trim() === "Schließen").click());
  await senden("hallo");
  await bis(() => document.querySelector("[data-herkunft]"));
  pruefe("geht an den eingebauten Orchestrator", (await gesendet())[3].art === "", JSON.stringify((await gesendet())[3]));
  pruefe("seine Antwort hat keine Maschine/Kosten",
    !(await page.$eval("[data-herkunft]", (d) => d.innerText)).includes("🖥") && !(await page.$("[data-uebernehmen]")));
  pruefe("am Handy passt alles in die Breite", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

  console.log("Zugestellte Post:");
  await page.select("div.relative > select", "leit1");
  await bis(() => document.querySelector("[data-zustellung]"));
  const z = await page.$eval("[data-zustellung]", (d) => d.innerText);
  pruefe("zugestellte Post steht als Hinweis im Verlauf, nicht als Sprechblase des Menschen",
    z.startsWith("📬 Neue Post") && !(await page.$eval("[data-zustellung]", (d) => !!d.querySelector(".bg-blue-600"))), z);
  await page.click("[data-chat-wahl]");
  await page.waitForSelector("[data-wahl-post] input");
  pruefe("📬-Schalter steht an", await page.$eval("[data-wahl-post] input", (i) => i.checked));
  await page.click("[data-wahl-post] input");
  await bis(() => window.__aufrufe.some((a) => a.pfad === "/api/leitstand/post"));
  pruefe("ausschalten speichert sofort", (await page.evaluate(() => window.__aufrufe.filter((a) => a.pfad === "/api/leitstand/post").pop().body)).an === false);
  // es kommt eine Antwort auf zugestellte Post dazu — ohne eigenes Senden
  await page.$$eval("[data-chat-wahl-dialog] button", (bs) => bs.find((b) => b.textContent.trim() === "Schließen").click());
  await page.evaluate(() => {
    window.__st.sessions.leit1.messages.push(
      { role: "user", zustellung: true, text: "📬 Neue Post im Orchestrator-Postfach (1):\n- Rückfrage q-2 von planer: Welche Datenbank?" },
      { role: "assistant", text: "Rückfrage von planer beantwortet: Postgres.", modell: "claude-opus-5-5", stufe: "", maschine: "werkstatt" });
  });
  await page.waitForFunction(() => document.querySelectorAll("[data-zustellung]").length === 2, { timeout: 15000 });
  pruefe("neue Zustellung samt Antwort erscheint von selbst (leises Nachladen)", (await page.$eval("body", (b) => b.innerText)).includes("Postgres."));

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
