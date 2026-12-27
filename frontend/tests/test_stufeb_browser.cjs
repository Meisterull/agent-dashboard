/* Stufe B (27.12.2026): Skill-Bibliothek und Sammelstelle im Prüfstand.
 *
 * ?panel=skills: Liste mit Repo-Skill (schreibgeschützt) und Bibliothek,
 * Verteilstand je Maschine (✓ / ⚠ Konflikt), neuer Skill über zwei
 * Nachfragen → Editor öffnet, Datei speichern (PUT), Export-Links, Import
 * mit Nachfrage „ersetzen“, Von Maschine übernehmen, In Projekt kopieren.
 * ?panel=sammelstelle: wartendes Terminal (Tipp öffnet es), Rückfragen nach
 * Absender gruppiert, dringende zuerst, Agent-an-Agent NICHT dabei, mit Knopf
 * und Textfeld beantworten, „Neu“ abhaken (einzeln/alle), Runden-Einstellung.
 * Am Handy (390 px) bleibt alles im Bild.
 *
 * Aufruf: siehe CLAUDE.md (Prüfstand, Chrome aus dem Container).
 */
const puppeteer = require("puppeteer");

const BASIS = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html";
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  const skriptfehler = [];
  page.on("pageerror", (e) => skriptfehler.push(e.message));
  await page.setViewport({ width: 390, height: 780, isMobile: true, hasTouch: true });
  let fehler = 0;
  const pruefe = (was, ok, zusatz = "") => {
    if (!ok) fehler++;
    console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz !== "" ? `  ${typeof zusatz === "string" ? zusatz : JSON.stringify(zusatz)}` : ""}`);
  };
  const aufrufe = () => page.evaluate(() => window.__aufrufe);
  const dialogEingabe = async (text) => {
    await page.waitForSelector("form input:not([type=checkbox])");
    await page.type("form input:not([type=checkbox])", text);
    await page.keyboard.press("Enter");
    await warte(150);
  };
  const dialogOk = async () => {
    await page.waitForSelector('form button[type="submit"]');
    await page.click('form button[type="submit"]');
    await warte(150);
  };

  console.log("Skills:");
  await page.goto(BASIS + "?panel=skills", { waitUntil: "networkidle0" });
  await page.waitForSelector("[data-skill]");
  const zeilen = await page.$$eval("[data-skill]", (z) => z.map((x) => ({ n: x.dataset.skill, t: x.textContent })));
  pruefe("Repo-Skill + Bibliothek gelistet", zeilen.map((z) => z.n).join() === "dateiaustausch,rueckfragen-buendeln", zeilen.map((z) => z.n));
  pruefe("Repo-Skill als „Dashboard“ markiert, ohne ✕", zeilen[0].t.includes("Dashboard") && !zeilen[0].t.includes("✕"));
  pruefe("📌 CLAUDE.md am Skill mit Block", zeilen[1].t.includes("CLAUDE.md"));
  const stand = await page.$eval('[data-skill-stand="rueckfragen-buendeln"]', (s) => s.textContent);
  pruefe("Stand je Maschine: ✓ server, ⚠ laptop (Konflikt)", stand.includes("✓ server") && stand.includes("⚠ laptop"), stand);
  const breit = await page.evaluate(() => document.documentElement.scrollWidth <= 390);
  pruefe("Handy: kein Überlauf nach rechts", breit);

  await page.click("[data-skill-neu]");
  await dialogEingabe("probe-skill");
  await dialogEingabe("Zum Testen");
  await page.waitForSelector("[data-skill-editor]");
  const neu = (await aufrufe()).find((a) => a.methode === "POST" && a.url === "/api/skills");
  pruefe("Neuer Skill: Name + Beschreibung gesendet, Editor offen", neu?.rumpf?.name === "probe-skill" && neu.rumpf.beschreibung === "Zum Testen", neu);
  await page.waitForSelector("[data-skill-text]");
  await page.click("[data-skill-text]");
  await page.keyboard.type("Mehr Text");
  await page.click("[data-skill-speichern]");
  await warte(200);
  const put = (await aufrufe()).find((a) => a.methode === "PUT");
  pruefe("Speichern schickt SKILL.md per PUT", put?.url === "/api/skills/probe-skill/datei" && put.rumpf.pfad === "SKILL.md" && put.rumpf.text.includes("Mehr Text"), put);
  await page.keyboard.press("Escape");
  await warte(200);

  // Repo-Skill im Editor: nur lesen
  await page.$$eval("[data-skill='dateiaustausch'] button", (bs) => bs[0].click());
  await page.waitForSelector("[data-skill-text]");
  pruefe("Repo-Skill im Editor schreibgeschützt",
    await page.$eval("[data-skill-text]", (t) => t.readOnly) && !(await page.$("[data-skill-speichern]")));
  await page.keyboard.press("Escape");
  await warte(200);

  const links = await page.$$eval("[data-einstellung-skills] a[download]", (as) => as.map((a) => a.getAttribute("href")));
  pruefe("Export: alle + je Skill als ZIP", links.includes("/api/skills/export") && links.includes("/api/skills/rueckfragen-buendeln/export"), links);

  // Import: Server meldet „gibt es schon“ → Nachfrage → mit ersetzen
  const eingabe = await page.$("[data-einstellung-skills] input[type=file]");
  const zipPfad = "/tmp/probe.zip";
  require("fs").writeFileSync(zipPfad, Buffer.from("PK\x05\x06" + "\0".repeat(18), "binary"));
  await eingabe.uploadFile(zipPfad);
  await warte(300);
  await dialogOk();
  await warte(300);
  const imp = (await aufrufe()).filter((a) => a.url.startsWith("/api/skills/import"));
  pruefe("Import fragt bei Namensgleichheit und ersetzt erst nach Ja", imp.length === 2 && imp[1].url.includes("ersetzen=true"), imp.map((a) => a.url));

  // Von Maschine übernehmen: Maschine wählen, Skill bestätigen
  await page.click("[data-skill-uebernehmen]");
  await page.waitForSelector("[data-wahl='server']");
  await page.click("[data-wahl='server']");
  await dialogOk();
  await warte(300);
  const ueb = (await aufrufe()).find((a) => a.url === "/api/skills/uebernehmen");
  pruefe("Übernehmen: bug-hunt von server", ueb?.rumpf?.maschine === "server" && ueb.rumpf.namen.join() === "bug-hunt", ueb);
  pruefe("…und steht danach in der Liste", !!(await page.$("[data-skill='bug-hunt']")));

  // In Projekt kopieren
  await page.$$eval("[data-skill='rueckfragen-buendeln'] button", (bs) => bs.find((b) => b.textContent.includes("Projekt")).click());
  await page.waitForSelector("[data-dialog-wahl] button");
  await page.click("[data-dialog-wahl] button");
  await warte(300);
  const inp = (await aufrufe()).find((a) => a.url.endsWith("/in-projekt"));
  pruefe("In Projekt: werkstatt/bot", inp?.rumpf?.verbindung === "werkstatt" && inp.rumpf.projekt === "bot", inp);
  await dialogOk();

  console.log("Sammelstelle:");
  await page.goto(BASIS + "?panel=sammelstelle", { waitUntil: "networkidle0" });
  await page.click("[data-oeffnen]");
  await page.waitForSelector("[data-sammelstelle] [data-sammel-frage]");
  await warte(300);
  const box = await page.$eval("[data-sammelstelle] > div", (d) => { const r = d.getBoundingClientRect(); return { l: r.left, r: r.right, o: r.top, u: r.bottom }; });
  pruefe("Handy: Sammelstelle ganz im Bild", box.l >= 0 && box.r <= 390 && box.o >= 0 && box.u <= 780, box);
  pruefe("wartendes Terminal mit Frage", await page.$eval("[data-sammel-terminal='bot']", (b) => b.textContent.includes("Tee oder Kaffee")));
  const gruppen = await page.$$eval("[data-sammel-absender]", (gs) => gs.map((g) => [g.dataset.sammelAbsender, g.querySelectorAll("[data-sammel-frage]").length]));
  pruefe("Rückfragen nach Absender, dringende zuerst", JSON.stringify(gruppen) === JSON.stringify([["backend", 1], ["frontend", 2]]), gruppen);
  pruefe("Frage unter Agenten nicht in der Sammelstelle", !(await page.$("[data-sammel-frage='q4']")));
  pruefe("„dringend“ sichtbar", await page.$eval("[data-sammel-frage='q3']", (f) => f.textContent.includes("dringend")));
  pruefe("nächste Runde angezeigt", !!(await page.$("[data-naechste-runde]")));
  await page.$$eval("[data-sammel-frage='q1'] button", (bs) => bs.find((b) => b.textContent === "grün").click());
  await warte(400);
  const antwort = (await aufrufe()).find((a) => a.url.includes("/q1/answer"));
  pruefe("Knopf beantwortet q1 („grün“) und sie verschwindet", antwort?.rumpf?.text === "grün" && !(await page.$("[data-sammel-frage='q1']")), antwort);
  await page.type("[data-sammel-frage='q2'] input", "ja, umbenennen");
  await page.keyboard.press("Enter");
  await warte(400);
  const a2 = (await aufrufe()).find((a) => a.url.includes("/q2/answer"));
  pruefe("Textfeld + Enter beantwortet q2", a2?.rumpf?.text === "ja, umbenennen", a2);
  const neuIds = await page.$$eval("[data-sammel-neu]", (es) => es.map((e) => e.dataset.sammelNeu));
  pruefe("„Neu“: neueste zuerst", neuIds.join() === "r2,r1", neuIds);
  await page.$eval("[data-sammel-neu='r2'] button", (b) => b.click());
  await warte(300);
  pruefe("einzeln abhaken", (await page.$$eval("[data-sammel-neu]", (es) => es.map((e) => e.dataset.sammelNeu))).join() === "r1");
  await page.click("[data-alle-abhaken]");
  await warte(300);
  pruefe("alle abhaken", !(await page.$("[data-sammel-neu]")));
  await page.click("[data-sammel-terminal='bot']");
  await warte(200);
  const ev = await page.evaluate(() => window.__ereignisse);
  pruefe("Tipp aufs Terminal öffnet es und schließt die Sammelstelle",
    ev[0]?.name === "werkstatt" && ev[0]?.sid === "p:bot" && !(await page.$("[data-sammelstelle]")), ev);

  console.log("Runden-Einstellung:");
  await page.select("[data-runde-takt]", "45");
  await page.$eval("[data-ruhe-von]", (i) => { i.value = ""; i.dispatchEvent(new Event("input", { bubbles: true })); });
  const st = await page.evaluate(() => window.__settings.meldungen);
  pruefe("Takt 45 min gesetzt", st.runde_min === 45, st);

  pruefe("keine Skriptfehler", skriptfehler.length === 0, skriptfehler.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Fehler` : "\nAlles grün");
  process.exit(fehler ? 1 : 0);
})();
