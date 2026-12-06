// Service Worker — NUR für Web-Push (F10), kein Offline-Caching: das
// Dashboard lebt von Live-Daten, ein Cache zeigte nur veralteten Zustand.
// push zeigt die Notification, notificationclick holt das Fenster nach vorn.
self.addEventListener("push", (event) => {
  let d = {};
  try {
    d = event.data ? event.data.json() : {};
  } catch {
    d = { body: event.data ? event.data.text() : "" };
  }
  // Knöpfe direkt in der Meldung (Issue #30): Eine Rückfrage mit vorgegebenen
  // Antworten lässt sich vom Sperrbildschirm aus erledigen. Ohne `optionen`
  // bleibt es beim Öffnen — wer eine Freitextfrage stellt oder eine mit
  // schweren Folgen, bekommt bewusst keinen Ein-Tipp-Weg.
  // maxActions respektieren (Review P2): Chrome/Android erlaubt meist nur 2
  // Knöpfe — der dritte wurde still verworfen, und WELCHER, entschied der
  // Browser. Antwort-Knöpfe haben Vorrang; Tippen auf die Meldung selbst
  // öffnet die App ohnehin. "Öffnen" folgt der Browsersprache (der Service
  // Worker kommt an die App-Spracheinstellung im localStorage nicht heran).
  const platz =
    (typeof Notification !== "undefined" && Notification.maxActions) || 2;
  const oeffnenTitel = (self.navigator?.language || "de").startsWith("de")
    ? "Öffnen"
    : "Open";
  const optionen = Array.isArray(d.optionen) ? d.optionen.slice(0, platz) : [];
  // Liegende Tasks (Issue #59): sprechende Knopftexte statt der Kürzel
  const TITEL = {
    automatik: "Per Automatik", pause: "24 h Ruhe",
    pause7: "1 Woche Pause", abbestellen: "Abbestellen",
    // Erinnerungen an den Menschen (Issue #70)
    erledigt: "✓ Erledigt", spaeter: "1 h später", morgen: "Morgen erneut",
    stumm: "Agent stumm",
  };
  const actions = optionen.map((o) => ({
    action: `antwort:${o}`,
    title: TITEL[o] || o.charAt(0).toUpperCase() + o.slice(1),
  }));
  if (actions.length && actions.length < platz)
    actions.push({ action: "oeffnen", title: oeffnenTitel });

  event.waitUntil(
    (async () => {
      // Zahl offener Rückfragen aufs App-Symbol — auch wenn die App
      // geschlossen ist.
      if (typeof d.offen === "number" && self.navigator?.setAppBadge) {
        try {
          if (d.offen > 0) await self.navigator.setAppBadge(d.offen);
          else await self.navigator.clearAppBadge();
        } catch {
          /* Badging nicht erlaubt — kein Grund, die Meldung zu verschlucken */
        }
      }
      await self.registration.showNotification(d.title || "agent-dashboard", {
        body: d.body || "",
        // gleiche Envelope-ID ersetzt sich selbst statt sich zu stapeln
        tag: d.tag || undefined,
        icon: "/icon-192.png",
        badge: "/icon-192.png",
        actions,
        data: d,
      });
    })(),
  );
});

async function fensterOeffnen(url) {
  const liste = await clients.matchAll({
    type: "window",
    includeUncontrolled: true,
  });
  for (const c of liste) {
    if ("focus" in c) {
      // Die offene App soll zur richtigen Stelle springen, nicht bloß nach
      // vorn kommen — sonst landet man auf dem zuletzt benutzten Tab.
      c.postMessage({ typ: "navigiere", url });
      return c.focus();
    }
  }
  return clients.openWindow(url);
}

self.addEventListener("notificationclick", (event) => {
  const d = event.notification.data || {};
  const ziel = d.url || "/";
  const aktion = event.action || "";
  event.notification.close();

  // Antwort direkt aus der Meldung: Der fetch läuft same-origin und bringt
  // damit das Session-Cookie mit. Schlägt er fehl (Sitzung abgelaufen,
  // Frage schon beantwortet), öffnen wir stattdessen die App — verschluckt
  // wird eine Rückfrage nie.
  // Freigabe der Automatik (Issue #56): Erlauben/Ablehnen direkt aus der Meldung.
  if (aktion.startsWith("antwort:") && d.art === "freigabe" && d.agent && d.fid) {
    const erlauben = aktion.slice("antwort:".length) === "erlauben";
    event.waitUntil(
      fetch(
        `/api/freigaben/${encodeURIComponent(d.agent)}/${encodeURIComponent(d.fid)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ erlauben, wer: "push" }),
          credentials: "same-origin",
        },
      )
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status));
        })
        .catch(() => fensterOeffnen(ziel)),
    );
    return;
  }

  // Tagesbericht (Issue #63): pausieren bzw. abbestellen direkt aus dem Push
  if (aktion.startsWith("antwort:") && d.art === "bericht") {
    event.waitUntil(
      fetch("/api/tagesbericht/pause", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tage: aktion.endsWith("pause7") ? 7 : 0 }),
        credentials: "same-origin",
      })
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status));
        })
        .catch(() => fensterOeffnen(ziel)),
    );
    return;
  }

  // Erinnerung an den Menschen (Issue #70): erledigt / 1 h später / morgen
  // erneut direkt aus der Meldung; „stumm" bestellt den Push dieses Agenten ab.
  if (aktion.startsWith("antwort:") && d.art === "erinnerung" && d.agent && d.eid) {
    event.waitUntil(
      fetch(
        `/api/erinnerungen/mensch/${encodeURIComponent(d.agent)}/${encodeURIComponent(d.eid)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ aktion: aktion.slice("antwort:".length) }),
          credentials: "same-origin",
        },
      )
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status));
        })
        .catch(() => fensterOeffnen(ziel)),
    );
    return;
  }

  // Niemand liest das Postfach (Issue #77): eine Woche Pause bzw. abbestellen
  if (aktion.startsWith("antwort:") && d.art === "niemand" && d.agent) {
    event.waitUntil(
      fetch(`/api/gesundheit/${encodeURIComponent(d.agent)}/hinweis`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ aktion: aktion.slice("antwort:".length) }),
        credentials: "same-origin",
      })
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status));
        })
        .catch(() => fensterOeffnen(ziel)),
    );
    return;
  }

  // Liegende Tasks (Issue #59): per Automatik abarbeiten bzw. 24 h Ruhe
  if (aktion.startsWith("antwort:") && d.art === "liegt" && d.agent) {
    event.waitUntil(
      fetch(`/api/liegezeit/${encodeURIComponent(d.agent)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ aktion: aktion.slice("antwort:".length) }),
        credentials: "same-origin",
      })
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status));
        })
        .catch(() => fensterOeffnen(ziel)),
    );
    return;
  }

  if (aktion.startsWith("antwort:") && d.agent && d.qid) {
    const text = aktion.slice("antwort:".length);
    event.waitUntil(
      fetch(
        `/api/questions/${encodeURIComponent(d.agent)}/${encodeURIComponent(d.qid)}/answer`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
          credentials: "same-origin",
        },
      )
        .then((r) => {
          if (!r.ok) throw new Error(String(r.status));
          if (self.navigator?.clearAppBadge) return self.navigator.clearAppBadge();
        })
        .catch(() => fensterOeffnen(ziel)),
    );
    return;
  }

  event.waitUntil(fensterOeffnen(ziel));
});


// Teilen-Ziel (Issue #29): Android schickt geteilte Inhalte als POST an
// /share. Diesen POST fängt der Service Worker ab, statt ihn ans Backend zu
// lassen — und zwar aus einem handfesten Grund: Das Session-Cookie ist
// `samesite=lax` und begleitet einen POST aus einer fremden App NICHT. Der
// Upload würde also an der Anmeldung scheitern. Der Service Worker liest die
// Daten stattdessen selbst aus und lädt sie mit einem eigenen fetch hoch, das
// als same-origin gilt und das Cookie mitbringt.
// Der Browser darf eine Push-Subscription jederzeit erneuern (Ablauf,
// Dienst-Rotation). Ohne diesen Handler war Push danach STILL tot, bis
// jemand zufällig die Settings öffnete (Review P2): neu abonnieren und die
// frische Adresse ans Backend melden. Läuft die Session gerade ab, greift
// weiterhin der Settings-Besuch.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil(
    (async () => {
      try {
        const r = await fetch("/api/push/key", { credentials: "same-origin" });
        if (!r.ok) return;
        const d = await r.json();
        const key = d.key || d.public_key;
        if (!key) return;
        const b64 = (key + "=".repeat((4 - (key.length % 4)) % 4))
          .replace(/-/g, "+")
          .replace(/_/g, "/");
        const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
        const sub = await self.registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: bytes,
        });
        await fetch("/api/push/subscribe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(sub.toJSON()),
          credentials: "same-origin",
        });
        const alt = event.oldSubscription?.endpoint;
        if (alt && alt !== sub.endpoint)
          await fetch("/api/push/unsubscribe", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ endpoint: alt }),
            credentials: "same-origin",
          });
      } catch {
        /* nächster Settings-Besuch repariert die Registrierung */
      }
    })(),
  );
});

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(clients.claim()));

async function geteiltesAblegen(request) {
  const daten = await request.formData();
  const dateien = daten.getAll("files").filter((f) => f && f.size);
  const text = [daten.get("title"), daten.get("text"), daten.get("url")]
    .filter(Boolean)
    .join(" ");

  let pfade = [];
  let uploadFehler = false;
  if (dateien.length) {
    const tag = new Date().toISOString().slice(0, 10);
    const form = new FormData();
    for (const f of dateien) form.append("files", f, f.name || "geteilt");
    try {
      const antwort = await fetch(
        `/api/files/upload?path=${encodeURIComponent("uploads/chat/" + tag)}`,
        { method: "POST", body: form, credentials: "same-origin" },
      );
      if (antwort.ok) {
        const d = await antwort.json();
        pfade = (d.saved || []).map((s) =>
          typeof s === "string" ? s : s.path,
        );
      } else {
        uploadFehler = true;
      }
    } catch {
      uploadFehler = true;
    }
  }

  // Als fertigen Entwurf in den Chat geben: Der Nutzer ergänzt seine Frage
  // und schickt ab. Die Anhänge sind zu diesem Zeitpunkt bereits abgelegt.
  // Ein gescheiterter Upload (Sitzung abgelaufen, Server weg) wird NICHT
  // verschluckt (Review P2): der Parameter lässt den Chat eine übersetzte
  // Meldung zeigen, statt dass man an angehängte Dateien glaubt.
  const entwurf = [text, pfade.length ? `Anhänge: ${pfade.join(", ")}` : ""]
    .filter(Boolean)
    .join("\n\n");
  return Response.redirect(
    `/?tab=chat&entwurf=${encodeURIComponent(entwurf)}` +
      (uploadFehler ? "&teilen_fehler=1" : ""),
    303,
  );
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method === "POST" && url.pathname === "/share") {
    event.respondWith(
      geteiltesAblegen(event.request).catch(() =>
        Response.redirect("/?tab=chat&teilen_fehler=1", 303),
      ),
    );
  }
});
