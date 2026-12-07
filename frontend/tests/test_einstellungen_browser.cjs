/* Dialog „Agent bearbeiten" im echten Browser (Issue #73), Handy-Format.
 *
 * Der Dialog schreibt in eine Überlagerung über agents.yaml; jedes Feld zeigt
 * seine Herkunft (Dashboard / yaml / Standard). Geprüft wird der Weg eines
 * Menschen: öffnen, Modell ändern, speichern, eine ungültige Eingabe (der
 * Server lehnt mit Klartext ab, die Eingabe bleibt), ↺ zurück auf die Datei,
 * Verlauf mit „zurückrollen", das Arbeitsverzeichnis prüfen — und dass die
 * Speichern-Leiste unten sichtbar bleibt.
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
  page.on("console", (m) => m.type() === "error" && !/400/.test(m.text()) && fehlerImLog.push(m.text()));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.waitForFunction(() => document.body.innerText.includes("PMNB029"), { timeout: 8000 });

  const quelle = (feld) => page.$eval(`[data-feld=${feld}] [data-quelle]`, (s) => s.dataset.quelle);
  const tippe = async (feld, text) => {
    const sel = `[data-feld=${feld}] input, [data-feld=${feld}] textarea`;
    await page.$eval(sel, (i) => { i.value = ""; });
    await page.type(sel, text);
  };
  const leiste = () => page.$eval("[data-speicherleiste]", (d) => d.innerText.replace(/\s+/g, " ").trim());
  const speichern = () => page.$eval("[data-speicherleiste] button", (b) => b.click());
  const aufrufe = () => page.evaluate(() => window.__einst || []);
  const oeffne = (gruppe) => page.$eval(`[data-gruppe=${gruppe}]`, (d) => { d.open = true; });

  console.log("Öffnen:");
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "⚙").click());
  await page.waitForSelector("[data-agent-einstellungen]", { timeout: 5000 });
  const t0 = await page.$eval("body", (b) => b.innerText);
  pruefe("Titel nennt den Agenten", t0.includes("Agent bearbeiten — PMNB029"));
  pruefe("sagt, wann es greift", t0.includes("ab dem nächsten Lauf") && t0.includes("ohne Neustart"));
  const offenGruppen = await page.$$eval("[data-gruppe]", (ds) => ds.filter((d) => d.open).map((d) => d.dataset.gruppe));
  pruefe("Abschnitte zugeklappt, nur „Allgemein“ offen", offenGruppen.join() === "allgemein", offenGruppen.join());
  pruefe("Arbeitsverzeichnis kommt aus der Datei", (await quelle("workdir")) === "yaml");
  await page.$$eval("[data-feld=workdir] button", (bs) => bs.find((b) => b.textContent.trim() === "prüfen").click());
  await page.waitForFunction(() => document.body.innerText.includes("Verzeichnis gefunden"), { timeout: 5000 });
  pruefe("„prüfen“ fragt die Maschine", (await aufrufe()).some((a) => a.url.endsWith("/pruefe-workdir") && a.body.pfad === "/srv/arbeit"));

  console.log("Ändern und speichern:");
  await oeffne("modell");
  pruefe("Modell: opus aus yaml, Reasoning: Standard",
    (await quelle("model")) === "yaml" && (await quelle("effort")) === "standard"
      && (await page.$eval("[data-feld=model] input", (i) => i.value)) === "opus");
  await tippe("model", "sonnet");
  pruefe("Herkunft springt auf Dashboard", (await quelle("model")) === "dashboard");
  pruefe("Leiste zählt die Änderung", (await leiste()).includes("1 Änderung(en) noch nicht gespeichert"), await leiste());
  await page.select("[data-feld=effort] select", "high");
  await speichern();
  await page.waitForFunction(() => document.querySelector("[data-speicherleiste]").innerText.includes("keine Änderungen"), { timeout: 5000 });
  let put = (await aufrufe()).filter((a) => a.methode === "PUT").pop();
  pruefe("PUT schickt nur das Geänderte", JSON.stringify(put.body) === JSON.stringify({ setzen: { model: "sonnet", effort: "high" }, zuruecksetzen: [] }), JSON.stringify(put.body));
  pruefe("nach dem Speichern: Dashboard, Wert steht", (await quelle("model")) === "dashboard"
    && (await page.$eval("[data-feld=model] input", (i) => i.value)) === "sonnet");

  // Issue #75: Profil auch auf die Maschine schreiben
  await page.select("[data-feld=profil_auf_maschine] select", "an");
  await speichern();
  await page.waitForFunction(() => document.querySelector("[data-speicherleiste]").innerText.includes("keine Änderungen"), { timeout: 5000 });
  await page.$$eval("[data-maschine] button", (bs) => bs.find((b) => b.textContent.trim() === "jetzt schreiben").click());
  await page.waitForFunction(() => document.querySelector("[data-maschine]").innerText.includes("geschrieben:"), { timeout: 5000 });
  pruefe("„jetzt schreiben“ setzt Modell und Stufe auf der Maschine",
    (await page.$eval("[data-maschine]", (d) => d.innerText)).includes("model=sonnet, effortLevel=high")
      && (await aufrufe()).some((a) => a.url.endsWith("/profil/schreiben")));

  console.log("Ungültige Eingabe:");
  await tippe("model", "opus; rm -rf");
  await speichern();
  await page.waitForFunction(() => document.querySelector("[data-speicherleiste]").innerText.includes("kein Modellname"), { timeout: 5000 });
  pruefe("Server lehnt mit Klartext ab", (await leiste()).includes("model: kein Modellname"));
  pruefe("die Eingabe bleibt stehen", (await page.$eval("[data-feld=model] input", (i) => i.value)) === "opus; rm -rf");

  console.log("Zurück auf die Datei (↺):");
  await page.$$eval("[data-feld=model] button", (bs) => bs.find((b) => b.textContent.trim() === "↺").click());
  await warte(100);
  pruefe("zeigt wieder den yaml-Wert", (await quelle("model")) === "yaml"
    && (await page.$eval("[data-feld=model] input", (i) => i.value)) === "opus");
  await speichern();
  await page.waitForFunction(() => document.querySelector("[data-speicherleiste]").innerText.includes("keine Änderungen"), { timeout: 5000 });
  put = (await aufrufe()).filter((a) => a.methode === "PUT").pop();
  pruefe("PUT nimmt die Überlagerung heraus", JSON.stringify(put.body) === JSON.stringify({ setzen: {}, zuruecksetzen: ["model"] }), JSON.stringify(put.body));
  pruefe("Reasoning bleibt aus dem Dashboard", (await quelle("effort")) === "dashboard");

  console.log("Rechte:");
  await oeffne("rechte");
  pruefe("Dashboard-Tools: Liste aus yaml", (await page.$eval("[data-feld=tools]", (d) => d.innerText)).includes("send_message"));
  await page.$eval("[data-feld=tools] input[type=checkbox]", (c) => c.click());
  pruefe("„alle Tools“ blendet die Auswahl aus", !(await page.$eval("[data-feld=tools]", (d) => d.innerText)).includes("send_task"));
  await page.select("[data-feld=permission_mode] select", "acceptEdits");
  pruefe("Berechtigungs-Modus wird erklärt",
    (await page.$eval("[data-feld=permission_mode]", (d) => d.innerText)).includes("Dateien ändern ohne Rückfrage"));
  // Issue #78: Subagenten als Dreifach-Schalter, dazu das feste Modell
  const stufen = await page.$$eval("[data-feld=subagenten] button[aria-pressed]", (bs) => bs.map((b) => b.textContent.trim()));
  pruefe("Subagenten: drei Stufen in einer Zeile", stufen.join("|") === "aus|nur Bibliothek|frei"
    && new Set(await page.$$eval("[data-feld=subagenten] button[aria-pressed]", (bs) => bs.map((b) => Math.round(b.getBoundingClientRect().top)))).size === 1, stufen.join("|"));
  await page.$$eval("[data-feld=subagenten] button[aria-pressed]", (bs) => bs.find((b) => b.textContent.trim() === "nur Bibliothek").click());
  pruefe("gewählte Stufe wird erklärt",
    (await page.$eval("[data-feld=subagenten]", (d) => d.innerText)).includes("die eingebauten sind gesperrt"));
  await tippe("subagenten_modell", "haiku");
  await page.$eval("[data-feld=allowed_tools] textarea", (t) => { t.value = ""; });
  await page.type("[data-feld=allowed_tools] textarea", "Edit\nBash(git *)");
  await speichern();
  await page.waitForFunction(() => document.querySelector("[data-speicherleiste]").innerText.includes("keine Änderungen"), { timeout: 5000 });
  put = (await aufrufe()).filter((a) => a.methode === "PUT").pop();
  pruefe("Werkzeuge: ein Muster je Zeile, Tools: null = alle",
    JSON.stringify(put.body.setzen.allowed_tools) === JSON.stringify(["Edit", "Bash(git *)"]) && put.body.setzen.tools === null, JSON.stringify(put.body));
  pruefe("Subagenten-Stufe und Modell gehen mit",
    put.body.setzen.subagenten === "bibliothek" && put.body.setzen.subagenten_modell === "haiku", JSON.stringify(put.body));

  // Issue #74: Verbrauchsmeldung auf der Maschine einrichten
  await oeffne("kosten");
  await page.$$eval("[data-meldung] button", (bs) => bs.find((b) => b.textContent.trim() === "auf der Maschine einrichten").click());
  await page.waitForFunction(() => document.querySelector("[data-meldung]").innerText.includes("eingetragen in"), { timeout: 5000 });
  pruefe("„auf der Maschine einrichten“ trägt die Meldung ein und sagt, ab wann sie gilt",
    (await page.$eval("[data-meldung]", (d) => d.innerText)).includes("ab jetzt gestartet")
      && (await aufrufe()).some((a) => a.url.endsWith("/verbrauchsmeldung/einrichten")));

  console.log("Handbetrieb (Issue #81):");
  await oeffne("handbetrieb");
  const hb = await page.$eval("[data-gruppe=handbetrieb]", (d) => d.innerText);
  pruefe("Abschnitt „Handbetrieb“ mit frischer Sitzung, Schwelle und Ruhezeit",
    hb.includes("Handbetrieb") && hb.includes("Frische Sitzung im Handbetrieb") && hb.includes("Frisch ab Kontext (Tokens)")
      && hb.includes("Ruhezeit nach deiner letzten Eingabe (Minuten)"), hb.replace(/\s+/g, " ").slice(0, 300));
  pruefe("Standard sichtbar, nichts überschrieben", (await quelle("frisch")) === "standard" && (await quelle("frisch_kontext")) === "standard");

  console.log("Verlauf:");
  await oeffne("verlauf");
  const verlauf = await page.$eval("[data-gruppe=verlauf]", (d) => d.innerText);
  pruefe("vier Versionen mit alt → neu", /Verlauf \(4\)/.test(verlauf) && verlauf.includes("opus") && verlauf.includes("sonnet"), verlauf.slice(0, 200));
  pruefe("Zurücksetzen ist als solches erkennbar", verlauf.includes("wieder aus der Datei"));
  await page.$$eval("[data-gruppe=verlauf] button", (bs) => bs.find((b) => b.textContent.trim() === "zurückrollen").click());
  await page.waitForFunction(() => document.body.innerText.includes("Den Stand vor Version 4 wiederherstellen?"), { timeout: 5000 });
  await page.$$eval("button", (bs) => bs.filter((b) => b.textContent.trim() === "Zurückrollen").pop().click());
  await page.waitForFunction(() => (window.__einst || []).some((a) => a.url.endsWith("/zurueckrollen")), { timeout: 5000 });
  await page.waitForFunction(() => /Verlauf \(5\)/.test(document.body.innerText), { timeout: 5000 });
  pruefe("Zurückrollen ist selbst eine Version", true);
  await oeffne("rechte");
  pruefe("…und stellt den Stand davor her (Tools wieder aus yaml)", (await quelle("tools")) === "yaml");

  console.log("Handy:");
  const unten = await page.$eval("[data-speicherleiste]", (d) => {
    const r = d.getBoundingClientRect();
    return { unten: Math.round(r.bottom), fenster: window.innerHeight, sichtbar: r.top < window.innerHeight && r.bottom > 0 };
  });
  pruefe("Speichern-Leiste bleibt im Bild", unten.sichtbar && unten.unten <= unten.fenster + 1, JSON.stringify(unten));
  pruefe("kein waagerechtes Scrollen (390 px)",
    !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)));
  // die Felder selbst dürfen den Dialog nicht dehnen (die Speichern-Leiste
  // reicht mit Absicht bis an den Dialogrand, sie zählt hier nicht)
  const zuBreit = await page.$$eval("[data-agent-einstellungen] [data-feld]", (fs) => {
    const rand = document.querySelector("[data-agent-einstellungen]").getBoundingClientRect().right;
    return fs.filter((f) => f.getBoundingClientRect().right > rand + 1).map((f) => f.dataset.feld);
  });
  pruefe("einspaltig, kein Feld ragt heraus", zuBreit.length === 0, zuBreit.join());

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
