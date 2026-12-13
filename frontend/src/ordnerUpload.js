// Ordner hochladen (Issue #84): ein Ordner wird zu einer Liste von Einträgen
// {datei: File, relpath: "projekt/sub/datei.txt"} — einzelne Dateien tragen
// relpath null. Hochgeladen wird weiter Datei für Datei (#48); der Server legt
// die Unterordner an und prüft jeden Pfadteil selbst (files.relpfad_teile).
//
// Zwei Quellen: <input webkitdirectory> (webkitRelativePath) und Drag & Drop
// (DataTransferItem.webkitGetAsEntry, rekursiv). iOS kennt keine
// Ordnerauswahl — dort blendet `kannOrdnerWaehlen()` den Knopf aus, statt
// einen toten Knopf zu zeigen.

export function istIOS(ua = typeof navigator !== "undefined" ? navigator : {}) {
  const s = ua.userAgent || "";
  // iPadOS meldet sich als Mac — erkennbar an den Touch-Punkten
  return /iPad|iPhone|iPod/.test(s) || (/Macintosh/.test(s) && (ua.maxTouchPoints || 0) > 1);
}

export function kannOrdnerWaehlen() {
  if (typeof document === "undefined" || istIOS()) return false;
  return "webkitdirectory" in document.createElement("input");
}

/** Dateien aus einem <input> (mit oder ohne webkitdirectory). */
export function ausInput(fileList) {
  return Array.from(fileList || []).map((datei) => ({
    datei,
    relpath: datei.webkitRelativePath || null,
  }));
}

/** Liste aus Dateien ODER Einträgen auf Einträge bringen. */
export function alsEintraege(liste) {
  return Array.from(liste || []).map((x) =>
    x && x.datei ? x : { datei: x, relpath: x?.webkitRelativePath || null },
  );
}

function leseVerzeichnis(leser) {
  // readEntries liefert in Stücken (Chrome: höchstens 100) — so lange
  // nachfragen, bis eine leere Liste kommt.
  return new Promise((resolve, reject) => {
    const alle = [];
    const weiter = () =>
      leser.readEntries((stueck) => {
        if (!stueck.length) return resolve(alle);
        alle.push(...stueck);
        weiter();
      }, reject);
    weiter();
  });
}

const alsDatei = (eintrag) => new Promise((resolve, reject) => eintrag.file(resolve, reject));

async function sammle(eintrag, pfad, out) {
  if (eintrag.isFile) {
    out.push({ datei: await alsDatei(eintrag), relpath: pfad ? `${pfad}/${eintrag.name}` : null });
  } else if (eintrag.isDirectory) {
    const unter = pfad ? `${pfad}/${eintrag.name}` : eintrag.name;
    const kinder = await leseVerzeichnis(eintrag.createReader());
    if (!kinder.length) return; // leerer Ordner: nichts zu übertragen
    for (const kind of kinder) await sammle(kind, unter, out);
  }
}

/**
 * Was beim Drag & Drop ankam, als Einträge. Die Items MÜSSEN noch im
 * Ereignis selbst gelesen werden — nach dem ersten await sind sie leer.
 * Ohne webkitGetAsEntry: nur die Dateien (Ordner fallen dann weg).
 */
export function ausDrop(dataTransfer) {
  const items = Array.from(dataTransfer?.items || []).filter((i) => i.kind === "file");
  const eintraege = items.map((i) => (i.webkitGetAsEntry ? i.webkitGetAsEntry() : null));
  if (!eintraege.length || eintraege.some((e) => !e)) {
    const dateien = Array.from(dataTransfer?.files || []);
    return Promise.resolve(dateien.map((datei) => ({ datei, relpath: null })));
  }
  return (async () => {
    const out = [];
    for (const e of eintraege) await sammle(e, "", out);
    return out;
  })();
}

/** Oberste Ordner der Auswahl, in Reihenfolge des ersten Auftretens. */
export function obersteOrdner(eintraege) {
  const out = [];
  for (const e of eintraege) {
    if (!e.relpath) continue;
    const oben = e.relpath.split("/")[0];
    if (!out.includes(oben)) out.push(oben);
  }
  return out;
}

/** name, name-2, name-3 … — der erste, den es noch nicht gibt. */
export function freierName(name, vorhandene) {
  const belegt = vorhandene instanceof Set ? vorhandene : new Set(vorhandene || []);
  if (!belegt.has(name)) return name;
  for (let n = 2; n < 1000; n++) if (!belegt.has(`${name}-${n}`)) return `${name}-${n}`;
  return `${name}-${Date.now()}`;
}

/** Obersten Ordner `alt` in `neu` umbenennen (nur die Einträge darin). */
export function umbenennen(eintraege, alt, neu) {
  return eintraege.map((e) =>
    e.relpath && e.relpath.split("/")[0] === alt
      ? { ...e, relpath: neu + e.relpath.slice(alt.length) }
      : e,
  );
}

/** Einträge eines obersten Ordners (bzw. die losen Dateien bei null). */
export const imOrdner = (eintraege, oben) =>
  eintraege.filter((e) => (oben === null ? !e.relpath : e.relpath?.split("/")[0] === oben));
