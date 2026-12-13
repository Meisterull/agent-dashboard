// Deutsch → Englisch. Teil des Wörterbuchs, zusammengelegt in ../sprache.js.
// Kern: App.jsx, Settings.jsx, Gemeinsames.
export default {
  "Tagesbericht per Push": "Daily report by push",
  "Einmal am Tag je Agent: erledigt, Kosten, offene Rückfragen und Freigaben, liegende Tasks, anstehende Deploys. Die Seite (📋 im Agenten-Panel) gibt es auch ohne Push.":
    "Once a day per agent: done, cost, open questions and approvals, waiting tasks, pending deploys. The page (📋 in the agents panel) exists without the push as well.",
  "um": "at",
  "nur wöchentlich (am letzten gewählten Wochentag)": "weekly only (on the last selected weekday)",
  "nur senden, wenn etwas passiert ist": "send only if something happened",
  "Pause bis (Urlaub)": "Pause until (holiday)",
  "pausiert": "paused",
  "Mo": "Mon", "Di": "Tue", "Mi": "Wed", "Do": "Thu", "Fr": "Fri", "Sa": "Sat", "So": "Sun",
  "Hinweis, wenn Tasks liegen bleiben": "Notify when tasks stay untouched",
  "Automatik aus und ein Task wartet zu lange — oder er ist beansprucht, aber still: ein gebündelter Push je Agent, mit „Per Automatik abarbeiten“ und „24 h Ruhe“.":
    "Automation off and a task waits too long — or it is claimed but silent: one bundled push per agent, with “work through with automation” and “24 h quiet”.",
  "unberührt seit (min)": "untouched for (min)",
  "beansprucht, aber still seit (min)": "claimed but silent for (min)",
  "nur zwischen": "only between",
  "und": "and",
  "nie für diese Agenten (durch Komma getrennt)": "never for these agents (comma separated)",
  // Panels / Tabs (App.jsx)
  "Chat": "Chat",
  "Terminal": "Terminal",
  "Agenten": "Agents",
  "Dateien": "Files",
  "lädt…": "loading…",
  "Editor lädt…": "Editor loading…",

  // Settings.jsx
  "Einstellungen": "Settings",
  "Einstellungen konnten nicht geladen werden: {0}": "Could not load settings: {0}",
  "Speichern fehlgeschlagen: {0}": "Saving failed: {0}",
  "Orchestrator-Modell": "Orchestrator model",
  "Standard aus .env": "Default from .env",
  "leer = Standard aus .env": "empty = default from .env",
  "Provider:": "Provider:",
  "unbekannt": "unknown",
  "— kommt aus": "— comes from",
  "und ist hier bewusst nicht umschaltbar. Wirkt sofort auf neue Chat-Runden.":
    "and is intentionally not switchable here. Takes effect immediately on new chat turns.",
  "Der Provider liefert keine Modell-Liste — Name von Hand eintragen.":
    "The provider returns no model list — enter the name manually.",
  "Sprache": "Language",
  "Benachrichtigungen": "Notifications",
  "Web-Push auf diesem Gerät: Rückfragen an dich und fertige Tasks melden sich auch, wenn die App im Hintergrund schläft.":
    "Web push on this device: questions for you and finished tasks will announce themselves even while the app sleeps in the background.",
  "prüft…": "checking…",
  "Dieser Browser unterstützt kein Web-Push (oder der Service Worker ist noch nicht registriert — Seite neu laden).":
    "This browser does not support web push (or the service worker is not registered yet — reload the page).",
  "Server kann keine VAPID-Schlüssel erzeugen — Backend-Log prüfen.":
    "Server cannot create VAPID keys — check the backend log.",
  "Benachrichtigungen sind im Browser blockiert — in den Website-Einstellungen wieder erlauben.":
    "Notifications are blocked in the browser — re-allow them in the site settings.",
  "Deaktivieren": "Disable",
  "Auf diesem Gerät aktivieren": "Enable on this device",
  "Testbenachrichtigung an alle registrierten Geräte":
    "Test notification to all registered devices",
  "Test senden": "Send test",
  "{0} Gerät(e) registriert": "{0} device(s) registered",
  "Versand erst nach dem nächsten Image-Rebuild (pywebpush fehlt noch im Container).":
    "Sending starts after the next image rebuild (pywebpush is still missing in the container).",
  "Externe Fenster": "External windows",
  "Zusätzliche Fenster im Workspace, z. B. noVNC. Adresse als":
    "Additional windows in the workspace, e.g. noVNC. Address as",
  "(LAN, läuft über das Dashboard — auch WebSocket) oder volle https://-URL.":
    "(LAN, proxied through the dashboard — WebSocket too) or a full https:// URL.",
  "Name": "Name",
  "Fenster entfernen": "Remove window",
  "+ Fenster hinzufügen": "+ Add window",
  "API-Keys und Tokens werden hier nicht verwaltet — sie bleiben in":
    "API keys and tokens are not managed here — they stay in",
  "/Docker-Secrets.": "/Docker secrets.",
  "Speichern": "Save",
  "gespeichert": "saved",

  // Verbrauchszähler (St.3)
  "Verbrauchsschwelle (5-h-Fenster)": "Usage threshold (5-hour window)",
  "Tokens je Agent im rollierenden 5-Stunden-Fenster; 0 = aus. Darüber färbt sich der Zähler und der Planer pausiert geplante Tasks dieses Agenten.":
    "Tokens per agent in the rolling 5-hour window; 0 = off. Above it the meter turns red and the scheduler pauses that agent's planned tasks.",

  // Fehlergrenze.jsx (Review-Fix Welle B)
  "Dieses Panel ist abgestürzt.": "This panel crashed.",
  "Panel neu laden": "Reload panel",
  "Neue Fassung des Dashboards verfügbar — Terminal-Sessions bleiben erhalten.":
    "A new version of the dashboard is available — terminal sessions are kept.",
  "Neu laden": "Reload",
  // Bildschirm wachhalten (wachhalten.js)
  "Bildschirm darf ausgehen — tippen zum Wachhalten": "Screen may turn off — tap to keep it awake",
  "Wachhalten vom Browser abgelehnt ({0}) — z. B. im Energiesparmodus":
    "Keep-awake refused by the browser ({0}) — e.g. in battery saver mode",
  "Bildschirm bleibt an, solange das Dashboard offen ist — tippen zum Ausschalten":
    "Screen stays on while the dashboard is open — tap to turn off",
  "Bildschirm": "Screen",
  "Bildschirm wachhalten, solange das Dashboard offen ist": "Keep the screen awake while the dashboard is open",
  "Der Browser hat das Wachhalten abgelehnt ({0}) — oft im Energiesparmodus. Neuer Versuch beim nächsten Tippen.":
    "The browser refused to keep the screen awake ({0}) — often in battery saver mode. Retrying on the next tap.",
  "Wirkt sofort und nur auf diesem Gerät. Im Hintergrund oder in einem anderen Tab gibt der Browser den Bildschirm wieder frei.":
    "Takes effect immediately, on this device only. In the background or another tab the browser releases the screen again.",
  "Dieser Browser kann den Bildschirm nicht wachhalten (Screen Wake Lock fehlt oder keine https-Verbindung).":
    "This browser cannot keep the screen awake (no Screen Wake Lock or no https connection).",
};
