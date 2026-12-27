/* Tastenleiste unter dem Terminal am Handy (aufgeräumt 27.12.2026).
 *
 * Vorne nur ⚡ Esc Tab ↑ ↓ ⏎ Strg ⌨ 📎 ⋯ — die Zeile passt OHNE Wischen auf
 * ein 390-px-Telefon. „⋯“ klappt eine zweite Zeile mit dem Rest auf (Pfeile,
 * Pos1/Ende, Kopieren, Schrift …); die ist breiter als das Telefon und muss
 * gewischt werden. Jeder Knopf fängt `pointerdown` mit preventDefault ab (kein
 * Fokus-Klau); dass das den Wisch NICHT abwürgt, hält dieser Test fest.
 * ⋯ bleibt je Gerät gemerkt (ui.tastenMehr).
 *
 * Aufruf: siehe test_workspace_browser.cjs (Chrome aus dem Container).
 */
const puppeteer = require("puppeteer");

const ZIEL =
  process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=keybar";

(async () => {
  const browser = await puppeteer.launch({
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });
  const page = await browser.newPage();
  await page.setViewport({
    width: 390, height: 780, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2,
  });
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.evaluate(() => localStorage.removeItem("ui.tastenMehr"));
  await page.reload({ waitUntil: "networkidle0" });
  await page.waitForSelector("[data-tastenleiste]");

  let fehler = 0;
  const pruefe = (was, ok, zusatz = "") => {
    if (!ok) fehler++;
    console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz ? `  ${zusatz}` : ""}`);
  };
  const warte = (ms) => new Promise((r) => setTimeout(r, ms));

  const haupt = await page.$eval("[data-tastenleiste]", (l) => ({
    breite: l.clientWidth, inhalt: l.scrollWidth,
    knoepfe: [...l.querySelectorAll("button")].map((b) => b.textContent.trim()),
  }));
  pruefe("Hauptzeile passt ohne Wischen", haupt.inhalt <= haupt.breite, `${haupt.inhalt}/${haupt.breite} px`);
  pruefe("Hauptzeile: ⚡ Esc Tab ↑ ↓ ⏎ Strg … ⋯",
    ["⚡", "Esc", "Tab", "↑", "↓", "⏎", "Strg", "⋯"].every((k) => haupt.knoepfe.includes(k)) && !haupt.knoepfe.includes("Pos1"),
    haupt.knoepfe.join(" "));
  pruefe("zweite Zeile zu", !(await page.$("[data-tastenleiste-mehr]")));

  await page.tap("[data-tasten-mehr]");
  await warte(150);
  const masse = await page.$eval("[data-tastenleiste-mehr]", (leiste) => {
    const knopf = leiste.querySelectorAll("button")[6].getBoundingClientRect();
    const l = leiste.getBoundingClientRect();
    return {
      breite: leiste.clientWidth, inhalt: leiste.scrollWidth,
      knopfX: knopf.x + knopf.width / 2, knopfY: knopf.y + knopf.height / 2,
      luecke: l.y + l.height - 1,
      knoepfe: [...leiste.querySelectorAll("button")].map((b) => b.textContent.trim()),
    };
  });
  pruefe("⋯ zeigt Pos1, Ende, ←, →, A+", ["Pos1", "Ende", "←", "→", "A+"].every((k) => masse.knoepfe.includes(k)), masse.knoepfe.join(" "));
  pruefe("zweite Zeile ist breiter als das Telefon", masse.inhalt > masse.breite, `${masse.inhalt} px Inhalt`);

  const wischen = async (x, y) => {
    await page.evaluate(() => {
      document.querySelector("[data-tastenleiste-mehr]").scrollLeft = 0;
    });
    await page.touchscreen.touchStart(x, y);
    for (let i = 1; i <= 10; i++) await page.touchscreen.touchMove(x - i * 12, y);
    await page.touchscreen.touchEnd();
    await warte(400);
    return page.evaluate(() => document.querySelector("[data-tastenleiste-mehr]").scrollLeft);
  };
  const aufKnopf = await wischen(masse.knopfX, masse.knopfY);
  const daneben = await wischen(masse.knopfX, masse.luecke); // Kante unter den Knöpfen
  pruefe("Wisch, der auf einem Knopf beginnt, scrollt", aufKnopf > 100, `scrollLeft = ${aufKnopf}`);
  pruefe("Wisch auf freier Fläche scrollt", daneben > 100, `scrollLeft = ${daneben}`);

  await page.reload({ waitUntil: "networkidle0" });
  await page.waitForSelector("[data-tastenleiste]");
  pruefe("⋯ bleibt nach dem Neuladen offen", !!(await page.$("[data-tastenleiste-mehr]")));

  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
