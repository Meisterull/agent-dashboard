#!/bin/bash
# Lokale CA + Server-Zertifikat für das Dashboard erzeugen (LAN-Betrieb ohne
# öffentliche Domain). Die CA wird nur beim ersten Lauf angelegt; das
# Server-Zertifikat (825 Tage — mehr mögen Mobilgeräte nicht) kann jederzeit
# neu ausgestellt werden, ohne dass Handys die CA neu importieren müssen.
#
# Aufruf:  scripts/make_cert.sh [domain] [ip-oder-domain ...]
# Ergebnis in ssl/: ca.crt (aufs Handy!), fullchain.pem, privkey.pem
# Danach: docker compose restart
set -euo pipefail

# ssl/ ist gitignored, existiert auf einem frischen Clone also nicht — ohne
# mkdir -p scheiterte das Script hier mit "No such file or directory".
SSL_DIR="$(cd "$(dirname "$0")/.." && pwd)/ssl"
mkdir -p "$SSL_DIR"
cd "$SSL_DIR"

# docker-compose.yml mountet fullchain.pem/privkey.pem/ca.crt einzeln (damit
# ca.key NICHT in den Container wandert). Startet jemand den Stack vor diesem
# Script, legt Docker an ihrer Stelle leere Verzeichnisse an — die hier
# wegräumen, sonst scheitert openssl gleich mit "Is a directory".
for f in fullchain.pem privkey.pem ca.crt; do
    [ -d "$f" ] && rmdir "$f" || true
done

DOMAIN=${1:-agent-dashboard.local}
shift || true

if [ ! -f ca.key ]; then
    echo "== erzeuge CA (10 Jahre) =="
    openssl req -x509 -newkey rsa:4096 -nodes -days 3650 \
        -keyout ca.key -out ca.crt \
        -subj "/CN=agent-dashboard CA" \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign"
    chmod 600 ca.key
fi

# IPv4-Adressen werden IP-, alles andere DNS-Einträge (z.B.
# steuerung.fritz.box — die FritzBox löst den Hostnamen auch für VPN-Clients
# auf, Pi-hole-Namen wie agent-dashboard.local dagegen nur im LAN). Das gilt
# auch für das ERSTE Argument (Bug-Hunt N5: eine IP dort wurde DNS-Eintrag,
# und Browser lehnen dann die Verbindung über die IP ab).
san_eintrag() {
    if [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        echo "IP:$1"
    else
        echo "DNS:$1"
    fi
}
SAN="$(san_eintrag "$DOMAIN"),DNS:localhost,IP:127.0.0.1"
for arg in "$@"; do
    SAN="$SAN,$(san_eintrag "$arg")"
done
echo "== stelle Server-Zertifikat aus: $SAN =="

# Erst in .neu-Dateien, am Ende umbenennen (Bug-Hunt N5): scheiterte die
# Signatur, war privkey.pem schon ersetzt, fullchain.pem aber noch das alte —
# Schlüssel und Zertifikat passten nicht mehr zusammen, nginx startete nicht.
rm -f privkey.pem.neu server.crt.neu fullchain.pem.neu server.csr
openssl req -newkey rsa:2048 -nodes \
    -keyout privkey.pem.neu -out server.csr -subj "/CN=$DOMAIN"
chmod 600 privkey.pem.neu
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 825 \
    -extfile <(printf 'subjectAltName=%s\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature,keyEncipherment\nbasicConstraints=CA:FALSE\n' "$SAN") \
    -out server.crt.neu
cat server.crt.neu ca.crt > fullchain.pem.neu
mv -f server.crt.neu server.crt
mv -f fullchain.pem.neu fullchain.pem
mv -f privkey.pem.neu privkey.pem
rm -f server.csr

echo "== fertig: $(pwd)/{fullchain.pem,privkey.pem,ca.crt} =="
openssl x509 -in server.crt -noout -subject -enddate -ext subjectAltName
