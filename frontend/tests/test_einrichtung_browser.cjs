/* Einrichtungs-Assistent im echten Browser (Issue #79), Handy und PC.
 *
 * Eine neue Maschine von leer bis „Testnachricht beantwortet": ein Schritt je
 * Bildschirm, Fortschritt oben, Befehle mit Kopier-Knopf. Geprüft wird, was
 * der Mensch sehen und tun soll — Host-Key bewusst bestätigen, fehlende Teile
 * mit dem passenden Befehl, MCP/Skills/Inbox-Wache per Knopf, Probe mit
 * Rückmeldung — und dass „prüfen / reparieren" an einer bestehenden Maschine
 * beim bloßen Ansehen nichts ändert. Dazu der kurze Weg für Token-Maschinen.
 *
 * Aufruf wie test_agents_browser.cjs, aber ?panel=einrichtung.
 */
const puppeteer = require("puppeteer");

const ZIEL = process.argv[2] || "http://127.0.0.1:8177/pruefstand.html?panel=einrichtung";

let fehler = 0;
const pruefe = (was, ok, zusatz = "") => {
  if (!ok) fehler++;
  console.log(`  ${ok ? "✓" : "✗"} ${was}${!ok && zusatz ? `  ${zusatz}` : ""}`);
};
const warte = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 390, height: 780, hasTouch: true, isMobile: true });
  const fehlerImLog = [];
  page.on("pageerror", (e) => fehlerImLog.push(String(e)));
  page.on("console", (m) => m.type() === "error" && fehlerImLog.push(m.text()));
  await page.goto(ZIEL, { waitUntil: "networkidle0" });
  await page.waitForFunction(() => document.body.innerText.includes("werkstatt"), { timeout: 8000 });

  const text = (sel = "[data-einrichtung]") => page.$eval(sel, (d) => d.innerText.replace(/\s+/g, " "));
  const knopf = (beschriftung, wurzel = "[data-einrichtung]") =>
    page.$$eval(`${wurzel} button`, (bs, b) => { const k = bs.find((x) => x.textContent.trim().startsWith(b)); if (!k) throw new Error("kein Knopf: " + b); k.click(); }, beschriftung);
  const bis = (bedingung, ...args) => page.waitForFunction(bedingung, { timeout: 6000 }, ...args);
  const haken = () => page.$$eval("[data-fortschritt] [data-schritt]", (bs) => bs.map((b) => `${b.dataset.schritt}:${b.dataset.ok}`).join(" "));
  const aufrufe = (filter) => page.evaluate((f) => window.__aufrufe.filter((a) => a.methode !== "GET" && (!f || a.url.includes(f))), filter);
  const passt = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth
    && [...document.querySelectorAll("[data-einrichtung] *")].every((e) => e.getBoundingClientRect().right <= window.innerWidth + 1));
  const weiter = () => page.$eval("[data-weiter]", (b) => b.click());

  console.log("Verbindungen-Dialog (Handy):");
  const dialog = await page.$eval("body", (b) => b.innerText);
  pruefe("Knopf „Neue Maschine einrichten“ statt des alten Formulars",
    dialog.includes("Neue Maschine einrichten") && !(await page.$("input[placeholder='Host / IP']")));
  pruefe("Token-Maschine steht ohne Host in der Liste", dialog.includes("meldet sich selbst (Token)") && !dialog.includes("undefined"));

  console.log("Schritt 1 — Verbindung:");
  await page.click("[data-neue-maschine]");
  await page.waitForSelector("[data-einrichtung]");
  pruefe("sieben Schritte, die späteren erst nach dem Anlegen",
    (await page.$$eval("[data-fortschritt] [data-schritt]", (bs) => bs.map((b) => b.disabled).join(","))) === "false,true,true,true,true,true,true");
  await page.type("input[name=name]", "devbox");
  await page.type("input[name=user]", "dev");
  await page.type("input[name=host]", "192.0.2.77");
  await knopf("Anlegen");
  await bis(() => document.querySelector("[data-verbindung]"));
  const angelegt = (await aufrufe("/api/connections"))[0];
  pruefe("angelegt mit Pflicht zur Host-Key-Bestätigung",
    angelegt && angelegt.body.name === "devbox" && angelegt.body.host === "192.0.2.77" && angelegt.body.hostkey_bestaetigen === true, JSON.stringify(angelegt));
  const s1 = await text();
  pruefe("der EINE Befehl für die Maschine, mit Kopier-Knopf",
    s1.includes("authorized_keys") && s1.includes("der einzige Handgriff dort") && !!(await page.$("[data-verbindung] [data-kopierbar] button")), s1);
  pruefe("der lange Befehl sprengt die Breite nicht", await passt());
  pruefe("Fortschritt: Schritt 1 von 7 mit Haken", s1.includes("Schritt 1 von 7") && (await haken()).startsWith("verbindung:1 hostkey:0"), await haken());

  console.log("Schritt 2 — Host-Key:");
  await weiter();
  await bis(() => document.querySelector("[data-hostkey=neu]"));
  const s2 = await text();
  pruefe("Fingerabdruck zum Vergleichen, mit dem Befehl für den Rechner",
    s2.includes("SHA256:Pr7uefStandFingerAbdruck") && s2.includes("ssh-keygen -lf") && s2.includes("Stimmt überein — merken"), s2);
  pruefe("vor der Bestätigung ist nichts gemerkt", (await aufrufe("/hostkey")).length === 0);
  await knopf("Stimmt überein");
  await bis(() => document.querySelector("[data-hostkey=bestaetigt]"));
  const hk = (await aufrufe("/hostkey"))[0];
  pruefe("bestätigt wird genau der angezeigte Fingerabdruck",
    hk.body.fingerabdruck === "SHA256:Pr7uefStandFingerAbdruck0123456789abcdefghijk" && hk.body.ersetzen === false, JSON.stringify(hk));
  pruefe("Haken am Schritt", (await haken()).includes("hostkey:1"));

  console.log("Schritt 3 — Prüfungen:");
  await weiter();
  await bis(() => document.querySelectorAll("[data-pruefungen] [data-hinweis]").length === 2);
  const s3 = await text();
  pruefe("läuft von selbst; was fehlt, steht im Klartext mit Befehl",
    s3.includes("python3 3.12.3") && s3.includes("Claude Code 2.1.337") && s3.includes("nicht angemeldet")
      && s3.includes("claude auth login") && s3.includes("sudo apt install -y tmux"), s3);
  pruefe("Schritt offen: Knopf heißt „Überspringen“", (await page.$eval("[data-weiter]", (b) => b.innerText)).includes("Überspringen"));
  await knopf("erneut prüfen");
  await bis(() => document.querySelectorAll("[data-pruefungen] [data-hinweis]").length === 0 && document.querySelector("[data-pruefungen]").innerText.includes("angemeldet (max)"));
  pruefe("nach dem Nachbessern: alles grün, Haken", (await haken()).includes("pruefungen:1")
    && (await page.$$eval("[data-pruefungen] [data-zeile]", (zs) => zs.every((z) => z.dataset.zeile === "ok"))));

  console.log("Schritt 4 — MCP-Kanal:");
  await weiter();
  await bis(() => document.querySelector("[data-mcp]"));
  pruefe("geändert wird erst auf Knopfdruck", (await aufrufe("/mcp")).length === 0);
  await knopf("Einrichten");
  await bis(() => document.querySelector("[data-mcp]").innerText.includes("Tunnel steht noch nicht"));
  const s4 = await text();
  pruefe("eingetragen, Skills abgelegt — Tunnel braucht noch, mit Erklärung und Ausweg",
    s4.includes("in Claude Code eingetragen") && s4.includes("Skills abgelegt: dateiaustausch, inbox-wache")
      && s4.includes("entsteht gerade") && !!(await page.$("[data-port] input")), s4);
  await knopf("erneut prüfen / reparieren");
  await bis(() => document.querySelector("[data-mcp]").innerText.includes("Tunnel steht") && !document.querySelector("[data-mcp]").innerText.includes("noch nicht"));
  const s4b = await text();
  pruefe("zweiter Lauf: stand schon so, Kanal und Tunnel grün",
    s4b.includes("stand schon so") && s4b.includes("Skills sind aktuell") && s4b.includes("Kanal im Dashboard bereit (:9103)") && (await haken()).includes("mcp:1"), s4b);

  console.log("Schritt 5 — Konten (F14):");
  await weiter();
  await bis(() => document.querySelector("[data-konto-stand=konto2]"));
  const k1 = await text("[data-konto-stand=konto2]");
  pruefe("Konto 2 mit Verzeichnis, noch nicht eingerichtet, Knopf statt Anmelden",
    k1.includes("Konto 2") && k1.includes("~/.claude-zweit") && k1.includes("✗ Ordner")
      && !!(await page.$("[data-konto-einrichten=konto2]")) && !(await page.$("[data-konto-anmelden=konto2]")), k1);
  pruefe("beim Ansehen wird nichts eingerichtet", (await aufrufe("/konten/konto2")).length === 0);
  await page.click("[data-konto-einrichten=konto2]");
  await bis(() => document.querySelector("[data-konto-anmelden=konto2]"));
  const k2 = await text("[data-konto-stand=konto2]");
  pruefe("eingerichtet: Ordner, Links, MCP grün; Eigenes gemeldet; Anmelden offen",
    k2.includes("✓ Ordner") && k2.includes("✓ Dashboard-MCP") && k2.includes("schon etwas Eigenes") && k2.includes("skills")
      && k2.includes("neu verlinkt: projects") && !(await page.$("[data-konto-einrichten=konto2]")), k2);
  pruefe("ohne Anmeldung kein Haken", (await haken()).includes("konten:0"));
  await page.evaluate(() => {
    window.__terminal = null;
    window.addEventListener("terminal:oeffnen", (e) => (window.__terminal = e.detail), { once: true });
  });
  await page.click("[data-konto-anmelden=konto2]");
  const term = await page.evaluate(() => window.__terminal);
  pruefe("„im Terminal anmelden“ öffnet das Anmelde-Terminal k:konto2",
    term && term.name === "devbox" && term.sid === "k:konto2", JSON.stringify(term));
  await page.evaluate(() => { window.__pruefstand_konto2_angemeldet = true; });
  await knopf("prüfen", "[data-einrichtung-konten]");
  await bis(() => document.querySelector("[data-konto-stand=konto2]").innerText.includes("angemeldet (pro)"));
  pruefe("nach der Anmeldung: bereit, Haken", (await text("[data-konto-stand=konto2]")).includes("bereit") && (await haken()).includes("konten:1"));
  pruefe("passt aufs Handy", await passt());

  console.log("Schritt 6 — Extras:");
  await weiter();
  await bis(() => document.querySelector("[data-extra=subagenten]"));
  await knopf("installieren", "[data-extra=wache]");
  await bis(() => document.querySelector("[data-extra-ergebnis=wache]"));
  const wache = await text("[data-extra=wache]");
  pruefe("Inbox-Wache: abgelegt, mit dem Satz zum Starten",
    wache.includes("abgelegt unter ~/.agent-dashboard/inbox_wache.py") && wache.includes("Starte die Inbox-Wache"), wache);
  await knopf("einrichten", "[data-extra=meldung]");
  await bis(() => document.querySelector("[data-extra-ergebnis=meldung]"));
  pruefe("Verbrauchsmeldung eingetragen", (await text("[data-extra=meldung]")).includes("eingetragen in ~/.claude/settings.json"));
  await page.click("[data-extra=subagenten] [data-modus=bibliothek]");
  await bis(() => document.querySelector("[data-extra-ergebnis=subagenten]"));
  const sub = await aufrufe("/api/agents/devbox/");
  pruefe("Subagenten-Regel: gespeichert UND auf die Maschine geschrieben",
    sub.some((a) => a.url.endsWith("/einstellungen") && a.body.setzen.subagenten === "bibliothek") && sub.some((a) => a.url.endsWith("/profil/schreiben")), JSON.stringify(sub));
  await knopf("einschalten", "[data-extra=austausch]");
  await bis(() => document.querySelector("[data-extra=austausch]").innerText.includes("/home/dev/austausch"));
  pruefe("Austausch-Ordner eingeschaltet", (await aufrufe("/api/austausch/devbox"))[0].body.ordner === "austausch");
  await page.click("[data-extra=container] input[type=checkbox]");
  await bis(() => document.querySelector("[data-extra=container] input").checked);
  pruefe("Container-Fenster (Docker) eingeschaltet", (await aufrufe("/api/container/devbox"))[0].body.docker === true);
  pruefe("am Handy passt alles in die Breite", await passt());

  console.log("Schritt 6 — Probe:");
  await weiter();
  await bis(() => document.querySelector("[data-probe]"));
  await knopf("Testnachricht schicken");
  await bis(() => document.querySelector("[data-probe=wartet]"));
  const s6 = await text();
  pruefe("wartet: der Satz für die Sitzung und der Hinweis, dass niemand liest",
    s6.includes("Rufe inbox auf und beantworte die Probe") && s6.includes("liest gerade niemand"), s6);
  // der Assistent fragt alle 4 s nach; das Doppel antwortet beim zweiten Mal
  await page.waitForFunction(() => document.querySelector("[data-fertig]"), { timeout: 15000 });
  pruefe("Antwort kommt von selbst an: „Testnachricht beantwortet“", (await text()).includes("Testnachricht beantwortet — die Maschine ist eingerichtet"));
  pruefe("alle sieben Schritte haben ihren Haken",
    (await haken()) === "verbindung:1 hostkey:1 pruefungen:1 mcp:1 konten:1 extras:1 probe:1", await haken());
  await page.click("[data-fertig-knopf]");
  await bis(() => !document.querySelector("[data-einrichtung]") && document.body.innerText.includes("dev@192.0.2.77:22"));
  pruefe("„Fertig“ führt zurück in die Liste — die neue Maschine steht drin", true);

  console.log("Bestehende Maschine prüfen / reparieren:");
  const vorher = (await aufrufe()).length;
  await page.click("[data-einrichten=werkstatt]");
  await bis(() => document.querySelector("[data-einrichtung=werkstatt] [data-verbindung]"));
  const b1 = await text();
  pruefe("Titel und Stand der Verbindung", (await page.$eval("h2", (h) => h.innerText)).includes("prüfen / reparieren: werkstatt")
    && b1.includes("dev@192.0.2.10:22") && b1.includes("in agents.yaml gepflegt"), b1);
  await page.click("[data-schritt=hostkey]");
  await bis(() => document.querySelector("[data-hostkey=bestaetigt]"));
  await page.click("[data-schritt=mcp]");
  await bis(() => document.querySelector("[data-mcp]"));
  await page.click("[data-schritt=extras]");
  await bis(() => document.querySelector("[data-extra=subagenten]"));
  await page.click("[data-schritt=probe]");
  await bis(() => document.querySelector("[data-probe]"));
  const danach = (await aufrufe()).slice(vorher);
  pruefe("Schritte einzeln anspringbar; bloßes Ansehen ändert nichts",
    danach.length === 0 || danach.every((a) => a.url.endsWith("/pruefungen")), JSON.stringify(danach));
  await page.click("[data-schritt=pruefungen]");
  await bis(() => document.querySelector("[data-pruefungen]").innerText.includes("angemeldet (max)"));
  pruefe("Prüfungen laufen beim Betreten frisch (nur lesend)", (await aufrufe("/einrichtung/werkstatt/pruefungen")).length === 1);
  await page.$eval("h2 + button", (b) => b.click());
  await bis(() => !document.querySelector("[data-einrichtung]"));

  console.log("Geänderter Host-Key:");
  await page.click("[data-einrichten=umgezogen]");
  await bis(() => document.querySelector("[data-einrichtung=umgezogen] [data-verbindung]"));
  await page.click("[data-schritt=hostkey]");
  await bis(() => document.querySelector("[data-hostkey=geaendert]"));
  const g = await text();
  pruefe("Warnung nennt den gemerkten Schlüssel", g.includes("ANDERER Schlüssel (SHA256:AlterSchluessel") && g.includes("neu aufgesetzt — ersetzen"), g);
  await knopf("Rechner wurde neu aufgesetzt");
  await bis(() => [...document.querySelectorAll("button")].some((b) => b.textContent.trim() === "Ersetzen"));
  pruefe("ersetzt wird erst nach einer Rückfrage", (await aufrufe("/einrichtung/umgezogen/hostkey")).length === 0);
  await page.$$eval("button", (bs) => bs.find((b) => b.textContent.trim() === "Ersetzen").click());
  await bis(() => document.querySelector("[data-hostkey=bestaetigt]"));
  pruefe("…dann ausdrücklich mit „ersetzen“", (await aufrufe("/einrichtung/umgezogen/hostkey"))[0].body.ersetzen === true);
  await page.$eval("h2 + button", (b) => b.click());
  await bis(() => !document.querySelector("[data-einrichtung]"));

  console.log("Token-Maschine (Windows, hinter NAT):");
  await page.click("[data-neue-maschine]");
  await page.waitForSelector("[data-einrichtung]");
  await page.click("[data-art-wahl=token]");
  await bis(() => !document.querySelector("input[name=host]"));
  await page.type("input[name=name]", "notebook7");
  await knopf("Anlegen");
  await bis(() => document.querySelector("[data-token]"));
  const tk = await text();
  pruefe("Token + fertiger Befehl für Claude Code, Hinweis „nur jetzt“",
    tk.includes("claude mcp add --scope user --transport http dashboard https://dash.example/mcp/notebook7")
      && tk.includes("tok-NurJetztSichtbar") && tk.includes("nur jetzt angezeigt"), tk);
  pruefe("kurzer Weg: zwei Schritte (Verbindung, Probe)", (await haken()) === "verbindung:1 probe:0" && tk.includes("Schritt 1 von 2"), await haken());
  pruefe("der lange Befehl sprengt die Breite nicht", await passt());
  await weiter();
  await bis(() => document.querySelector("[data-probe]"));
  await page.$eval("h2 + button", (b) => b.click());
  await bis(() => !document.querySelector("[data-einrichtung]"));
  // später: die Anleitung ohne den Token
  await page.click("[data-einrichten=laptop]");
  await bis(() => document.querySelector("[data-einrichtung=laptop] [data-token]"));
  const sp = await text();
  pruefe("später zeigt der Assistent die Adresse, aber nie wieder den Token",
    sp.includes("<Token dieser Maschine>") && !sp.includes("tok-NurJetztSichtbar") && sp.includes("nicht erneut ansehen"), sp);
  await page.$eval("h2 + button", (b) => b.click());

  console.log("PC:");
  await page.setViewport({ width: 1280, height: 800 });
  await page.click("[data-einrichten=werkstatt]");
  await bis(() => document.querySelector("[data-einrichtung=werkstatt] [data-verbindung]"));
  const chips = await page.$$eval("[data-fortschritt] [data-schritt]", (bs) => bs.map((b) => b.innerText.replace(/\s+/g, " ").trim()));
  pruefe("am PC stehen die Namen der Schritte im Fortschritt", chips.join("|").includes("Host-Key") && chips.join("|").includes("MCP-Kanal"), chips.join("|"));

  pruefe("keine Fehler in der Konsole", fehlerImLog.length === 0, fehlerImLog.join(" | "));
  await browser.close();
  console.log(fehler ? `\n${fehler} Prüfung(en) fehlgeschlagen` : "\nalles grün");
  process.exit(fehler ? 1 : 0);
})();
