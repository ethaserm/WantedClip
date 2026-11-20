#!/usr/bin/env bash
# One command to set WantedClip up on a fresh Ubuntu or Debian server (an Oracle "Always Free" machine or any small VPS):
#     bash deploy/server/install.sh
# It installs Docker and Tailscale, asks for a password, starts the app, and prints the address to open on your phone.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n== %s\n' "$*"; }
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"

say "1/4  Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | $SUDO sh
fi
$SUDO systemctl enable --now docker >/dev/null 2>&1 || true

say "2/4  Tailscale (a private link between your devices and this server; nothing is opened to the internet)"
if ! command -v tailscale >/dev/null 2>&1; then
  curl -fsSL https://tailscale.com/install.sh | $SUDO sh
fi
if ! $SUDO tailscale ip -4 >/dev/null 2>&1; then
  echo "Open the link below on your phone or computer, sign in with the SAME account you use in the Tailscale app on your phone:"
  $SUDO tailscale up
fi
BIND_IP="$($SUDO tailscale ip -4 | head -n1)"

say "3/4  Password for the app"
if [ ! -f .env ] || ! grep -q '^WANTEDCLIP_PASSWORD=' .env; then
  while :; do
    read -r -s -p "Choose a password (8 or more characters): " PW; echo
    [ "${#PW}" -ge 8 ] && break
    echo "Too short."
  done
  printf 'WANTEDCLIP_PASSWORD=%s\n' "$PW" > .env
fi
sed -i '/^BIND_IP=/d' .env
printf 'BIND_IP=%s\n' "$BIND_IP" >> .env
chmod 600 .env
mkdir -p data

say "4/4  Starting WantedClip (the first time it builds, which takes a few minutes)"
$SUDO docker compose up -d --build

say "Done"
echo "On your phone (with the Tailscale app switched on), open:   http://$BIND_IP:8795/"
echo "Sign in with the password you chose. Your projects and recordings are kept in:  $(pwd)/data"
echo "Update later:  bash deploy/server/install.sh   (it keeps your password and data)"
