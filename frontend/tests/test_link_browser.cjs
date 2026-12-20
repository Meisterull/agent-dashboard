/* Links im Terminal (20.12.2026) gegen das ECHTE Terminal.jsx: Tipp auf einen
 * Link öffnet am Handy das Menü (öffnen/kopieren), auch über Zeilen, die
 * Claude Code selbst umbrochen hat; Wisch und Tipp daneben tun das nicht;
 * langer Druck bietet Link UND Zeile/Absatz. Am PC: Klick öffnet den Link.
 * Echte Touch-Ereignisse über CDP; jeweils mit und ohne Maus-Modus (tmux).
 *
 *   cd frontend && npx vite build --config tests/vite.pruefstand.mjs
 *   python3 -m http.server 8177 --directory /tmp/pruefstand &
 *   docker run --rm --network=host -e NODE_PATH=/usr/src/app/node_modules \
 *     -v "$PWD/tests:/t" zenika/alpine-chrome:with-puppeteer \
 *     node /t/test_link_browser.cjs "http://127.0.0.1:8177/pruefstand.html?panel=link"
 */
const puppeteer = require("puppeteer");
const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=link";
let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((ok) => setTimeout(ok, ms));

// Bildschirmpunkt der Zelle, in der `text` (erste Zeile, die ihn enthält) bei Zeichen `um` steht
const stelle = (page, text, um = 0, nr = 0) =>
  page.evaluate(
    (text, um, nr) => {
      const rows = [...document.querySelectorAll(".xterm-rows > div")];
      const scr = document.querySelector(".xterm-screen").getBoundingClientRect();
      const cols = JSON.parse(window.__gesendet.find((x) => x.includes("resize"))).cols;
      const zw = scr.width / cols;
      for (const r of rows) {
        const t = r.textContent.replace(/ /g, " ");
        const i = t.indexOf(text);
        if (i >= 0 && nr-- === 0) {
          const b = r.getBoundingClientRect();
          return { x: scr.left + (i + um + 0.5) * zw, y: b.top + b.height / 2 };
        }
      }
      return null;
    },
    text,
    um,
    nr,
  );

async function handy(browser, maus) {
  console.log(`\nHandy${maus ? " (Maus-Modus wie tmux)" : ""}`);
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  await page.goto(ZIEL + (maus ? "&maus" : ""), { waitUntil: "networkidle0" });
  await page.waitForFunction(() => [...document.querySelectorAll(".xterm-rows > div")].some((r) => r.textContent.includes("pull/42")));
  await warte(300);
  const cdp = await page.target().createCDPSession();
  const touch = (type, x, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  const tipp = async (p) => {
    await touch("touchStart", p.x, p.y);
    await warte(80);
    await touch("touchEnd");
    await warte(250);
  };
  const menue = () =>
    page.evaluate(() => {
      const z = document.querySelector("[data-link-ziel]");
      const a = document.querySelector("[data-link-oeffnen]");
      return z ? { ziel: z.textContent, href: a?.href, target: a?.target, rel: a?.rel, text: document.body.innerText } : null;
    });
  const zu = async () => {
    await page.evaluate(() => document.querySelector(".absolute.inset-0.z-20")?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true })));
    await warte(150);
  };

  const pr = await stelle(page, "https://github.com/b/p/pull/42", 12);
  await tipp(pr);
  let m = await menue();
  pruefe("Tipp auf den Link öffnet das Menü", !!m);
  pruefe("Menü nennt die Adresse", m?.ziel === "https://github.com/b/p/pull/42", JSON.stringify(m?.ziel));
  pruefe("„Link öffnen“ ist ein echter Link in neuem Tab", m?.href === "https://github.com/b/p/pull/42" && m?.target === "_blank" && /noopener/.test(m?.rel || ""));
  pruefe("Tastatur bleibt zu (kein Fokus im Terminal)", await page.evaluate(() => !document.activeElement?.classList.contains("xterm-helper-textarea")));
  await zu();

  // lange Adresse, von „Claude Code“ hart umbrochen: Tipp in eine Folgezeile
  const lang = await page.evaluate(() => window.__langeAdresse);
  const folge = await stelle(page, "abcdefghij", 3, 2); // dritte Zeile der Adresse
  await tipp(folge);
  m = await menue();
  pruefe("umbrochene Adresse: Tipp in der Folgezeile liefert die ganze", m?.ziel === lang, `${(m?.ziel || "").length} statt ${lang.length} Zeichen`);
  await zu();

  const daneben = await stelle(page, "Verlauf 38", 2);
  await tipp(daneben);
  pruefe("Tipp auf Text ohne Link: kein Menü", !(await page.evaluate(() => document.querySelector(".absolute.inset-0.z-20"))));

  // Wisch über den Link: kein Menü
  await touch("touchStart", pr.x, pr.y);
  for (let i = 1; i <= 6; i++) {
    await touch("touchMove", pr.x, pr.y - i * 15);
    await warte(16);
  }
  await touch("touchEnd");
  await warte(300);
  pruefe("Wisch über den Link: kein Menü", !(await menue()));
  await page.evaluate(() => window.__ws && 0);

  // langer Druck: Link UND Zeile/Absatz
  const pr2 = await stelle(page, "https://github.com/b/p/pull/42", 12);
  if (pr2) {
    await touch("touchStart", pr2.x, pr2.y);
    await warte(700);
    await touch("touchEnd");
    await warte(250);
    m = await menue();
    pruefe("langer Druck auf den Link: Link + Zeile kopieren", m?.ziel === "https://github.com/b/p/pull/42" && /Zeile kopieren/.test(m?.text || ""));
    // kopieren schließt das Menü
    await page.evaluate(() => document.querySelector("[data-link-kopieren]")?.click());
    await warte(200);
    pruefe("„Link kopieren“ schließt das Menü und meldet ✓", !(await menue()) && /✓ kopiert/.test(await page.evaluate(() => document.body.innerText)));
  } else pruefe("Link nach dem Wisch noch im Bild", false);
  await page.close();
}

async function pc(browser, maus) {
  console.log(`\nPC${maus ? " (Maus-Modus wie tmux)" : ""}`);
  const page = await browser.newPage();
  await page.setViewport({ width: 1100, height: 700 });
  await page.goto(ZIEL + (maus ? "&maus" : ""), { waitUntil: "networkidle0" });
  await page.waitForFunction(() => [...document.querySelectorAll(".xterm-rows > div")].some((r) => r.textContent.includes("pull/42")));
  await warte(300);
  await page.evaluate(() => {
    window.__geoeffnet = [];
    window.open = (u) => window.__geoeffnet.push(u);
  });
  const pr = await stelle(page, "https://github.com/b/p/pull/42", 12);
  await page.mouse.move(pr.x - 30, pr.y);
  await page.mouse.move(pr.x, pr.y, { steps: 3 });
  await warte(300);
  const unterstrichen = await page.evaluate(() => !!document.querySelector(".xterm-rows u, .xterm-rows .xterm-underline-1, .xterm-screen.xterm-cursor-pointer, .xterm-cursor-pointer"));
  pruefe("Darüberfahren: Link wird hervorgehoben (Zeiger)", unterstrichen);
  await page.mouse.down();
  await page.mouse.up();
  await warte(200);
  const g = await page.evaluate(() => window.__geoeffnet);
  pruefe("Klick öffnet den Link", g.length === 1 && g[0] === "https://github.com/b/p/pull/42", JSON.stringify(g));
  await page.close();
}

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  await handy(browser, false);
  await handy(browser, true);
  await pc(browser, false);
  await pc(browser, true);
  await browser.close();
  console.log(fehler ? `\n${fehler} FEHLER` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
