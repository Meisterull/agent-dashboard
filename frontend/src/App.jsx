import { lsGet, lsSet } from "./speicher";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import TopBar from "./components/TopBar";
import TeilenDialog from "./components/TeilenDialog";
import Sammelstelle from "./components/Sammelstelle";
import Wissen from "./components/Wissen";
import QuestionsBanner from "./components/QuestionsBanner";
import FreigabenBanner from "./components/FreigabenBanner";
import ErinnerungenBanner from "./components/MeineErinnerungen";
import NeueFassung from "./components/NeueFassung";
import Chat from "./components/Chat";
import FilesPanel from "./components/FilesPanel";
import AgentsPanel from "./components/AgentsPanel";
import TerminalPanel, { TerminalVorrat, useTerminalFenster } from "./components/TerminalPanel";
import { panelId } from "./terminalFenster";
import {
  LS_VERSTECKT,
  ersatzTab,
  sichtbareIds,
  umschalten,
  versteckteLesen,
  versteckteText,
} from "./fensterSichtbar";
import Workspace from "./components/Workspace";
import ExternalFrame from "./components/ExternalFrame";
import ContainerPanel from "./components/ContainerPanel";
import Settings from "./components/Settings";
import Login from "./components/Login";
import GastAnsicht from "./components/GastAnsicht";
import { DialogHost } from "./components/Dialog";
import Fehlergrenze from "./components/Fehlergrenze";
import { starteLiveEvents } from "./live";
import { starteWachhalten } from "./wachhalten";
import { authCheck, getContainerSchalter, getSettings, logout } from "./api";
import { t, sprachAngleichen } from "./sprache";

// CodeMirror (+ language-data) ist der mit Abstand größte Brocken und wird
// nur beim Öffnen einer Datei gebraucht → aus dem Hauptbundle heraushalten.
const EditorModal = lazy(() => import("./components/EditorModal"));

// Dashboard-Layout: auf dem Desktop (md+) sind die vier Panels frei
// verschieb- und größenveränderbare Fenster (Workspace.jsx); Standard-
// Anordnung entspricht dem alten festen Raster aus PROJECT.md. Alternativ
// gibt es dort einen Tab-Modus (Umschalter in der TopBar, persistiert):
// ein Panel vollflächig, Wechsel über die Tab-Leiste — z. B. Chat ↔ VNC.
//
// Mobil (< md) gibt es immer die Tab-Leiste unten, die genau ein Panel
// vollflächig zeigt. In beiden Modi bleiben alle Panels gemountet (nur per
// CSS versteckt), damit Chat-Zustand und SSH-Sessions Wechsel überleben.

const TABS = [
  ["chat", t("Chat")],
  ["terminal", t("Terminal")],
  ["agenten", t("Agenten")],
  ["dateien", t("Dateien")],
];

function projektAusUrl(params) {
  const name = params.get("verbindung");
  const projekt = params.get("projekt");
  if (name && projekt)
    window.dispatchEvent(
      new CustomEvent("terminal:oeffnen", { detail: { name, sid: `p:${projekt}` } }),
    );
}

export default function App() {
  const [sessionId, setSessionId] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [showSettings, setShowSettings] = useState(false);
  const [openFile, setOpenFile] = useState(null);
  // Startpanel: `?tab=` erlaubt Sprünge von außen — Manifest-Shortcuts beim
  // Langdruck aufs App-Icon (Issue #31) und Push-Benachrichtigungen.
  const [tab, setTab] = useState(() => {
    const gewuenscht = new URLSearchParams(window.location.search).get("tab");
    // ext:-Tabs sind erst nach dem Settings-Load bekannt — vorläufig
    // annehmen (Review N: ?tab=ext:… fiel sonst still auf den Chat);
    // existiert das Fenster nicht, räumt der Settings-Effect unten auf.
    if (gewuenscht?.startsWith("ext:")) return gewuenscht;
    return TABS.some(([id]) => id === gewuenscht) ? gewuenscht : "chat";
  });
  // null = prüft noch, false = Login, "admin" | "gast" (app/benutzer.py).
  // `authed` bleibt der Schalter für alles Admin-Seitige (Settings, SSE,
  // Wachhalten …) — ein Gast bekommt davon nichts, nur GastAnsicht.
  const [rolle, setRolle] = useState(null);
  const authed = rolle === null ? null : rolle === "admin";
  const setAuthed = (an) => setRolle(an ? "admin" : false);
  const pruefeAnmeldung = () =>
    authCheck()
      .then((d) => setRolle(d.authed ? d.rolle || "admin" : false))
      .catch(() => setRolle("admin")); // API nicht erreichbar → Panels zeigen Fehler
  // Externe Fenster (z. B. noVNC) aus den Settings; Settings-Dialog feuert
  // nach dem Speichern "settings:changed".
  const [extWindows, setExtWindows] = useState([]);
  useEffect(() => {
    if (!authed) return;
    const load = () =>
      getSettings()
        .then((s) => {
          // Gerätesprache an das globale Setting angleichen (lädt bei
          // Abweichung einmal neu — Details in sprache.js).
          sprachAngleichen(s.language);
          // Doppelte Namen aussieben (Review N): die Panel-Id ist ext:<name> —
          // zwei gleiche Namen kollidierten als React-Keys und im Layout.
          const roh = (s.external_windows || []).filter((w) => w?.name && w?.url);
          const gesehen = new Set();
          const bereinigt = roh.filter(
            (w) => !gesehen.has(w.name) && gesehen.add(w.name),
          );
          setExtWindows(bereinigt);
          setTab((t) =>
            t.startsWith("ext:") &&
            !bereinigt.some((w) => `ext:${w.name}` === t)
              ? "chat"
              : t,
          );
        })
        .catch(() => {});
    load();
    window.addEventListener("settings:changed", load);
    return () => window.removeEventListener("settings:changed", load);
  }, [authed]);

  // Container-Fenster (Issue #49): gibt es nur, wenn bei mindestens einem
  // Rechner Docker oder Proxmox angehakt ist (Verbindungen-Dialog).
  const [containerAn, setContainerAn] = useState(false);
  useEffect(() => {
    if (!authed) return;
    const load = () =>
      getContainerSchalter()
        .then((d) =>
          setContainerAn(Object.values(d.schalter || {}).some((x) => x.docker || x.proxmox)),
        )
        .catch(() => setContainerAn(false));
    load();
    window.addEventListener("container:changed", load);
    window.addEventListener("connections:changed", load);
    return () => {
      window.removeEventListener("container:changed", load);
      window.removeEventListener("connections:changed", load);
    };
  }, [authed]);

  // Login-Gate: initiale Prüfung + globales 401-Event aus api.js
  useEffect(() => {
    pruefeAnmeldung();
    const onRequired = () => setRolle(false);
    window.addEventListener("auth:required", onRequired);
    return () => window.removeEventListener("auth:required", onRequired);
  }, []);

  // Live-Events (F4): ein SSE-Strom für die ganze App — erst nach dem Login,
  // vorher antwortet /api/events nur 401 und EventSource retryt ins Leere.
  useEffect(() => {
    if (!authed) return;
    return starteLiveEvents();
  }, [authed]);

  // Bildschirm wachhalten (wachhalten.js) — erst nach dem Login, die
  // Anmeldeseite soll den Bildschirm nicht anlassen.
  useEffect(() => {
    if (!authed) return;
    return starteWachhalten();
  }, [authed]);

  // Hell/Dunkel: gespeicherte Wahl, sonst System-Einstellung
  const [theme, setTheme] = useState(
    () =>
      lsGet("theme") ||
      (window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light"),
  );
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    lsSet("theme", theme);
  }, [theme]);

  // Desktop-Ansicht: freie Fenster oder ein Panel vollflächig mit Tabs
  const [viewMode, setViewMode] = useState(
    () => lsGet("workspace-view-mode") || "windows",
  );
  useEffect(() => {
    lsSet("workspace-view-mode", viewMode);
    // xterm neu fitten, sobald der Moduswechsel gerendert ist
    setTimeout(() => window.dispatchEvent(new Event("resize")), 50);
  }, [viewMode]);

  // Terminal-Fenster: 1 gibt es immer, weitere legt ◫ im Terminal-Panel an
  // (TerminalPanel.jsx / terminalFenster.js).
  const termFenster = useTerminalFenster();
  useEffect(() => {
    // Das geschlossene Fenster war der sichtbare Tab → zurück aufs erste.
    setTab((t) =>
      /^terminal:\d+$/.test(t) && !termFenster.some((n) => panelId(n) === t) ? "terminal" : t,
    );
  }, [termFenster]);
  const termTabs = termFenster.slice(1).map((n) => [panelId(n), t("Terminal {0}", n)]);

  // Fenster ein-/ausblenden (Issue #50): pro Gerät im localStorage. Die
  // Panels bleiben gemountet; Workspace und Tab-Leiste übergehen sie nur.
  const [versteckt, setVersteckt] = useState(() => versteckteLesen(lsGet(LS_VERSTECKT)));
  useEffect(() => {
    lsSet(LS_VERSTECKT, versteckteText(versteckt));
  }, [versteckt]);
  const alleTabs = [
    ...TABS,
    ...termTabs,
    ...(containerAn ? [["container", t("Container")]] : []),
    ...extWindows.map((w) => [`ext:${w.name}`, w.name]),
  ];
  const alleIds = alleTabs.map(([id]) => id);
  const sichtbar = sichtbareIds(alleIds, versteckt);
  const sichtbarKey = sichtbar.join("|");
  const fensterUmschalten = (id) => setVersteckt((v) => umschalten(v, id, alleIds));
  // Der offene Tab wurde ausgeblendet → auf einen sichtbaren wechseln.
  // Ext-Tabs aus ?tab= sind vor dem Settings-Load noch unbekannt: abwarten.
  useEffect(() => {
    setTab((t) => (t.startsWith("ext:") && !alleIds.includes(t) ? t : ersatzTab(t, sichtbar)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sichtbarKey]);

  const bump = () => setRefreshKey((k) => k + 1);

  // Abmelden: Cookie serverseitig löschen und zurück zum Login. Scheitert der
  // Request (Netz weg), gehen wir trotzdem zum Login — das Cookie ist dann
  // höchstens noch serverseitig gültig.
  const abmelden = () =>
    logout()
      .catch(() => {})
      .finally(() => setAuthed(false));

  // Aufmerksamkeit pro Panel: Fenster-Titel/Tab blinkt rot, bis der Nutzer
  // hineinklickt bzw. den Tab wählt. Quellen: Chat-Antwort fertig,
  // Task-Statuswechsel (AgentsPanel) und neue Rückfragen (QuestionsBanner).
  // Nur in der Tab-Ansicht (mobil oder Tab-Modus) verdeckt ein Panel die
  // anderen — dort weiß man vom aktiven Tab schon alles, dort darf er also
  // nicht blinken. Im Fenster-Modus am Desktop sind alle Panels sichtbar;
  // "aktiv" gibt es nicht, jedes Fenster darf sich melden.
  const [isDesktop, setIsDesktop] = useState(
    () => window.matchMedia("(min-width: 768px)").matches,
  );
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 768px)");
    const on = (e) => setIsDesktop(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  const sichtbarRef = useRef(null); // id des allein sichtbaren Panels (sonst null)
  sichtbarRef.current = isDesktop && viewMode === "windows" ? null : tab;
  // Das Agenten-Panel pollt am teuersten (getTasks je Agent) — verdeckt darf
  // es seltener laden (AgentsPanel streckt dann seinen Takt).
  const agentenSichtbar =
    !versteckt.has("agenten") && ((isDesktop && viewMode === "windows") || tab === "agenten");

  const [attention, setAttention] = useState({});
  const flag = useCallback((id) => {
    if (sichtbarRef.current === id) return; // Panel liegt gerade offen vor dem Nutzer
    setAttention((a) => (a[id] ? a : { ...a, [id]: true }));
  }, []);
  const clearAttention = useCallback(
    (id) =>
      setAttention((a) => {
        if (!a[id]) return a;
        const next = { ...a };
        delete next[id];
        return next;
      }),
    [],
  );

  // Nach dem Umschalten einmal "resize" feuern, damit xterm das Terminal
  // neu fittet, sobald es wieder sichtbar ist (Listener in Terminal.jsx).
  // Der Service Worker meldet, wohin geklickt wurde (Issue #30) — sonst holt
  // ein Tipp auf die Benachrichtigung die App nur nach vorn und lässt sie auf
  // dem zuletzt benutzten Tab stehen.
  // Push „Task in der Sitzung" (Issue #67): ?verbindung=…&projekt=… öffnet
  // das Projekt-Terminal — beim Kaltstart kurz verzögert, bis das
  // Terminal-Panel seinen Listener hat.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("projekt")) setTimeout(() => projektAusUrl(params), 800);
  }, []);

  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    const onNachricht = (e) => {
      if (e.data?.typ !== "navigiere" || !e.data.url) return;
      const params = new URL(e.data.url, window.location.origin).searchParams;
      const ziel = params.get("tab");
      if (TABS.some(([id]) => id === ziel)) switchTabRef.current(ziel);
      // „zeige" öffnet in der laufenden App einen Dialog (Tagesbericht, #63)
      if (params.get("zeige"))
        window.dispatchEvent(new CustomEvent("dashboard:zeige", { detail: params.get("zeige") }));
      projektAusUrl(params);
    };
    navigator.serviceWorker.addEventListener("message", onNachricht);
    return () =>
      navigator.serviceWorker.removeEventListener("message", onNachricht);
  }, []);

  const [mehrUnten, setMehrUnten] = useState(false);
  useEffect(() => {
    if (!mehrUnten) return undefined;
    const weg = (e) => !e.target.closest?.("[data-unten-mehr],[data-unten-mehr-liste]") && setMehrUnten(false);
    document.addEventListener("pointerdown", weg, true);
    return () => document.removeEventListener("pointerdown", weg, true);
  }, [mehrUnten]);
  const switchTab = (t) => {
    // Sprung von außen (Push) auf ein ausgeblendetes Fenster: wieder zeigen,
    // sonst landete der Tipp auf der Benachrichtigung im Leeren.
    if (versteckt.has(t)) setVersteckt((v) => umschalten(v, t, alleIds));
    setTab(t);
    clearAttention(t);
    setTimeout(() => window.dispatchEvent(new Event("resize")), 50);
  };
  const switchTabRef = useRef(switchTab);
  switchTabRef.current = switchTab;

  // Container-Shell geöffnet (ContainerPanel → "terminal:oeffnen"): in der
  // Tab-Ansicht zum Terminal wechseln, sonst sähe man den neuen Tab nicht.
  useEffect(() => {
    const on = () => switchTabRef.current("terminal");
    window.addEventListener("terminal:oeffnen", on);
    // ⏳-Abzeichen (27.12.2026): Projekt-Wähler im Terminal-Fenster
    window.addEventListener("projekte:waehler", on);
    return () => {
      window.removeEventListener("terminal:oeffnen", on);
      window.removeEventListener("projekte:waehler", on);
    };
  }, []);

  if (rolle === false) return <Login onSuccess={pruefeAnmeldung} />;
  if (rolle === "gast")
    return (
      <GastAnsicht
        onLogout={abmelden}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
      />
    );
  if (authed === null)
    return (
      <div className="flex h-[var(--app-h,100dvh)] items-center justify-center bg-slate-100 text-sm text-slate-400 dark:bg-slate-950 dark:text-slate-500">
        {t("lädt…")}
      </div>
    );

  return (
    <div className="flex h-[var(--app-h,100dvh)] flex-col bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <TeilenDialog />
      <Sammelstelle />
      <Wissen />
      <TopBar
        sessionId={sessionId}
        onOpenSettings={() => setShowSettings(true)}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        viewMode={viewMode}
        onToggleViewMode={() =>
          setViewMode((m) => (m === "windows" ? "tabs" : "windows"))
        }
        onLogout={abmelden}
        fenster={alleTabs.map(([id, title]) => ({ id, title }))}
        versteckt={versteckt}
        onFensterUmschalten={fensterUmschalten}
      />
      <NeueFassung />
      <QuestionsBanner
        refreshKey={refreshKey}
        onAnswered={bump}
        onNew={() => flag("agenten")}
      />

      <FreigabenBanner onNew={() => flag("agenten")} />
      <ErinnerungenBanner onNew={() => flag("agenten")} />

      <TerminalVorrat fenster={termFenster}>
      <Workspace
        tab={tab}
        viewMode={viewMode}
        attention={attention}
        onFocusPanel={clearAttention}
        versteckt={versteckt}
        onVerstecktSetzen={setVersteckt}
        panels={[
          {
            id: "dateien",
            title: t("Dateien"),
            body: <FilesPanel refreshKey={refreshKey} onOpenFile={setOpenFile} />,
          },
          {
            id: "chat",
            title: t("Chat"),
            body: (
              <Chat
                sessionId={sessionId}
                setSessionId={setSessionId}
                onActivity={bump}
                onDone={() => flag("chat")}
              />
            ),
            bodyClass: "bg-slate-100 dark:bg-slate-950",
          },
          { id: "terminal", title: t("Terminal"), body: <TerminalPanel n={1} /> },
          ...termFenster.slice(1).map((n) => ({
            id: panelId(n),
            title: t("Terminal {0}", n),
            body: <TerminalPanel n={n} />,
          })),
          {
            id: "agenten",
            title: t("Agenten"),
            body: (
              <AgentsPanel
                refreshKey={refreshKey}
                sichtbar={agentenSichtbar}
                onAttention={() => flag("agenten")}
              />
            ),
          },
          ...(containerAn
            ? [{ id: "container", title: t("Container"), body: <ContainerPanel /> }]
            : []),
          ...extWindows.map((w) => ({
            id: `ext:${w.name}`,
            title: w.name,
            body: <ExternalFrame url={w.url} />,
          })),
          // Fehlergrenze je Panel (Review P1-4/P2): ein Render-Fehler in einem
          // Panel machte sonst das GANZE Dashboard weiß.
        ].map((p) => ({
          ...p,
          body: <Fehlergrenze titel={p.title}>{p.body}</Fehlergrenze>,
        }))}
      />
      </TerminalVorrat>

      {/* Tab-Leiste unten: mobil immer, am Desktop nur im Tab-Modus.
          pb-[env(…)] hält die Knöpfe aus der Gesten-Zone am unteren
          Geräterand (viewport-fit=cover zeichnet bis in die Rundungen). */}
      <nav
        className={`flex shrink-0 border-t bg-white pb-[env(safe-area-inset-bottom)] dark:border-slate-700 dark:bg-slate-900 ${
          viewMode === "windows" ? "md:hidden" : ""
        }`}
      >
        {(() => {
          // Aufgeräumt (27.12.2026): die vier Hauptfenster als Knöpfe, alles
          // andere (Container, externe Fenster, weitere Terminals) unter „⋯“.
          const knopf = (id, label, extra = "") => (
            <button
              key={id}
              onClick={() => switchTab(id)}
              title={label}
              data-unten={id}
              // Eine Zeile je Knopf (26.12.2026), lange Namen mit „…“
              className={`-mt-px min-w-0 flex-1 truncate whitespace-nowrap border-t-2 px-2 py-2.5 text-sm ${
                tab === id
                  ? "border-sky-500 font-semibold text-sky-600 dark:text-sky-400"
                  : "border-transparent text-slate-500 dark:text-slate-400"
              } ${attention[id] ? "attention-blink" : ""} ${extra}`}
            >
              {label}
            </button>
          );
          const zeigbar = alleTabs.filter(([id]) => sichtbar.includes(id));
          const haupt = zeigbar.filter(([id]) => TABS.some(([h]) => h === id));
          const rest = zeigbar.filter(([id]) => !TABS.some(([h]) => h === id));
          const restAktiv = rest.find(([id]) => id === tab);
          return (
            <>
              {haupt.map(([id, label]) => knopf(id, label))}
              {rest.length > 0 && (
                <span className="relative flex min-w-0 flex-1">
                  <button
                    onClick={() => setMehrUnten((m) => !m)}
                    data-unten-mehr
                    aria-expanded={mehrUnten}
                    className={`-mt-px min-w-0 flex-1 truncate whitespace-nowrap border-t-2 px-2 py-2.5 text-sm ${
                      restAktiv
                        ? "border-sky-500 font-semibold text-sky-600 dark:text-sky-400"
                        : "border-transparent text-slate-500 dark:text-slate-400"
                    } ${rest.some(([id]) => attention[id]) ? "attention-blink" : ""}`}
                  >
                    {restAktiv ? `⋯ ${restAktiv[1]}` : "⋯"}
                  </button>
                  {mehrUnten && (
                    <div
                      data-unten-mehr-liste
                      className="absolute bottom-full right-0 z-50 mb-1 w-56 rounded-lg border border-slate-200 bg-white p-1 shadow-xl dark:border-slate-700 dark:bg-slate-800"
                    >
                      {rest.map(([id, label]) => (
                        <button
                          key={id}
                          data-unten={id}
                          onClick={() => {
                            setMehrUnten(false);
                            switchTab(id);
                          }}
                          className={`block w-full truncate rounded px-3 py-2 text-left text-sm hover:bg-slate-100 dark:hover:bg-slate-700 ${
                            tab === id ? "font-semibold text-sky-600 dark:text-sky-400" : "text-slate-700 dark:text-slate-200"
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  )}
                </span>
              )}
            </>
          );
        })()}
      </nav>

      {showSettings && (
        <Settings
          onClose={() => setShowSettings(false)}
          fenster={alleTabs.map(([id, title]) => ({ id, title }))}
          versteckt={versteckt}
          onFensterUmschalten={fensterUmschalten}
        />
      )}
      {openFile && (
        <Suspense
          fallback={
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-white text-sm text-slate-400 dark:bg-slate-900 dark:text-slate-500">
              {t("Editor lädt…")}
            </div>
          }
        >
          <EditorModal
            source={openFile.source}
            path={openFile.path}
            line={openFile.line}
            onClose={() => setOpenFile(null)}
          />
        </Suspense>
      )}
      {/* zentrale confirm/prompt-Dialoge (Dialog.jsx) — als LETZTES Kind,
          damit sie über Settings/Editor (gleiches z-50) liegen */}
      <DialogHost />
    </div>
  );
}
