/* Wissensspeicher (27.12.2026) im Prüfstand, ?panel=wissen[&gast=1].
 *
 * Öffnen über dashboard:zeige, Liste mit Art/Bereich/global/veraltet, Suche
 * schickt q, Filter Veraltet/Global, Eintrag öffnen → ändern (PUT) und
 * „Stimmt noch“, Neu mit Projekt (POST, Bereich nur bei global), Fehler des
 * Servers (Geheimnis) bleibt sichtbar, Teilen-Text öffnet „Neu“ vorbelegt,
 * Einstellung: Bereich je Projekt (PUT), Vorschläge übernehmen/verwerfen.
 * Gast: nur lesen, kein ＋/⚙, Felder schreibgeschützt. Handy 390 px.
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
  const ids = () => page.$$eval("[data-wissen-eintrag]", (es) => es.map((e) => e.dataset.wissenEintrag));
  const tippe = async (sel, text) => {
    await page.$eval(sel, (el) => { el.value = ""; });
    await page.type(sel, text);
  };

  console.log("Liste und Suche:");
  await page.goto(BASIS + "?panel=wissen", { waitUntil: "networkidle0" });
  await page.click("[data-oeffnen]");
  await page.waitForSelector("[data-wissen-eintrag]");
  pruefe("zwei Einträge", (await ids()).length === 2);
  const zeile = await page.$eval("[data-wissen-eintrag='20250101-alt-cd34']", (b) => b.textContent);
  pruefe("Zeile: ⚖, ⚠ veraltet, Firma, global", zeile.includes("⚖") && zeile.includes("⚠") && zeile.includes("Firma") && zeile.includes("global"), zeile);
  const box = await page.$eval("[data-wissen] > div", (d) => { const r = d.getBoundingClientRect(); return { l: r.left, r: r.right, u: r.bottom }; });
  pruefe("Handy: Dialog im Bild", box.l >= 0 && box.r <= 390 && box.u <= 780, box);
  await page.type("[data-wissen-suche]", "chmod");
  await warte(600);
  pruefe("Suche schickt q und filtert", (await ids()).join() === "20261227-sftp-ab12"
    && (await aufrufe()).some((a) => a.url.includes("q=chmod")));
  await tippe("[data-wissen-suche]", " ");
  await page.keyboard.press("Backspace");
  await warte(500);
  await page.click("[data-wissen-filter='veraltet']");
  await warte(300);
  pruefe("Filter Veraltet", (await ids()).join() === "20250101-alt-cd34");
  await page.click("[data-wissen-filter='global']");
  await warte(300);
  pruefe("Filter Global", (await ids()).join() === "20250101-alt-cd34" && (await aufrufe()).some((a) => a.url.includes("projekt=global")));
  await page.click("[data-wissen-filter='alle']");
  await warte(300);

  console.log("Bearbeiten:");
  await page.click("[data-wissen-eintrag='20250101-alt-cd34']");
  await page.waitForSelector("[data-wissen-editor]");
  pruefe("Editor zeigt Herkunft und ⚠", (await page.$eval("[data-wissen-editor]", (e) => e.textContent)).includes("lange nicht bestätigt"));
  await page.click("[data-wissen-bestaetigen]");
  await warte(300);
  pruefe("„Stimmt noch“ → POST bestaetigen, zurück zur Liste",
    (await aufrufe()).some((a) => a.methode === "POST" && a.url.endsWith("/20250101-alt-cd34/bestaetigen")) && !(await page.$("[data-wissen-editor]")));
  await page.click("[data-wissen-eintrag='20261227-sftp-ab12']");
  await page.waitForSelector("[data-wissen-text]");
  await tippe("[data-wissen-text]", "Rechte mit icacls /grant setzen.");
  await page.click("[data-wissen-speichern]");
  await warte(300);
  const put = (await aufrufe()).find((a) => a.methode === "PUT" && a.url === "/api/wissen/20261227-sftp-ab12");
  pruefe("Ändern schickt PUT mit Text, ohne bereich bei Projekt", put?.rumpf?.text === "Rechte mit icacls /grant setzen." && !("bereich" in put.rumpf), put);

  console.log("Neu:");
  await page.click("[data-wissen-neu]");
  await page.waitForSelector("[data-wissen-titel]");
  pruefe("global: Bereich wählbar", !!(await page.$("[data-wissen-bereich]")));
  await page.select("[data-wissen-projekt]", "server/erp");
  pruefe("mit Projekt: kein Bereich-Feld", !(await page.$("[data-wissen-bereich]")));
  await page.type("[data-wissen-titel]", "Drucker im Büro");
  await page.type("[data-wissen-text]", "token: geheim1234567");
  await page.click("[data-wissen-speichern]");
  await warte(300);
  pruefe("Fehler des Servers bleibt im Editor", (await page.$eval("[data-wissen-fehler]", (e) => e.textContent)).includes("Geheimnis"));
  await tippe("[data-wissen-text]", "Steht im Flur.");
  await page.select("[data-wissen-art]", "entscheidung");
  await page.click("[data-wissen-speichern]");
  await warte(400);
  const post = (await aufrufe()).filter((a) => a.methode === "POST" && a.url === "/api/wissen").pop();
  pruefe("POST mit Projekt und Art", post?.rumpf?.projekt === "server/erp" && post.rumpf.art === "entscheidung" && post.rumpf.titel === "Drucker im Büro", post);
  pruefe("…und steht in der Liste", (await ids()).includes("20261227-neu-ef56"));

  await page.keyboard.press("Escape");
  await warte(200);
  await page.click("[data-teilen-wissen]");
  await page.waitForSelector("[data-wissen-text]");
  pruefe("Teilen öffnet „Neu“ mit dem Text", (await page.$eval("[data-wissen-text]", (t) => t.value)) === "Geteilter Text");
  await page.$$eval("[data-wissen-editor] button", (bs) => bs.find((b) => b.textContent === "Abbrechen").click());
  await warte(200);

  console.log("Einstellung:");
  await page.click("[data-wissen-zahnrad]");
  await page.waitForSelector("[data-wissen-bereich-von='server/fallakte']");
  await page.select("[data-wissen-bereich-von='server/fallakte']", "firma");
  await warte(300);
  const ein = (await aufrufe()).find((a) => a.url === "/api/wissen/einstellung");
  pruefe("Bereich je Projekt → PUT einstellung (alte bleiben)", ein?.rumpf?.bereiche?.["server/fallakte"] === "firma" && ein.rumpf.bereiche["server/erp"] === "firma", ein);
  await page.waitForSelector("[data-wissen-vorschlag='v1']");
  await page.$eval("[data-wissen-vorschlag='v1'] input", (i) => i.click());
  await page.click("[data-wissen-uebernehmen]");
  await warte(400);
  const erl = (await aufrufe()).find((a) => a.url === "/api/wissen/vorschlaege/erledigen");
  pruefe("Vorschlag v1 übernommen, verschwindet", erl?.rumpf?.uebernehmen?.join() === "v1" && !(await page.$("[data-wissen-vorschlag='v1']")), erl);
  await page.$eval("[data-wissen-vorschlag='v2'] input", (i) => i.click());
  await page.click("[data-wissen-verwerfen]");
  await warte(400);
  pruefe("Vorschlag v2 verworfen", !(await page.$("[data-wissen-vorschlag='v2']")));
  pruefe("Handy: Einstellung ohne Überlauf", await page.$eval("[data-wissen-einstellung]", (e) => e.scrollWidth <= e.clientWidth + 1));

  console.log("Gast:");
  await page.goto(BASIS + "?panel=wissen&gast=1", { waitUntil: "networkidle0" });
  await page.click("[data-oeffnen]");
  await page.waitForSelector("[data-wissen-eintrag]");
  pruefe("Gast: nur Eintrag seines Projekts, kein ＋ und kein ⚙",
    (await ids()).join() === "20261227-sftp-ab12" && !(await page.$("[data-wissen-neu]")) && !(await page.$("[data-wissen-zahnrad]")));
  await page.click("[data-wissen-eintrag='20261227-sftp-ab12']");
  await page.waitForSelector("[data-wissen-text]");
  pruefe("Gast: Felder nur lesen, kein Speichern",
    await page.$eval("[data-wissen-text]", (t) => t.readOnly) && !(await page.$("[data-wissen-speichern]")) && !(await page.$("[data-wissen-loeschen]")));

  pruefe("keine Skriptfehler", skriptfehler.length === 0, skriptfehler.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Fehler` : "\nAlles grün");
  process.exit(fehler ? 1 : 0);
})();
