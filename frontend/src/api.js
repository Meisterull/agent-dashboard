import { t } from "./sprache";
// Zentrale fetch-Helfer. Relative /api-Pfade funktionieren in Dev (Vite-Proxy)
// und Produktion (nginx).

// Bei 401 global den Login-Screen auslösen (App.jsx hört auf das Event).
function notifyUnauthorized(res) {
  if (res.status === 401) window.dispatchEvent(new CustomEvent("auth:required"));
}

async function jget(url) {
  const res = await fetch(url);
  if (!res.ok) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const authCheck = () => jget("/api/auth/check");

// name: leer oder "admin" = Admin-Passwort aus .env, sonst ein Gast (app/benutzer.py)
export async function login(password, name = "") {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ password, name }),
  });
  if (!res.ok) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const logout = () => jsend("/api/auth/logout", "POST");
export const getIch = () => jget("/api/ich");
export const gastProjektNeu = (name) => jsend("/api/ich/projekte", "POST", { name });
export const gastProjektWeg = (name) =>
  jsend(`/api/ich/projekte/${encodeURIComponent(name)}`, "DELETE");

// Gast-Benutzer (nur Admin)
export const getBenutzer = () => jget("/api/benutzer");
export const benutzerNeu = (daten) => jsend("/api/benutzer", "POST", daten);
export const benutzerAendern = (name, daten) =>
  jsend(`/api/benutzer/${encodeURIComponent(name)}`, "PUT", daten);
export const benutzerLoeschen = (name) =>
  jsend(`/api/benutzer/${encodeURIComponent(name)}`, "DELETE");

export const getAgents = () => jget("/api/agents");
export const getTasks = (name) =>
  jget(`/api/agents/${encodeURIComponent(name)}/tasks`);
// Eine Antwort ungekürzt (Issue #41): die Liste trägt lange Texte nur noch
// angeschnitten, der volle Eintrag kommt beim Aufklappen.
// Ereignis-Log je Agent (Beobachtbarkeit): neueste zuerst, `vor` = „mehr
// laden" (Einträge älter als diese Zeit), `probleme` = nur warnung/fehler.
export const getEreignisse = (name, { limit = 50, vor, probleme, ohneRoutine } = {}) =>
  jget(
    `/api/agents/${encodeURIComponent(name)}/ereignisse?limit=${limit}` +
      (vor ? `&vor=${encodeURIComponent(vor)}` : "") +
      (probleme ? "&probleme=1" : "") +
      (ohneRoutine ? "&ohne_routine=1" : ""),
  );
// Monatsarchiv einer Mailbox + belegter Platz (Issue #60)
export const getAgentArchiv = (name, limit = 50) =>
  jget(`/api/agents/${encodeURIComponent(name)}/archiv?limit=${limit}`);
export const getInboxTask = (name, taskId) =>
  jget(
    `/api/agents/${encodeURIComponent(name)}/inbox-task/${encodeURIComponent(taskId)}`,
  );
export const getOutboxEintrag = (name, taskId) =>
  jget(
    `/api/agents/${encodeURIComponent(name)}/outbox/${encodeURIComponent(taskId)}`,
  );
export const closeTask = (agent, taskId, status = "done", result = "") =>
  jsend(
    `/api/tasks/${encodeURIComponent(agent)}/${encodeURIComponent(taskId)}/close`,
    "POST",
    { status, result },
  );
// Beanspruchten Task von Hand zurück in die Inbox reihen (Issue #69)
export const requeueTask = (agent, taskId) =>
  jsend(
    `/api/tasks/${encodeURIComponent(agent)}/${encodeURIComponent(taskId)}/requeue`,
    "POST",
  );
export const markInboxRead = (name) =>
  jsend(`/api/agents/${encodeURIComponent(name)}/inbox/read-all`, "POST");
// Eine einzelne Nachricht wegräumen (Issue #33) — "alles gelesen" quittiert
// sonst auch Eingänge, die man noch gar nicht gesehen hat.
export const markEnvelopeRead = (name, envelopeId) =>
  jsend(
    `/api/agents/${encodeURIComponent(name)}/inbox/${encodeURIComponent(envelopeId)}/read`,
    "POST",
  );
export const getFiles = (path = "") =>
  jget(`/api/files?path=${encodeURIComponent(path)}`);
export const getFileContent = (path) =>
  jget(`/api/files/content?path=${encodeURIComponent(path)}`);
// Freigaben der Automatik (Issue #56)
export const getFreigaben = () => jget("/api/freigaben");
export const entscheideFreigabe = (agent, id, erlauben, regel) =>
  jsend(`/api/freigaben/${encodeURIComponent(agent)}/${encodeURIComponent(id)}`, "POST", {
    erlauben,
    ...(regel ? (erlauben ? { immer: regel } : { nie: regel }) : {}),
  });
export const setFreigabeEinstellung = (agent, daten) =>
  jsend(`/api/freigaben/${encodeURIComponent(agent)}`, "PUT", daten);
// Zustellung in die Terminal-Sitzung (Issue #67)
export const getZustellung = (agent) => jget(`/api/zustellung/${encodeURIComponent(agent)}`);
export const setZustellung = (agent, daten) =>
  jsend(`/api/zustellung/${encodeURIComponent(agent)}`, "PUT", daten);
// Geheimnis-Speicher (Issue #64) — die API liefert nur Namen, nie Werte
export const getGeheimnisse = (agent) => jget(`/api/geheimnisse/${encodeURIComponent(agent)}`);
export const setzeGeheimnis = (agent, name, wert) =>
  jsend(`/api/geheimnisse/${encodeURIComponent(agent)}/${encodeURIComponent(name)}`, "PUT", { wert });
export const loescheGeheimnis = (agent, name) =>
  jsend(`/api/geheimnisse/${encodeURIComponent(agent)}/${encodeURIComponent(name)}`, "DELETE");
export const setzeGeheimnisEnvDatei = (agent, an) =>
  jsend(`/api/geheimnisse/${encodeURIComponent(agent)}`, "PUT", { env_datei: an });
// Erinnerungs-Postfach (Issue #52)
const erinnerungUrl = (agent, id) =>
  `/api/agents/${encodeURIComponent(agent)}/erinnerungen${id ? `/${encodeURIComponent(id)}` : ""}`;
export const getErinnerungen = (agent) => jget(erinnerungUrl(agent));
export const legeErinnerungAn = (agent, when, text) =>
  jsend(erinnerungUrl(agent), "POST", { when, text });
export const verschiebeErinnerung = (agent, id, when) =>
  jsend(erinnerungUrl(agent, id), "PUT", { when });
export const loescheErinnerung = (agent, id) => jsend(erinnerungUrl(agent, id), "DELETE");
// Erinnerungen an den Menschen (Issue #70): über alle Agenten; aktion =
// erledigt | spaeter | morgen | montag | wann (+when) | stumm
export const getMenschErinnerungen = (erledigte = false) =>
  jget(`/api/erinnerungen/mensch${erledigte ? "?erledigte=1" : ""}`);
export const menschErinnerungAktion = (agent, id, aktion, when) =>
  jsend(
    `/api/erinnerungen/mensch/${encodeURIComponent(agent)}/${encodeURIComponent(id)}`,
    "POST",
    { aktion, when },
  );
// Liegende Tasks (Issue #59): automatik (Einmal-Lauf) | spaeter | pause
export const liegezeitAktion = (agent, aktion) =>
  jsend(`/api/liegezeit/${encodeURIComponent(agent)}`, "POST", { aktion });
// Vorgangs-Ansicht (Issue #58)
export const getVorgaenge = (tage = 14) => jget(`/api/vorgaenge?tage=${tage}`);
export const getVorgang = (vorgang) => jget(`/api/vorgaenge/${encodeURIComponent(vorgang)}`);
export const setVorgangNotiz = (vorgang, notiz) =>
  jsend(`/api/vorgaenge/${encodeURIComponent(vorgang)}/notiz`, "PUT", { notiz });
// Deploy-Pakete (Issue #61)
export const getPakete = () => jget("/api/pakete");
export const setPaketPhase = (token, phase, notiz) =>
  jsend(`/api/pakete/${encodeURIComponent(token)}/phase`, "POST", { phase, notiz });
// Tagesbericht (Issue #63)
export const getTagesbericht = (tag) =>
  jget(tag ? `/api/tagesbericht?tag=${encodeURIComponent(tag)}` : "/api/tagesbericht");
// Agenten-Einstellungen (Issue #73): Überlagerung über agents.yaml
const einstellungenUrl = (name, rest = "") =>
  `/api/agents/${encodeURIComponent(name)}/einstellungen${rest}`;
export const getAgentEinstellungen = (name) => jget(einstellungenUrl(name));
export const saveAgentEinstellungen = (name, setzen, zuruecksetzen) =>
  jsend(einstellungenUrl(name), "PUT", { setzen, zuruecksetzen });
export const rolleAgentEinstellungenZurueck = (name, version) =>
  jsend(einstellungenUrl(name, "/zurueckrollen"), "POST", { version });
export const pruefeAgentWorkdir = (name, pfad) =>
  jsend(einstellungenUrl(name, "/pruefe-workdir"), "POST", { pfad });
// Profil auf die Maschine schreiben + „was läuft" (Issue #75)
export const schreibeAgentProfil = (name) =>
  jsend(`/api/agents/${encodeURIComponent(name)}/profil/schreiben`, "POST");
export const getSitzungen = () => jget("/api/sitzungen");
// Gesundheit je Maschine (Issue #77): frisch = die Maschinen per SSH fragen
export const getGesundheit = (frisch = false) => jget(`/api/gesundheit${frisch ? "?frisch=1" : ""}`);
export const claudeUpdate = (name) =>
  jsend(`/api/gesundheit/${encodeURIComponent(name)}/claude-update`, "POST");
// Knopf „Frische Sitzung“ (Issue #82 → #81)
export const frischeSitzung = (name, sitzung) =>
  jsend(`/api/gesundheit/${encodeURIComponent(name)}/frisch`, "POST", { sitzung });
// Verbrauchsmeldung der Sitzungen auf der Maschine einrichten (Issue #74)
export const richteVerbrauchsmeldungEin = (name) =>
  jsend(`/api/agents/${encodeURIComponent(name)}/verbrauchsmeldung/einrichten`, "POST");
export const getAutomatik = () => jget("/api/automatik");
// `weckt` (Issue #65): beim Einschalten gleich festlegen, was außer Tasks weckt.
export const setAutomatik = (name, an, weckt) =>
  jsend(`/api/automatik/${encodeURIComponent(name)}`, "POST",
    weckt === undefined ? { an } : { an, weckt });
export const setAutomatikWeckt = (name, arten) =>
  jsend(`/api/automatik/${encodeURIComponent(name)}/weckt`, "PUT", { arten });
export const weckeAutomatik = (name) =>
  jsend(`/api/automatik/${encodeURIComponent(name)}/wecken`, "POST");
export const setNotaus = (an) => jsend("/api/automatik/notaus", "POST", { an });

// Einrichtungs-Assistent (Issue #79): jeder Schritt einzeln, idempotent
const einrichtungUrl = (name, rest = "") => `/api/einrichtung/${encodeURIComponent(name)}${rest}`;
export const getEinrichtung = (name) => jget(einrichtungUrl(name));
export const legeTokenMaschineAn = (name) => jsend("/api/einrichtung/token", "POST", { name });
export const getHostkey = (name) => jget(einrichtungUrl(name, "/hostkey"));
export const bestaetigeHostkey = (name, fingerabdruck, ersetzen = false) =>
  jsend(einrichtungUrl(name, "/hostkey"), "POST", { fingerabdruck, ersetzen });
export const pruefeMaschine = (name) => jsend(einrichtungUrl(name, "/pruefungen"), "POST");
export const richteMcpEin = (name) => jsend(einrichtungUrl(name, "/mcp"), "POST");
export const setzeMcpPort = (name, port) => jsend(einrichtungUrl(name, "/mcp-port"), "PUT", { port });
export const installiereInboxWache = (name) => jsend(einrichtungUrl(name, "/inbox-wache"), "POST");
export const starteProbe = (name) => jsend(einrichtungUrl(name, "/probe"), "POST");
export const getProbe = (name) => jget(einrichtungUrl(name, "/probe"));

export const getConnections = () => jget("/api/connections");
export const createConnection = (data) => jsend("/api/connections", "POST", data);
export const deleteConnection = (name) =>
  jsend(`/api/connections/${encodeURIComponent(name)}`, "DELETE");
export const getConnectionPubkey = (name) =>
  jget(`/api/connections/${encodeURIComponent(name)}/pubkey`);

// --- Dateien: Workspace ("ws") oder SSH-Verbindung (SFTP) -------------------

export const getRemoteFiles = (name, path = "") =>
  jget(
    `/api/remote/${encodeURIComponent(name)}/files?path=${encodeURIComponent(path)}`,
  );
export const getRemoteFile = (name, path) =>
  jget(
    `/api/remote/${encodeURIComponent(name)}/file?path=${encodeURIComponent(path)}`,
  );

// Rekursive Suche ab einem Pfad (Issue #45): Namen, oder mit `inhalt` im
// Text. `signal` (AbortController) bricht eine laufende Suche ab — der Server
// beendet dann auch find/grep auf der Maschine.
export async function searchFiles(source, path, q, inhalt = false, signal = undefined) {
  const params = `path=${encodeURIComponent(path)}&q=${encodeURIComponent(q)}&inhalt=${inhalt ? 1 : 0}`;
  const url =
    source === "ws"
      ? `/api/files/suche?${params}`
      : `/api/remote/${encodeURIComponent(source)}/suche?${params}`;
  const res = await fetch(url, { signal });
  if (!res.ok) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

// Inline statt Download: zum Anzeigen und Abspielen im Dashboard selbst
// (Issues #25/#26). Der Server setzt dabei den echten Medientyp — mit
// `nosniff` im nginx wäre die Fläche sonst leer bzw. der Player stumm.
export const rawUrl = (source, path) =>
  source === "ws"
    ? `/api/files/raw?path=${encodeURIComponent(path)}`
    : `/api/remote/${encodeURIComponent(source)}/raw?path=${encodeURIComponent(path)}`;

export const downloadUrl = (source, path) =>
  source === "ws"
    ? `/api/files/download?path=${encodeURIComponent(path)}`
    : `/api/remote/${encodeURIComponent(source)}/download?path=${encodeURIComponent(path)}`;
// Ordner als ZIP, gestreamt (backend/app/zipstrom.py)
export const downloadOrdnerUrl = (source, path) =>
  source === "ws"
    ? `/api/files/download-ordner?path=${encodeURIComponent(path)}`
    : `/api/remote/${encodeURIComponent(source)}/download-ordner?path=${encodeURIComponent(path)}`;

export async function saveFile(source, path, content, encoding = "utf-8", neu = false) {
  const url =
    source === "ws"
      ? "/api/files/content"
      : `/api/remote/${encodeURIComponent(source)}/file`;
  const res = await fetch(url, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ path, content, encoding, neu }),
  });
  if (!res.ok) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

async function jsend(url, method, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const mkdir = (source, path) =>
  source === "ws"
    ? jsend("/api/files/mkdir", "POST", { path })
    : jsend(`/api/remote/${encodeURIComponent(source)}/mkdir`, "POST", { path });

export const renamePath = (source, path, newPath) =>
  source === "ws"
    ? jsend("/api/files/rename", "POST", { path, new_path: newPath })
    : jsend(`/api/remote/${encodeURIComponent(source)}/rename`, "POST", {
        path,
        new_path: newPath,
      });

export const deletePath = (source, path) =>
  source === "ws"
    ? jsend(`/api/files?path=${encodeURIComponent(path)}`, "DELETE")
    : jsend(
        `/api/remote/${encodeURIComponent(source)}/files?path=${encodeURIComponent(path)}`,
        "DELETE",
      );

// Upload (Issue #48): je Datei EINE Anfrage, der Rumpf sind die rohen Bytes —
// nginx reicht sie ungepuffert durch, das Backend streamt ins Ziel. So gilt
// die Grenze je Datei (nicht für die Summe einer Auswahl), ein Fehler kostet
// nur eine Datei, und XMLHttpRequest liefert Fortschritt (fetch kann das beim
// Senden nicht).
let uploadGrenze = null;
/** Grenze je Datei in MB, 0 = keine. Einmal geholt; ohne Antwort: keine Vorprüfung. */
export const getUploadGrenze = () =>
  (uploadGrenze ??= jget("/api/upload/grenze").catch(() => {
    uploadGrenze = null;
    return { max_mb: 0 };
  }));

export function dateiGroesse(n) {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function ladeEineDatei(url, datei, { onProgress, signal }, maxMb) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abbruch = () => xhr.abort();
    const fertig = (fn, wert) => {
      signal?.removeEventListener("abort", abbruch);
      fn(wert);
    };
    xhr.open("POST", url);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) => onProgress?.(e.loaded);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          fertig(resolve, JSON.parse(xhr.responseText));
        } catch {
          fertig(reject, new Error(`HTTP ${xhr.status}`));
        }
        return;
      }
      if (xhr.status === 401) window.dispatchEvent(new CustomEvent("auth:required"));
      // 413 kommt meist von nginx (HTML-Seite, kein JSON) — die Grenze selbst
      // nennen statt nur die Statuszahl.
      if (xhr.status === 413) {
        fertig(
          reject,
          new Error(
            maxMb
              ? t("„{0}“ ist zu groß ({1}) — erlaubt sind {2} MB je Datei.", datei.name, dateiGroesse(datei.size), maxMb)
              : t("„{0}“ ist zu groß ({1}) — der Server nimmt sie nicht an.", datei.name, dateiGroesse(datei.size)),
          ),
        );
        return;
      }
      let detail = "";
      try {
        detail = JSON.parse(xhr.responseText).detail || "";
      } catch {
        /* keine JSON-Antwort */
      }
      fertig(reject, new Error(detail || `HTTP ${xhr.status}`));
    };
    xhr.onerror = () => fertig(reject, new Error(t("Upload fehlgeschlagen: Verbindung unterbrochen.")));
    xhr.onabort = () => fertig(reject, new Error(t("Upload abgebrochen.")));
    if (signal) {
      if (signal.aborted) return fertig(reject, new Error(t("Upload abgebrochen.")));
      signal.addEventListener("abort", abbruch);
    }
    xhr.send(datei);
  });
}

// Ordner-Upload (Issue #84): Einträge {datei, relpath} — relpath legt die
// Unterordner am Ziel fest (der Server prüft jeden Teil). Bei Ordnern läuft
// der Upload über Einzelfehler hinweg weiter (eine zu große Datei kippt nicht
// den ganzen Projektordner); bei einem Abbruch trägt der Fehler `teilstand`
// mit, damit die Oberfläche sagen kann, was schon angekommen ist.
function eintraegeVon(liste) {
  return Array.from(liste || []).map((x) =>
    x && x.datei ? x : { datei: x, relpath: x?.webkitRelativePath || null },
  );
}

const anzeigeName = (e) => e.relpath || e.datei.name || "upload";

async function ladeNacheinander(eintraege, urlFuer, { onProgress, signal } = {}) {
  const { max_mb: maxMb } = await getUploadGrenze();
  const ordnerModus = eintraege.some((e) => e.relpath);
  const zuGross = (e) => maxMb && e.datei.size > maxMb * 1024 * 1024;
  const meldungZuGross = (e) =>
    t("„{0}“ ist zu groß ({1}) — erlaubt sind {2} MB je Datei.", anzeigeName(e), dateiGroesse(e.datei.size), maxMb);
  // Vor dem Senden prüfen: wer 2 GB auswählt, soll es nicht erst nach
  // Minuten erfahren. Nur einzelne Dateien: wie bisher sofort abbrechen.
  if (!ordnerModus) {
    const gross = eintraege.find(zuGross);
    if (gross) throw new Error(meldungZuGross(gross));
  }
  const gesamt = eintraege.reduce((summe, e) => summe + e.datei.size, 0);
  const saved = [];
  const uebersprungen = [];
  const fehler = [];
  let davor = 0;
  for (let index = 0; index < eintraege.length; index++) {
    const e = eintraege[index];
    const melde = (geladen) =>
      onProgress?.({ datei: anzeigeName(e), index, anzahl: eintraege.length, geladen: davor + geladen, gesamt });
    melde(0);
    try {
      if (zuGross(e)) throw new Error(meldungZuGross(e));
      const antwort = await ladeEineDatei(urlFuer(e), e.datei, { onProgress: melde, signal }, maxMb);
      saved.push(...(antwort.saved || []));
      uebersprungen.push(...(antwort.uebersprungen || []));
    } catch (err) {
      if (signal?.aborted || !ordnerModus) {
        err.teilstand = { saved, uebersprungen, fehler, anzahl: eintraege.length };
        throw err;
      }
      fehler.push({ datei: anzeigeName(e), fehler: err.message || String(err) });
    }
    davor += e.datei.size;
  }
  return { saved, uebersprungen, fehler, anzahl: eintraege.length };
}

/**
 * Lädt Dateien (oder Ordner-Einträge) nacheinander hoch. `onProgress({datei,
 * index, anzahl, geladen, gesamt})` meldet den Stand über ALLE Dateien
 * (Bytes), `signal` bricht ab, `vorhanden` ("ersetzen" | "behalten", auch
 * als Funktion je Eintrag) regelt gleichnamige Dateien am Ziel. Antwort: {saved, uebersprungen, fehler, anzahl}.
 */
export async function uploadFiles(source, path, liste, { onProgress, signal, vorhanden } = {}) {
  // `vorhanden` darf eine Funktion je Eintrag sein (Wahl je Ordner, #84)
  const zusatz = (e) => {
    const v = typeof vorhanden === "function" ? vorhanden(e) : vorhanden;
    return (e.relpath ? `&relpath=${encodeURIComponent(e.relpath)}` : "") +
      (v ? `&vorhanden=${encodeURIComponent(v)}` : "");
  };
  return ladeNacheinander(
    eintraegeVon(liste),
    (e) =>
      (source === "ws"
        ? `/api/files/upload?path=${encodeURIComponent(path)}&name=${encodeURIComponent(e.datei.name)}`
        : `/api/remote/${encodeURIComponent(source)}/upload?path=${encodeURIComponent(path)}&datei=${encodeURIComponent(e.datei.name)}`) +
      zusatz(e),
    { onProgress, signal },
  );
}

/** Welche relativen Pfade unter `path` es schon gibt (#84). */
export const pruefeVorhanden = (source, path, namen) =>
  jsend(
    source === "ws" ? "/api/files/vorhanden" : `/api/remote/${encodeURIComponent(source)}/vorhanden`,
    "POST",
    { path, namen },
  ).then((r) => r.vorhanden || []);

// Upload aus dem Terminal (Issue #53): in den Eingangsordner der Maschine,
// Antwort trägt die absoluten Pfade dort. Ordner (#84) bekommen dort einen
// FREIEN Ordner (name, name-2 …); in die Eingabe kommt dann der Ordnerpfad,
// nicht jede einzelne Datei → `pfade`.
export async function uploadEingang(maschine, liste, { onProgress, signal } = {}) {
  const eintraege = eintraegeVon(liste);
  const m = encodeURIComponent(maschine);
  const ziele = new Map(); // oberster Ordner → {path, anzeige, name}
  for (const e of eintraege) {
    if (!e.relpath) continue;
    const oben = e.relpath.split("/")[0];
    if (!ziele.has(oben))
      ziele.set(oben, await jsend(`/api/remote/${m}/eingang-ordner?ordner=${encodeURIComponent(oben)}`, "POST"));
  }
  const lose = [];
  const erg = await ladeNacheinander(
    eintraege,
    (e) => {
      if (!e.relpath)
        // eingefügte Bilder heißen alle „image.png" — der Server nummeriert durch
        return `/api/remote/${m}/eingang?datei=${encodeURIComponent(e.datei.name || "bild.png")}`;
      const [oben, ...rest] = e.relpath.split("/");
      return (
        `/api/remote/${m}/upload?path=${encodeURIComponent(ziele.get(oben).path)}` +
        `&datei=${encodeURIComponent(e.datei.name)}&relpath=${encodeURIComponent(rest.join("/"))}&vorhanden=behalten`
      );
    },
    {
      signal,
      onProgress,
    },
  );
  // Lose Dateien: die Antwort des Eingangs trägt `name` (der Ordner-Upload nicht)
  for (const s of erg.saved) if (s.name !== undefined) lose.push(s.path);
  return { ...erg, pfade: [...lose, ...[...ziele.values()].map((z) => z.anzeige)] };
}

// Austausch-Ordner je Maschine (backend/app/austausch.py): wer einen hat,
// empfängt Dateien anderer Maschinen unter <ordner>/von-<absender>/. Das
// Kopieren läuft serverseitig per SFTP von Maschine zu Maschine.
export const getAustausch = () => jget("/api/austausch");
export const setAustausch = (name, ordner) =>
  jsend(`/api/austausch/${encodeURIComponent(name)}`, "PUT", { ordner });
export const deleteAustausch = (name) =>
  jsend(`/api/austausch/${encodeURIComponent(name)}`, "DELETE");
export const sendeDateien = (von, an, pfade, nachricht) =>
  jsend("/api/austausch/senden", "POST", { von, an, pfade, nachricht });

// Container-Fenster (backend/app/container.py, Issue #49) — nur lesend.
const cPfad = (name, quelle, ziel) =>
  `/api/container/${encodeURIComponent(name)}/${encodeURIComponent(quelle)}/${encodeURIComponent(ziel)}`;
export const getContainerSchalter = () => jget("/api/container");
export const setContainerSchalter = (name, schalter) =>
  jsend(`/api/container/${encodeURIComponent(name)}/schalter`, "PUT", schalter);
export const getContainer = (name) => jget(`/api/container/${encodeURIComponent(name)}`);
export const getContainerDateien = (name, quelle, ziel, pfad) =>
  jget(`${cPfad(name, quelle, ziel)}/dateien?pfad=${encodeURIComponent(pfad)}`);
export const getContainerDatei = (name, quelle, ziel, pfad) =>
  jget(`${cPfad(name, quelle, ziel)}/lesen?pfad=${encodeURIComponent(pfad)}`);
export const containerDownloadUrl = (name, quelle, ziel, pfad) =>
  `${cPfad(name, quelle, ziel)}/download?pfad=${encodeURIComponent(pfad)}`;
export const getContainerLogs = (name, quelle, ziel, zeilen) =>
  jget(`${cPfad(name, quelle, ziel)}/logs?zeilen=${zeilen}`);

export const getSshBuffer = (name, sid) =>
  jget(
    `/api/ssh/${encodeURIComponent(name)}/buffer?sid=${encodeURIComponent(sid)}`,
  );
export const getSshSessions = () => jget("/api/ssh/sessions");
// Projekt-Terminals (11.10.2026): {projekte: {verbindung: [{name, pfad, befehl}]}}
export const getProjekte = () => jget("/api/projekte");
export const getProjektStatus = () => jget("/api/projektstatus");
// Globale Skills (27.12.2026, Stufe B, app/skills.py)
export const getSkills = () => jget("/api/skills");
export const skillNeu = (name, beschreibung) => jsend("/api/skills", "POST", { name, beschreibung });
export const skillDatei = (name, pfad) =>
  jget(`/api/skills/${encodeURIComponent(name)}/datei?pfad=${encodeURIComponent(pfad)}`);
export const skillDateiSpeichern = (name, pfad, text) =>
  jsend(`/api/skills/${encodeURIComponent(name)}/datei`, "PUT", { pfad, text });
export const skillDateiLoeschen = (name, pfad) =>
  jsend(`/api/skills/${encodeURIComponent(name)}/datei?pfad=${encodeURIComponent(pfad)}`, "DELETE");
export const skillLoeschen = (name) => jsend(`/api/skills/${encodeURIComponent(name)}`, "DELETE");
export const skillsAbgleich = () => jsend("/api/skills/abgleich", "POST", {});
export const skillsFremde = (maschine) => jget(`/api/skills/fremde/${encodeURIComponent(maschine)}`);
export const skillsUebernehmen = (maschine, namen) => jsend("/api/skills/uebernehmen", "POST", { maschine, namen });
export const skillInProjekt = (name, verbindung, projekt) =>
  jsend(`/api/skills/${encodeURIComponent(name)}/in-projekt`, "POST", { verbindung, projekt });
export async function skillsImport(datei, ersetzen = false) {
  const r = await fetch(`/api/skills/import${ersetzen ? "?ersetzen=true" : ""}`, {
    method: "POST", body: datei, credentials: "same-origin",
    headers: { "Content-Type": "application/zip" },
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
  return d;
}
// Meldungen in Runden + Sammelstelle (app/runden.py)
export const getRunde = () => jget("/api/runde");
export const rundeAbhaken = (ids = null) => jsend("/api/runde/abhaken", "POST", { ids });
export const meldeSichtbar = (verbindung, projekt) =>
  jsend("/api/projektstatus/sichtbar", "POST", { verbindung, projekt });
export const putProjekte = (verbindung, projekte) =>
  jsend(`/api/projekte/${encodeURIComponent(verbindung)}`, "PUT", { projekte });
// Claude-Konten (F14): Liste pflegen, Konto eines Projekt-Terminals (soll/ist),
// Claude dort mit dem eingestellten Konto neu starten
export const getKonten = () => jget("/api/konten");
export const putKonten = (konten) => jsend("/api/konten", "PUT", { konten });
export const getProjektKonto = (verbindung, projekt) =>
  jget(`/api/projekte/${encodeURIComponent(verbindung)}/${encodeURIComponent(projekt)}/konto`);
export const projektNeustart = (verbindung, projekt) =>
  jsend(`/api/projekte/${encodeURIComponent(verbindung)}/${encodeURIComponent(projekt)}/neustart`, "POST", {});
export const getEinrichtungKonten = (name) => jget(`/api/einrichtung/${encodeURIComponent(name)}/konten`);
export const richteKontoEin = (name, konto) =>
  jsend(`/api/einrichtung/${encodeURIComponent(name)}/konten/${encodeURIComponent(konto)}`, "POST", {});
export const deleteSshSession = (name, sid) =>
  jsend(
    `/api/ssh/${encodeURIComponent(name)}/session?sid=${encodeURIComponent(sid)}`,
    "DELETE",
  );
// Rollen für Task-Läufe (Dashboard-Paket St.1)
export const getRollen = () => jget("/api/rollen");
export const getRolle = (name) => jget(`/api/rollen/${encodeURIComponent(name)}`);
export const saveRolle = (name, text) =>
  jsend(`/api/rollen/${encodeURIComponent(name)}`, "PUT", { text });
export const deleteRolle = (name) =>
  jsend(`/api/rollen/${encodeURIComponent(name)}`, "DELETE");

// Zeitpläne (Dashboard-Paket St.2)
export const getZeitplaene = () => jget("/api/zeitplaene");
export const saveZeitplaene = (plaene) => jsend("/api/zeitplaene", "PUT", { plaene });
export const runZeitplanJetzt = (name) =>
  jsend(`/api/zeitplaene/${encodeURIComponent(name)}/jetzt`, "POST", {});

export const getSettings = () => jget("/api/settings");
export const getModels = () => jget("/api/models");
// Ohne `to` alle offenen Rückfragen (jede trägt `fuer_mensch`), mit `to` nur
// die aus einer Mailbox — z.B. `getQuestions("orchestrator")` (Issue #22).
export const getQuestions = (to) =>
  jget(to ? `/api/questions?to=${encodeURIComponent(to)}` : "/api/questions");
export const getChatSessions = () => jget("/api/chat/sessions");
export const getChatHistory = (id) =>
  jget(`/api/chat/${encodeURIComponent(id)}`);
export const deleteChatSession = (id) =>
  jsend(`/api/chat/${encodeURIComponent(id)}`, "DELETE");

export async function answerQuestion(agent, qid, text) {
  const res = await fetch(
    `/api/questions/${encodeURIComponent(agent)}/${encodeURIComponent(qid)}/answer`,
    {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ text }),
    },
  );
  if (!res.ok) {
    notifyUnauthorized(res);
    throw new Error(`HTTP ${res.status}`);
  }
  return res.json();
}

// Rückfrage ohne Antwort schließen (Issue #23) — der wartende Task scheitert
// dabei mit Klartext und landet wiederanlauffähig in .failed/.
export const closeQuestion = (agent, qid, grund = "") =>
  jsend(
    `/api/questions/${encodeURIComponent(agent)}/${encodeURIComponent(qid)}/close`,
    "POST",
    { grund },
  );

export async function putSettings(patch) {
  const res = await fetch("/api/settings", {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (!res.ok) {
    notifyUnauthorized(res);
    throw new Error(`HTTP ${res.status}`);
  }
  return res.json();
}

export async function postChat(message, sessionId) {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ message, session_id: sessionId }),
  });
  if (!res.ok) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

// --- Live-Events / Web-Push / Chat-Streaming (F3/F4/F10) --------------------

export const getPushKey = () => jget("/api/push/key");
export const subscribePush = (sub) => jsend("/api/push/subscribe", "POST", sub);
export const unsubscribePush = (endpoint) =>
  jsend("/api/push/unsubscribe", "POST", { endpoint });
export const pushTest = () => jsend("/api/push/test", "POST", {});
export const cancelChatStream = (streamId) =>
  jsend(`/api/chat/stream/${encodeURIComponent(streamId)}/cancel`, "POST", {});

// Chat als SSE-Strom (F3). EventSource kann kein POST — deshalb fetch +
// eigener Parser (Events sind durch Leerzeilen getrennt, ": ping" sind
// Heartbeats). onStart liefert die stream_id (für den Abbrechen-Knopf),
// onTool jeden Tool-Call live.
//
// Frist nur für die ANTWORT-KOPFZEILEN: fetch hat keinen eigenen Timeout, und
// bei schlechtem Netz hing der Versand minutenlang — `loading` blieb wahr,
// der Senden-Knopf gesperrt, „ich kann nicht mehr weiterschreiben"
// (10.09.2026). Sobald der Server antwortet (das start-Event kommt sofort),
// darf der Strom selbst beliebig lange laufen; abgebrochen wird er nur über
// den Knopf (cancelChatStream).
const ANTWORT_FRIST_S = 30;

// Leitstand (Issue #80 B)
export const getLeitstand = () => jget("/api/leitstand");
export const setLeitstand = (daten) => jsend("/api/leitstand", "PUT", daten);
export const setLeitstandPost = (an) => jsend("/api/leitstand/post", "PUT", { an });
// Modell + Reasoning-Stufe je Unterhaltung (Issue #80)
export const getChatEinstellung = (sessionId, model, art) => {
  const q = new URLSearchParams();
  if (sessionId) q.set("session_id", sessionId);
  if (model) q.set("model", model);
  // Wer antwortet (#80 B) — nur für eine noch nicht begonnene Unterhaltung
  if (art !== undefined && art !== null) q.set("art", art);
  return jget(`/api/chat/einstellung${q.size ? `?${q}` : ""}`);
};
export const setChatEinstellung = (sessionId, wahl) =>
  jsend(`/api/chat/${encodeURIComponent(sessionId)}/einstellung`, "PUT", wahl);

export async function streamChat(message, sessionId, { onStart, onTool, files, model, reasoning, art } = {}) {
  const abbruch = new AbortController();
  const frist = setTimeout(() => abbruch.abort(), ANTWORT_FRIST_S * 1000);
  let res;
  try {
    res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "content-type": "application/json" },
      // model/reasoning (Issue #80): "" = Standard, weggelassen = was an der
      // Unterhaltung gemerkt ist
      body: JSON.stringify({ message, session_id: sessionId, files: files || [], model, reasoning, art }),
      signal: abbruch.signal,
    });
  } catch (e) {
    if (abbruch.signal.aborted)
      throw new Error(
        t(
          "Keine Antwort vom Server nach {0} s — Netz prüfen; der Text bleibt in der Eingabe.",
          ANTWORT_FRIST_S,
        ),
      );
    throw e;
  } finally {
    clearTimeout(frist);
  }
  if (!res.ok || !res.body) {
    notifyUnauthorized(res);
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const line = block.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue; // Heartbeat/retry
      let d;
      try {
        d = JSON.parse(line.slice(6));
      } catch {
        continue;
      }
      if (d.type === "start") onStart?.(d);
      else if (d.type === "tool") onTool?.(d);
      else if (d.type === "done")
        return {
          sessionId: d.session_id,
          reply: d.reply,
          toolCalls: d.tool_calls,
          modell: d.modell || "",
          stufe: d.stufe || "",
          stufeIgnoriert: !!d.stufe_ignoriert,
          // Leitstand (#80 B)
          maschine: d.maschine || "",
          kosten: d.kosten,
          sitzung: d.sitzung || "",
        };
      else if (d.type === "aborted") return { sessionId: d.session_id, aborted: true };
      else if (d.type === "error") throw new Error(d.detail || t("Orchestrator-Fehler"));
    }
  }
  // Verbindung weg, bevor done/aborted/error kam: der Turn läuft serverseitig
  // weiter und speichert — die Antwort steht danach im Verlauf.
  throw new Error(
    t(
      "Stream abgerissen — der Orchestrator arbeitet weiter; die Antwort erscheint danach im Verlauf (Session neu öffnen).",
    ),
  );
}

// Lagebild (20.12.2026): Einstellungen + Stand, Lauf, Seiten, Abhängigkeiten
export const getLagebild = () => jget("/api/lagebild");
export const setLagebild = (einstellungen) => jsend("/api/lagebild", "PUT", einstellungen);
export const lagebildLauf = (nur = null, erzwingen = false) =>
  jsend("/api/lagebild/lauf", "POST", { nur, erzwingen });
export const getLagebildSeite = (name) =>
  jget(`/api/lagebild/seite?name=${encodeURIComponent(name)}`);
export const lagebildAbhaengigkeit = (aktion, daten) =>
  jsend("/api/lagebild/abhaengigkeit", "POST", { ...daten, aktion });
export const lagebildUnterwegs = (id, erledigt = true) =>
  jsend(`/api/lagebild/unterwegs/${encodeURIComponent(id)}`, "POST", { erledigt });

// Wissensspeicher (27.12.2026)
export const getWissen = ({ q = "", filter = "", projekt = "" } = {}) =>
  jget(`/api/wissen?${new URLSearchParams({ q, filter, projekt })}`);
export const getWissenEintrag = (id) => jget(`/api/wissen/${encodeURIComponent(id)}`);
export const wissenNeu = (e) => jsend("/api/wissen", "POST", e);
export const wissenAendern = (id, e) => jsend(`/api/wissen/${encodeURIComponent(id)}`, "PUT", e);
export const wissenBestaetigen = (id) => jsend(`/api/wissen/${encodeURIComponent(id)}/bestaetigen`, "POST");
export const wissenLoeschen = (id) => jsend(`/api/wissen/${encodeURIComponent(id)}`, "DELETE");
export const wissenEinstellung = (e) => jsend("/api/wissen/einstellung", "PUT", e);
export const wissenVorschlaege = () => jget("/api/wissen/vorschlaege");
export const wissenVorschlaegeStart = () => jsend("/api/wissen/vorschlaege/start", "POST");
export const wissenVorschlaegeErledigen = (uebernehmen, verwerfen) =>
  jsend("/api/wissen/vorschlaege/erledigen", "POST", { uebernehmen, verwerfen });
