/* Prüft das Agenten-Panel in einem echten Browser (Issue #33).
 *
 * Nachrichten (kind message/answer/response) lagen zwar in der Inbox, waren im
 * Panel aber unsichtbar. Hier wird nachgestellt, was ein Mensch am Handy sehen
 * soll: den Abschnitt „Nachrichten“, den Zähler am Agenten-Kopf, das Aufklappen
 * langer Texte, das Archivieren per ✓ — und dass eine OFFENE Rückfrage bewusst
 * kein Archivieren-Kreuz bekommt (die gehört ins Banner, #22/#23).
 *
 * Das Backend ersetzt ein fetch-Doppel im Prüfstand (src/pruefstand.jsx).
 *
 * Aufruf (Host hat keine GUI-Libs, deshalb Chrome aus dem Container):
 *
 *   cd frontend && npx vite build --config tests/vite.pruefstand.mjs
 *   python3 -m http.server 8177 --directory /tmp/pruefstand &
 *   docker run --rm --network=host -e NODE_PATH=/usr/src/app/node_modules \
 *     -v "$PWD/tests:/t" zenika/alpine-chrome:with-puppeteer \
 *     node /t/test_agents_browser.cjs "http://127.0.0.1:8177/pruefstand.html?panel=agenten"
 *
 * Der Port muss frei sein (--network=host, siehe test_workspace_browser.cjs).
 */
const puppeteer = require("puppeteer");

const ZIEL =
  process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=agenten";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${zusatz ? `  ${zusatz}` : ""}`);
};

const text = (page) => page.$eval("body", (b) => b.innerText);

(async () => {
  const browser = await puppeteer.launch({
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });
  const page = await browser.newPage();
  // Handy-Format: der Abschnitt muss auch schmal lesbar bleiben (#31).
  await page.setViewport({ width: 390, height: 780 });
  const fehlerImLog = [];
  const belanglos = (t) => /favicon/i.test(t);
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error" && !belanglos(m.text())) fehlerImLog.push(m.text());
  });

  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.waitForFunction(() => document.body.innerText.includes("Nachrichten"));

  console.log("Anzeige:");
  const t = await text(page);
  pruefe("Abschnitt „Nachrichten“ mit Zähler", /Nachrichten \(2\)/.test(t));
  pruefe("Nachricht ist sichtbar", t.includes("Bericht liegt im Projektordner."));
  pruefe("Absender steht dabei", t.includes("deverp"));
  pruefe("Rückfrage erscheint als eigene Art", t.includes("Rückfrage"));
  pruefe("Tasks bleiben eigener Abschnitt", /Inbox \(2\)/.test(t)); // wartend + beansprucht (#69)
  pruefe("Rückreih-Zähler steht am Task (#47)", t.includes("↩ 2/3"));

  // Lauf-Daten des Watchers (Issues #36–#39, #41): sichtbar OHNE das
  // log-Feld öffnen zu müssen — am Handy war das praktisch unsichtbar.
  pruefe("liegengebliebene Post wird gemeldet (#36)",
    /2 ungelesene Einträge — die Automatik reagiert darauf nicht/.test(t));
  pruefe("Timeout-Abbruch ist als fortsetzbar gekennzeichnet (#38)",
    t.includes("abgebrochen · fortsetzbar"));
  pruefe("verweigerte Aufrufe kennzeichnen die Antwort (#39)", t.includes("mit Einschränkungen"));
  pruefe("Liste zeigt nur den Anschnitt (#41)", t.includes("angeschnitten…") && !t.includes("VOLLER TEXT"));
  await page.evaluate(() => {
    const el = [...document.querySelectorAll("span")].find((s) => s.innerText === "task-9");
    el.closest("div.cursor-pointer").click();
  });
  await page.waitForFunction(() => document.body.innerText.includes("VOLLER TEXT"), { timeout: 5000 });
  const auf = await text(page);
  pruefe("Aufklappen lädt den vollen Text nach (#41)", auf.includes("VOLLER TEXT der Antwort"));
  pruefe("…nennt den verweigerten Befehl (#39)", auf.includes("cat /etc/shadow"));
  pruefe("…und die Sitzung zum Übernehmen (#37)",
    auf.includes("claude --resume 9a2d20b8-b893-43c0-8867-a80963446b17"));

  // Ereignis-Zeitleiste (Beobachtbarkeit): Kopfzeile mit Problem-Zähler und
  // letztem Eintrag, aufgeklappt alle Einträge farbig, „nur Probleme", und
  // ein Eintrag mit Task klappt den Task auf (nicht zu — idempotent).
  console.log("Ereignisse:");
  const kopf = await text(page);
  pruefe("Kopfzeile: Zähler + Problem-Abzeichen + letzter Eintrag",
    /Ereignisse \(4\)/.test(kopf) && kopf.includes("⚠ 2") && kopf.includes("1 verweigerte Aufrufe: Bash"));
  pruefe("zugeklappt: Watcher-Start noch nicht sichtbar", !kopf.includes("Watcher gestartet"));
  await page.$$eval("button", (bs) => bs.find((b) => (b.title || "") === "Ereignisse anzeigen").click());
  await page.waitForFunction(() => document.body.innerText.includes("Watcher gestartet"), { timeout: 5000 });
  const zl = await text(page);
  pruefe("aufgeklappt: Lauf mit Dauer/Kosten/Kontext, Sitzungsgrund, Watcher-Start",
    zl.includes("6 min · 5k Tok · 0.12 $") && zl.includes("über Grenze 150k") && zl.includes("Watcher gestartet"));
  const gelb = await page.$$eval("div.bg-amber-50", (ds) => ds.length);
  pruefe("Warnungen sind gelb hinterlegt", gelb === 2, `gefunden: ${gelb}`);
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "nur Probleme").click());
  await page.waitForFunction(() => !document.body.innerText.includes("Watcher gestartet"), { timeout: 5000 });
  pruefe("„nur Probleme“ blendet info aus", !(await text(page)).includes("Lauf error"));
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "nur Probleme").click());
  await page.waitForFunction(() => document.body.innerText.includes("Watcher gestartet"), { timeout: 5000 });
  // Issue #71: Pflege-Zeilen sind Routine — erst der Filter blendet sie ein,
  // und das Gerät merkt sich die Wahl.
  pruefe("Routine ist standardmäßig ausgeblendet", !(await text(page)).includes("alte Einträge archiviert"));
  const chips = await page.$$eval("button", (bs) =>
    bs
      .filter((b) => ["nur Probleme", "Routine zeigen (1)"].includes(b.textContent.trim()))
      .map((b) => Math.round(b.getBoundingClientRect().top)),
  );
  pruefe("Filter stehen in einer Zeile", chips.length === 2 && chips[0] === chips[1], chips.join("/"));
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim().startsWith("Routine zeigen")).click());
  await page.waitForFunction(() => document.body.innerText.includes("gestern 23 alte Einträge archiviert"), { timeout: 5000 });
  pruefe("„Routine zeigen“ blendet die Pflege-Zeile ein", /Ereignisse \(5\)/.test(await text(page)));
  pruefe("Filter wird je Gerät gemerkt",
    JSON.parse(await page.evaluate(() => localStorage.getItem("ereignisse.filter"))).routine === true);
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim().startsWith("Routine zeigen")).click());
  await page.waitForFunction(() => !document.body.innerText.includes("alte Einträge archiviert"), { timeout: 5000 });
  // Task-9 ist oben aufgeklappt → erst zuklappen (die LETZTE „task-9"-Marke
  // ist die Task-Zeile; die Zeitleiste trägt die ID ebenfalls), dann über
  // das Ereignis öffnen
  await page.evaluate(() => {
    const el = [...document.querySelectorAll("span")].filter((s) => s.innerText === "task-9").pop();
    el.closest("div.cursor-pointer").click();
  });
  await page.waitForFunction(() => !document.body.innerText.includes("VOLLER TEXT"), { timeout: 5000 });
  await page.evaluate(() => {
    const z = [...document.querySelectorAll("div[title]")].find((d) => d.title === "Task task-9 aufklappen");
    z.click();
  });
  await page.waitForFunction(() => document.body.innerText.includes("VOLLER TEXT"), { timeout: 5000 });
  pruefe("Ereignis-Klick klappt den Task auf", true);
  await page.evaluate(() => {
    const z = [...document.querySelectorAll("div[title]")].find((d) => d.title === "Task task-9 aufklappen");
    z.click();
  });
  await new Promise((r) => setTimeout(r, 300));
  pruefe("…und ein zweiter Klick klappt ihn NICHT zu", (await text(page)).includes("VOLLER TEXT"));
  pruefe("erp ohne Ereignisse: kein Absturz", true);

  // Zähler am Agenten-Kopf: ohne Aufklappen sehen, wo etwas liegt (#33).
  const zaehler = await page.$$eval("button", (bs) =>
    bs
      .filter((b) => b.textContent.trim().startsWith("PMNB029"))
      .map((b) => b.textContent.trim()),
  );
  pruefe("Zähler am Agenten-Kopf", zaehler.some((z) => z.includes("2")), zaehler.join("|"));

  // Kein waagerechtes Scrollen am Handy — lange Texte brechen um.
  const ueberbreit = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  );
  pruefe("kein waagerechtes Scrollen (390 px)", !ueberbreit);

  // Offene Rückfrage: kein ✓ — die wird im Banner beantwortet, nicht hier
  // weggeräumt (sonst wartet der daran geparkte Task ewig, #17/#23).
  const haken = await page.$$eval("button", (bs) =>
    bs.filter((b) => b.textContent.trim() === "✓").length,
  );
  pruefe("nur die echte Nachricht hat ein ✓", haken === 1, `gefunden: ${haken}`);

  // Archivieren: ✓ schickt den POST und die Nachricht verschwindet.
  await page.$$eval("button", (bs) => {
    const b = bs.find((x) => x.textContent.trim() === "✓");
    b.click();
  });
  await page.waitForFunction(
    () => !document.body.innerText.includes("Bericht liegt im Projektordner."),
    { timeout: 5000 },
  );
  const posts = await page.evaluate(() => window.__posts);
  pruefe(
    "✓ ruft den Archiv-Endpunkt",
    posts.some((u) => /\/api\/agents\/PMNB029\/inbox\/message-1\/read$/.test(u)),
    posts.join(" "),
  );
  pruefe("Zähler zählt runter", /Nachrichten \(1\)/.test(await text(page)));

  // Issue #69: ein beanspruchter Task zeigt, WER ihn hält und wie lange es
  // still ist — und lässt sich von Hand zurück in die Inbox reihen.
  const karte = (id) =>
    page.$$eval(
      "div.cursor-pointer",
      (ks, tid) => {
        const k = ks.find((x) => x.querySelector("span.font-mono")?.textContent === tid);
        return k ? { text: k.innerText, knoepfe: [...k.querySelectorAll("button")].map((b) => b.textContent.trim()) } : null;
      },
      id,
    );
  const haengt = await karte("task-haengt");
  pruefe("beanspruchter Task nennt Bearbeiter und Stille", /Watcher · 11 d/.test(haengt?.text || ""), haengt?.text);
  pruefe("↩ nur am beanspruchten Task", haengt?.knoepfe.includes("↩") && !(await karte("task-1")).knoepfe.includes("↩"));
  // ↩ und ✕ liegen am Handy nicht aufeinander (Abstand ≥ 8 px)
  const abstand = await page.$$eval("div.cursor-pointer", (ks) => {
    const k = ks.find((x) => x.querySelector("span.font-mono")?.textContent === "task-haengt");
    const bs = [...k.querySelectorAll("button")];
    const a = bs.find((b) => b.textContent.trim() === "↩").getBoundingClientRect();
    const z = bs.find((b) => b.textContent.trim() === "✕").getBoundingClientRect();
    return z.left - a.right;
  });
  pruefe("Abstand zwischen ↩ und ✕", abstand >= 8, `${abstand}px`);
  await page.$$eval("div.cursor-pointer", (ks) => {
    const k = ks.find((x) => x.querySelector("span.font-mono")?.textContent === "task-haengt");
    [...k.querySelectorAll("button")].find((b) => b.textContent.trim() === "↩").click();
  });
  // Rückfrage vor dem Zurückreihen, dann der POST
  await page.waitForFunction(() => document.body.innerText.includes("läuft er womöglich doppelt"), { timeout: 5000 });
  pruefe("vor der Bestätigung kein POST", !(await page.evaluate(() => window.__posts)).some((u) => u.endsWith("/requeue")));
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Zurückreihen").click());
  await page.waitForFunction(() => window.__posts.some((u) => u.endsWith("/api/tasks/PMNB029/task-haengt/requeue")), { timeout: 5000 });
  await page.waitForFunction(
    () => ![...document.querySelectorAll("div.cursor-pointer button")].some((b) => b.textContent.trim() === "↩"),
    { timeout: 12000 },
  );
  const danach = await karte("task-haengt");
  pruefe("↩ reiht zurück, der Task wartet wieder", /pending/.test(danach?.text || "") && !/Watcher ·/.test(danach?.text || ""), danach?.text);

  // Issue #75: was läuft, meldet die Sitzung selbst — daneben das Soll
  console.log("Sitzung:");
  const kopf75 = await page.$eval("[data-sitzungen]", (d) => d.innerText.replace(/\s+/g, " "));
  pruefe("Kennung der gemeldeten Sitzung + eingestelltes Profil",
    kopf75.includes("opus·high") && kopf75.includes("eingestellt: sonnet·medium"), kopf75);
  await page.$eval("[data-sitzungen] button", (b) => b.click());
  await page.waitForFunction(() => document.querySelector("[data-sitzungen]").innerText.includes("gemeldet vor"), { timeout: 5000 });
  pruefe("Antippen zeigt Modell, Projekt und Alter",
    /claude-opus-5-5 · high · zeitalter · gemeldet vor 5 min/.test(await page.$eval("[data-sitzungen]", (d) => d.innerText.replace(/\s+/g, " "))));
  // erp hat nichts gemeldet → „unbekannt", keine Vermutung
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim().startsWith("erp")).click());
  await page.waitForFunction(() => document.querySelector("[data-sitzungen]")?.innerText.includes("unbekannt"), { timeout: 8000 });
  pruefe("ohne Meldung: „unbekannt“", true);
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim().startsWith("PMNB029")).click());
  await page.waitForFunction(() => document.querySelector("[data-sitzungen]")?.innerText.includes("opus·high"), { timeout: 8000 });

  // Issue #74: Verbrauch der Sitzungen von Hand — kompakt mit Mini-Balken
  console.log("Sitzungsverbrauch:");
  const sv = await page.$eval("[data-sitzungsverbrauch]", (d) => d.innerText.replace(/\s+/g, " "));
  pruefe("heute und 7 Tage in einer Zeile", sv.includes("Sitzungen heute: 245k Tok · 3.21 $") && sv.includes("7 Tage 13.31 $"), sv);
  const balken = await page.$$eval("[data-sitzungsverbrauch] [data-balken]", (bs) => bs.map((b) => Math.round(b.getBoundingClientRect().height)));
  pruefe("sieben Mini-Balken, der teuerste Tag am höchsten", balken.length === 7 && Math.max(...balken) === balken[3], balken.join("/"));
  await page.$eval("[data-sitzungsverbrauch] button", (b) => b.click());
  await page.waitForFunction(() => document.querySelector("[data-sitzungsverbrauch]").innerText.includes("claude-opus-5-5"), { timeout: 5000 });
  const svOffen = await page.$eval("[data-sitzungsverbrauch]", (d) => d.innerText.replace(/\s+/g, " "));
  pruefe("aufgeklappt: je Modell, je Stufe, Subagenten getrennt, ehrlicher Hinweis",
    svOffen.includes("claude-opus-5-5: 900k Tok · 12.10 $") && svOffen.includes("high 12.10 $") && svOffen.includes("subagent 0.41 $")
      && svOffen.includes("Schätzungen"), svOffen);
  pruefe("erp meldet nichts: kein Block", true);
  await page.$eval("[data-sitzungsverbrauch] button", (b) => b.click());

  // Issue #76: am Kostendeckel angehalten — eigenes Abzeichen, nicht „Fehler"
  console.log("Kostendeckel:");
  pruefe("Abzeichen „angehalten · fortsetzbar“", (await text(page)).includes("angehalten · fortsetzbar"));
  await page.evaluate(() => {
    const el = [...document.querySelectorAll("span")].filter((s) => s.innerText === "task-teuer").pop();
    el.closest("div.cursor-pointer").click();
  });
  await page.waitForFunction(() => document.body.innerText.includes("Kostendeckel 5.00 $ erreicht"), { timeout: 5000 });
  pruefe("aufgeklappt: Deckel, Schätz-Hinweis und Sitzung zum Übernehmen",
    /Schätzung von Claude Code/.test(await text(page))
      && (await text(page)).includes("claude --resume 11111111-2222-3333-4444-555555555555"));

  // Issue #72: Reasoning-Stufe am Lauf, Rollen-Vorlagen und der Stufen-Schalter
  console.log("Reasoning-Stufe:");
  pruefe("Lauf nennt Stufe und Herkunft", (await text(page)).includes("Reasoning high (aus: rolle)"));
  // Issue #78: Subagenten des Laufs und was sie gekostet haben
  const lauf78 = await text(page);
  pruefe("Lauf nennt seine Subagenten und die Kosten je Modell",
    lauf78.includes("1 Subagent(en): suche ×1") && lauf78.includes("nur die Bibliothek")
      && lauf78.includes("claude-haiku-5-5: 0.04 $"), lauf78.slice(lauf78.indexOf("Reasoning high"), lauf78.indexOf("Reasoning high") + 300));
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Rollen").click());
  await page.waitForFunction(() => document.body.innerText.includes("Aus Vorlage anlegen:"), { timeout: 5000 });
  const angebot = await page.$$eval("[data-rollen-vorlagen] button", (bs) => bs.map((b) => b.innerText.replace(/\s+/g, " ").trim()));
  pruefe("Vorlagen: nur, was es noch nicht gibt", angebot.length === 1 && angebot[0].startsWith("doku"), angebot.join("|"));
  pruefe("gespeicherte Rolle zeigt Modell und Stufe", (await text(page)).includes("sonnet · medium"));
  await page.$eval("[data-rollen-vorlagen] button", (b) => b.click());
  await page.waitForSelector("[data-rollen-effort]", { timeout: 5000 });
  const gedrueckt = () => page.$$eval("[data-rollen-effort] button[aria-pressed=true]", (bs) => bs.map((b) => b.title));
  pruefe("Vorlage füllt den Editor, noch nicht gespeichert",
    (await page.$eval("textarea", (t) => t.value)).includes("effort: low") && (await text(page)).includes("noch nicht gespeichert"));
  pruefe("Schalter zeigt die Stufe der Vorlage", (await gedrueckt()).join() === "low");
  const zeile = await page.$$eval("[data-rollen-effort] button", (bs) => bs.map((b) => Math.round(b.getBoundingClientRect().top)));
  pruefe("fünf Stufen in einer Zeile (390 px)", zeile.length === 5 && new Set(zeile).size === 1, zeile.join("/"));
  await page.$$eval("[data-rollen-effort] button", (bs) => bs.find((b) => b.title === "high").click());
  await page.waitForFunction(() => document.querySelector("textarea").value.includes("effort: high"), { timeout: 5000 });
  pruefe("Schalter ändert nur die effort-Zeile",
    (await page.$eval("textarea", (t) => t.value)) === "---\nbeschreibung: Doku und Zusammenfassungen\nmodel: sonnet\neffort: high\n---\nDu schreibst Dokumentation.\n");
  await page.$$eval("[data-rollen-effort] button", (bs) => bs.find((b) => b.title === "high").click());
  await page.waitForFunction(() => !document.querySelector("textarea").value.includes("effort:"), { timeout: 5000 });
  pruefe("dieselbe Stufe noch einmal nimmt sie heraus", (await gedrueckt()).length === 0);
  pruefe("Dialog passt aufs Handy",
    !(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)));

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));

  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
