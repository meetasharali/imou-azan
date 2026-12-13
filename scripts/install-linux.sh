#!/usr/bin/env bash
# Azan for IMOU cameras - Linux install (mini PC with Ubuntu/Debian, Raspberry Pi OS, old laptop)
# Usage:  curl -fsSL https://raw.githubusercontent.com/meetasharali/imou-azan/main/scripts/install-linux.sh | sudo bash
set -e
REPO="https://github.com/meetasharali/imou-azan"
DIR="/opt/imou-azan"
RUN_USER="${SUDO_USER:-$(whoami)}"

if [ "$(id -u)" -ne 0 ]; then echo "Please run with sudo"; exit 1; fi
echo "== Azan for IMOU cameras: Linux install =="
if command -v apt-get >/dev/null; then
  apt-get update -y && apt-get install -y python3 git ffmpeg
elif command -v dnf >/dev/null; then
  dnf install -y python3 git ffmpeg || dnf install -y python3 git
fi

if [ -d "$DIR/.git" ]; then git -C "$DIR" pull --ff-only; else git clone --depth 1 "$REPO" "$DIR"; fi
chown -R "$RUN_USER" "$DIR"

cat > /etc/systemd/system/imou-azan.service <<EOF
[Unit]
Description=Azan for IMOU cameras
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$DIR
ExecStart=/usr/bin/env python3 -m imou_azan
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now imou-azan
sleep 2
IP=$(cd "$DIR" && python3 -c "from imou_azan.discovery import local_ip; print(local_ip())")
echo ""
echo "Done. Open  http://$IP:8080  on a phone or computer on the same network."
echo "Logs: journalctl -u imou-azan -f     Update: sudo bash $DIR/scripts/install-linux.sh"
echo "Make sure the device's time zone is right:  timedatectl  (e.g. sudo timedatectl set-timezone Asia/Karachi)"
