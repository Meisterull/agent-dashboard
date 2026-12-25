#!/usr/bin/env bash
# Gast-Benutzer auf dieser Maschine einrichten (25.12.2026, Agent-Dashboard).
#
#   sudo bash ~/.agent-dashboard/gast_einrichten.sh <linux-name> <konto-ordner|-> '<ssh-public-key>' <projektordner>...
#
# Das Dashboard legt dieses Skript hierher und zeigt die fertige Zeile im
# Dialog „Benutzer“. Wiederholbar (idempotent): bei neuen Freigaben einfach
# noch einmal ausführen.
#
# Was es tut:
#   * Paket acl installieren (falls setfacl fehlt).
#   * Linux-Benutzer anlegen: KEIN Passwort (gesperrt), keine Zusatzgruppen
#     (also kein docker, kein sudo). Anmeldung nur mit dem Schlüssel des
#     Dashboards, ohne Port-/Agent-Weiterleitung.
#   * Je Projektordner: Lesen+Schreiben für den Gast (rekursiv, auch als
#     Vorgabe für neue Dateien), dazu für den Eigentümer des Ordners als
#     Vorgabe — Dateien, die der Gast anlegt, bleiben für dich bearbeitbar.
#   * Der Gast sieht den Ordner als ~<gast>/<ordnername> (Bind-Mount, Eintrag
#     in /etc/fstab). Er braucht dadurch KEIN Recht auf dein Home — mit einem
#     Durchgangsrecht dort könnte er jeden für „andere“ lesbaren Ordner
#     darunter öffnen, dessen Namen er kennt (nachgestellt 25.12.2026).
#   * Git: der Ordner als safe.directory für den Gast.
#   * Konto-Ordner (z. B. .claude-zweit) im Home des Gastes anlegen — die
#     Claude-Anmeldung machst du danach im Dashboard.
#
# Was es NICHT tut: nichts löschen, keine Rechte an anderen Ordnern ändern.
# Freigabe zurücknehmen (von Hand): umount ~<gast>/<ordner>, Zeile in
# /etc/fstab entfernen, setfacl -R -x u:<gast> <projektordner>.
set -euo pipefail
# Fehler mit Zeile melden, statt still zu enden
trap 'echo "Abgebrochen in Zeile $LINENO: $BASH_COMMAND" >&2' ERR
# sudo -u <gast> … läuft im aktuellen Ordner — steht der in deinem Home,
# darf der Gast nicht hinein und git bricht ab (nachgestellt 25.12.2026)
cd /

if [ "$(id -u)" != 0 ]; then
  echo "Bitte mit sudo ausführen." >&2
  exit 1
fi
if [ $# -lt 4 ]; then
  echo "Aufruf: sudo bash $0 <linux-name> <konto-ordner|-> '<ssh-public-key>' <projektordner>..." >&2
  exit 2
fi

NAME=$1
KONTO=$2
SCHLUESSEL=$3
shift 3

if ! [[ $NAME =~ ^[a-z][a-z0-9_-]{0,31}$ ]] || [[ $NAME == root ]]; then
  echo "Ungültiger Benutzername: $NAME" >&2
  exit 2
fi
if [ "$KONTO" != "-" ] && ! [[ $KONTO =~ ^\.?[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; then
  echo "Ungültiger Konto-Ordner: $KONTO" >&2
  exit 2
fi
if ! [[ $SCHLUESSEL =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9:@._-]+)?$ ]]; then
  echo "Ungültiger Schlüssel (erwartet ssh-ed25519 …)" >&2
  exit 2
fi

if ! command -v setfacl >/dev/null 2>&1; then
  echo "→ Paket acl installieren"
  apt-get install -y acl >/dev/null 2>&1 || { apt-get update -qq && apt-get install -y acl >/dev/null; }
fi

MARKE="Agent-Dashboard Gast"
if id "$NAME" >/dev/null 2>&1; then
  # nur einen Benutzer anfassen, den dieses Skript selbst angelegt hat —
  # sonst sperrte ein Gast mit deinem Namen dein eigenes Passwort
  if [ "$(getent passwd "$NAME" | cut -d: -f5)" != "$MARKE" ]; then
    echo "Benutzer $NAME gibt es schon und ist kein Gast des Dashboards — abgebrochen." >&2
    exit 2
  fi
  echo "→ Benutzer $NAME gibt es schon"
else
  echo "→ Benutzer $NAME anlegen"
  useradd --create-home --shell /bin/bash --comment "$MARKE" "$NAME"
fi
passwd --lock "$NAME" >/dev/null
HEIM=$(getent passwd "$NAME" | cut -d: -f6)

echo "→ SSH-Schlüssel des Dashboards eintragen"
install -d -m 700 -o "$NAME" -g "$NAME" "$HEIM/.ssh"
ZEILE="no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-user-rc $SCHLUESSEL"
touch "$HEIM/.ssh/authorized_keys"
if ! grep -qxF "$ZEILE" "$HEIM/.ssh/authorized_keys"; then
  printf '%s\n' "$ZEILE" >> "$HEIM/.ssh/authorized_keys"
fi
chown "$NAME:$NAME" "$HEIM/.ssh/authorized_keys"
chmod 600 "$HEIM/.ssh/authorized_keys"

if [ "$KONTO" != "-" ]; then
  echo "→ Konto-Ordner $HEIM/$KONTO"
  install -d -m 700 -o "$NAME" -g "$NAME" "$HEIM/$KONTO"
fi

if [ "$HEIM" != "/home/$NAME" ]; then
  echo "Achtung: Home von $NAME ist $HEIM — das Dashboard erwartet /home/$NAME." >&2
fi

for ROH in "$@"; do
  P=$(realpath -e -- "$ROH")
  if [ ! -d "$P" ] || [ "$P" = / ] || [[ $P =~ [[:space:]\\] ]]; then
    echo "Kein Projektordner (oder Leerzeichen im Pfad): $ROH" >&2
    exit 3
  fi
  case "$P/" in "$HEIM"/*) echo "Projektordner liegt im Home des Gastes: $P" >&2; exit 3;; esac
  EIGNER=$(stat -c %U "$P")
  Z="$HEIM/$(basename "$P")"
  echo "→ Rechte auf $P (für $NAME, Vorgabe auch für $EIGNER)"
  setfacl -R -P -m "u:$NAME:rwX" "$P"
  find "$P" -type d -exec setfacl -m "d:u:$NAME:rwX,d:u:$EIGNER:rwX" {} +

  echo "→ $P erscheint als $Z"
  ZEILE_FSTAB="$P $Z none bind,nofail 0 0"
  if grep -qE "^[^#[:space:]]+[[:space:]]+$Z[[:space:]]" /etc/fstab && ! grep -qxF "$ZEILE_FSTAB" /etc/fstab; then
    echo "$Z ist in /etc/fstab schon für einen anderen Ordner eingetragen." >&2
    exit 3
  fi
  if [ -e "$Z" ] && ! mountpoint -q "$Z" && [ -n "$(ls -A "$Z" 2>/dev/null)" ]; then
    echo "$Z gibt es schon und ist nicht leer." >&2
    exit 3
  fi
  install -d -m 755 -o "$NAME" -g "$NAME" "$Z"
  grep -qxF "$ZEILE_FSTAB" /etc/fstab || printf '%s\n' "$ZEILE_FSTAB" >> /etc/fstab
  mountpoint -q "$Z" || mount --bind "$P" "$Z"

  if command -v git >/dev/null 2>&1 && [ -d "$P/.git" ]; then
    if ! sudo -u "$NAME" -H git config --global --get-all safe.directory 2>/dev/null | grep -qxF "$Z"; then
      sudo -u "$NAME" -H git config --global --add safe.directory "$Z"
    fi
  fi
done

echo
echo "Fertig. $NAME kommt nur über das Dashboard herein (kein Passwort)."
echo "Gruppen von $NAME: $(id -nG "$NAME")"
