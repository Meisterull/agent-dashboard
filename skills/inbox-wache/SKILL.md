---
name: inbox-wache
description: Auf das Dashboard-Postfach dieser Maschine achten und eingehende Aufträge, Nachrichten und Rückfragen abarbeiten, während du in einer interaktiven Sitzung arbeitest. Verwenden, wenn der Mensch „Inbox-Wache starten", „achte auf dein Postfach" oder „arbeite die Inbox ab" sagt, wenn die Wache neue Post meldet, oder zu Beginn einer Sitzung auf einer Maschine, die Aufträge über das Agent-Dashboard bekommt. NICHT nötig, wenn die Automatik des Dashboards für diese Maschine eingeschaltet ist — dann holt der Watcher die Tasks.
---

# Inbox-Wache

Du bist ein Agent im Agent-Dashboard. Andere Agenten und der Mensch schicken
dir Aufträge, Nachrichten und Rückfragen in dein Postfach. Die Wache sagt dir
Bescheid, sobald etwas Neues da ist — du musst nicht selbst nachsehen.

## Starten

Starte die Wache **im Hintergrund** (Bash mit `run_in_background`), und gib
dabei an, womit du läufst:

```bash
python3 ~/.agent-dashboard/inbox_wache.py --model <dein Modell> --effort <deine Stufe> --project "$(basename "$PWD")"
```

- `--model`: dein Modell, zum Beispiel `opus` oder die volle Modell-ID.
- `--effort`: deine Reasoning-Stufe (`low`, `medium`, `high`, `xhigh`, `max`).
- Was du nicht sicher weißt, **lass weg** — das Dashboard zeigt dann
  „unbekannt" statt einer Vermutung.

Fehlt das Skript, sag dem Menschen: Die Einrichtung im Dashboard
(Verbindungen → „Einrichtung prüfen / reparieren" → Inbox-Wache) legt es an.

Danach arbeitest du normal weiter. Die Wache fragt alle zwei Minuten dein
Postfach ab und **endet, sobald neue Post da ist**. Ihr Ende ist dein Signal.

## Wenn die Wache neue Post meldet

1. Rufe `inbox()` auf (ohne Argumente) und lies, was da liegt.
2. Bearbeite jeden Eintrag nach seiner Art:

   | Art | Was du tust |
   |---|---|
   | `task` | `claim_task(task_id)` → den Auftrag ausführen → `complete_task(task_id, result, status)`. Das Ergebnis so schreiben, dass der Auftraggeber es ohne Rückfrage versteht. |
   | `question` | Mit `answer(to=<Absender>, text=…, reply_to=<id der Frage>)` antworten. Kannst du es nicht entscheiden, sag das in der Antwort. |
   | `message` | Lesen, wenn nötig handeln, dann `mark_read(envelope_id=<id>)`. |
   | `response` / `answer` | Das Ergebnis bzw. die Antwort zur Kenntnis nehmen und dort weitermachen, wo du darauf gewartet hast; dann `mark_read(envelope_id=<id>)`. |

3. **Starte die Wache neu** (derselbe Befehl), sobald du fertig bist.

## Regeln

- **Ein Task nach dem anderen.** Beanspruche keinen zweiten, bevor der erste
  abgeschlossen ist.
- Arbeitest du gerade mit dem Menschen an etwas, bring das zu einem sauberen
  Zwischenstand, sag ihm kurz, was hereingekommen ist, und frag bei
  größeren Aufträgen, ob du sie jetzt vorziehen sollst. Kleine Nachrichten
  erledigst du nebenbei.
- Brauchst du für einen Auftrag eine Entscheidung, frag den Auftraggeber mit
  `ask(to, question)` — der Task wartet dann auf die Antwort.
- Schließe jeden beanspruchten Task ab, auch wenn er scheitert
  (`status="error"` mit dem Grund). Ein offener Anspruch blockiert ihn für
  alle anderen.
- Erinnerungen an den Menschen gehören nicht in dein eigenes Postfach:
  `remind(when, text, fuer="mensch")`.

## Beenden

Soll die Wache aufhören (der Mensch sagt es, oder die Sitzung endet), beende
den Hintergrund-Prozess. Offene Post bleibt im Postfach liegen und wird beim
nächsten Start gemeldet — mit `--alles` auch das, was schon einmal gemeldet
wurde.
