#!/data/data/com.termux/files/usr/bin/bash
# Azan for IMOU cameras - Android install (Termux)
# Usage (inside Termux):
#   curl -fsSL https://raw.githubusercontent.com/meetasharali/imou-azan/main/scripts/install-termux.sh | bash
# Add MP3 upload support (bigger download):  ... | bash -s -- --with-ffmpeg
set -e
REPO="https://github.com/meetasharali/imou-azan"
DIR="$HOME/imou-azan"

echo ""
echo "== Azan for IMOU cameras: Android install =="
pkg update -y
pkg install -y python git
if [ "$1" = "--with-ffmpeg" ]; then pkg install -y ffmpeg; fi

if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
else
  git clone --depth 1 "$REPO" "$DIR"
fi

# start automatically when the phone restarts (needs the Termux:Boot app, opened once)
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/start-imou-azan" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd "$HOME/imou-azan" && exec python -m imou_azan >> "$HOME/imou-azan.log" 2>&1
EOF
chmod +x "$HOME/.termux/boot/start-imou-azan"

# handy commands
cat > "$PREFIX/bin/azan-start" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
pkill -f "python -m imou_azan" 2>/dev/null
termux-wake-lock
cd "$HOME/imou-azan" && nohup python -m imou_azan >> "$HOME/imou-azan.log" 2>&1 &
sleep 2
IP=$(cd "$HOME/imou-azan" && python -c "from imou_azan.discovery import local_ip; print(local_ip())")
echo ""
echo "Azan service is running."
echo "Open this on any phone or computer on the same Wi-Fi:  http://$IP:8080"
echo "(on this phone you can also use http://localhost:8080)"
EOF
cat > "$PREFIX/bin/azan-stop" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
pkill -f "python -m imou_azan" && echo "Stopped." ; termux-wake-unlock
EOF
cat > "$PREFIX/bin/azan-update" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
git -C "$HOME/imou-azan" pull --ff-only && azan-start
EOF
chmod +x "$PREFIX/bin/azan-start" "$PREFIX/bin/azan-stop" "$PREFIX/bin/azan-update"

azan-start
echo ""
echo "IMPORTANT for reliable azan on Android:"
echo "  1. Keep the phone plugged in and on the Wi-Fi where the cameras are."
echo "  2. Android Settings > Apps > Termux > Battery > Unrestricted (no battery optimisation)."
echo "  3. Install the 'Termux:Boot' app (same place you got Termux) and open it once,"
echo "     so the azan service starts again after the phone restarts."
echo "Commands: azan-start, azan-stop, azan-update"
