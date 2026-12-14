# Azan for IMOU cameras

Plays the **azan automatically at every prayer time** through the built-in speakers of your **IMOU** Wi-Fi cameras, indoors and outdoors, on all cameras at once. Nobody needs to open the IMOU app, hold the mic button or press anything.

- 🕌 **Prayer times calculated offline** for your location. 17 calculation methods, Hanafi or Shafi'i Asr, per-prayer adjustments or fixed jamaat times.
- 📷 **Finds your IMOU cameras automatically** on the local network. Type each camera's safety code once.
- 🔊 **Plays on every camera together.** Volume per camera, a test beep, a separate Fajr azan if you like.
- 📱 **Simple setup page** you open from any phone on the same Wi-Fi.
- 🏠 **Runs locally.** No cloud, no account, no subscription. Camera codes never leave the device.
- 🧩 **No extra software needed.** Pure Python standard library; FFmpeg is optional (only for MP3 uploads).

> Not affiliated with or endorsed by IMOU. "IMOU" is used only to say which cameras this works with.

---

## How it works

```
 Always-on device (mini PC / Android phone / Raspberry Pi / NAS)        IMOU cameras (same Wi-Fi)
 ┌─────────────────────────────────────────────┐                     ┌──────────────┐
 │ prayer times → scheduler → audio sender      │ ── local network ─▶ │ 🔊 Camera 1   │
 │ web setup page  http://<device>:8080         │ ── local network ─▶ │ 🔊 Camera 2   │
 └─────────────────────────────────────────────┘                     └──────────────┘
```

IMOU cameras (built on Dahua technology) accept audio for their speaker through the standard **ONVIF RTSP audio backchannel** on the local network. That's the same "talk" feature the app's mic button uses, without going through the cloud. The device logs in with the camera's **safety code**, opens the speaker channel and streams the azan as phone-quality audio (G.711, 8 kHz).

**Important:** the device must be on the **same network as the cameras** and **stay on**. One device per location: one for the office, another for home if you want it there too.

## What you need

1. IMOU cameras with a speaker (two-way talk), connected to Wi-Fi or a cable.
2. Each camera's **safety code**: printed on the sticker on the camera (and on the box). It's case-sensitive.
3. One always-on device on the same network (pick one):

| Device | Notes |
|---|---|
| **Mini PC** (Windows or Linux) | Most reliable. Recommended for offices. |
| **Android phone** (app) | Free if you have a spare one. Keep it plugged in. |
| **Raspberry Pi / Linux box** | Reliable, low power. |
| **NAS with Docker** | If you already own one. |

---

## Install

### 📱 Android phone (app)

1. On the phone, download **`ImouAzan-Android.apk`** from the [latest release](https://github.com/meetasharali/imou-azan/releases/latest).
2. Open it. If Android asks, allow your browser to **install unknown apps**, then tap **Install**.
   (64-bit phone with Android 8 or newer, which covers almost every phone from 2017 on.)
3. Open **Azan for IMOU**. Allow notifications, and tap **Allow** when it asks to run without battery restrictions.
4. The setup page appears inside the app (see *First-time setup* below).

It keeps running in the background (you'll see a small "Azan for IMOU is running" notification) and starts again after the phone restarts. Keep the phone **plugged in** and on the cameras' Wi-Fi. Other phones and computers on the same Wi-Fi can open the page too, at `http://<phone-ip>:8080`.

> Updating: install the newer APK over the old one. If Android says *"App not installed"*, uninstall the old version first (you'll need to enter your settings again).

<details><summary>Alternative: Termux (for advanced users)</summary>

1. Install **Termux** from **F-Droid**, not the Play Store.
2. In Termux:
   ```bash
   pkg install -y python git
   curl -fsSLo install.sh https://raw.githubusercontent.com/meetasharali/imou-azan/main/scripts/install-termux.sh && bash install.sh
   ```
3. Open `http://localhost:8080`. Commands: `azan-start`, `azan-stop`, `azan-update`.
</details>

### 🖥️ Windows (laptop, mini PC or any PC that stays on)

**Easiest: no commands.**
1. Download **`ImouAzan-Windows.zip`** from the [latest release](https://github.com/meetasharali/imou-azan/releases/latest).
2. Right-click → **Extract All** (to Documents, for example), then open the folder and double-click **`ImouAzan.exe`**.
   If Windows shows *"Windows protected your PC"*, click **More info → Run anyway** (the app is unsigned but open source).
3. The setup page opens in your browser. **Start with Windows** and **Keep this computer awake** are switched on automatically; you can change them under *This computer*.

You can close the browser tab; the azan keeps running in the background. Double-click `ImouAzan.exe` again any time to reopen the page.

**Alternative (installs Python):** open **PowerShell** and paste:
```powershell
irm https://raw.githubusercontent.com/meetasharali/imou-azan/main/scripts/install-windows.ps1 | iex
```
This installs Python (and FFmpeg) with Windows' own installer (winget), installs the app, makes it start when you sign in, and opens the setup page. If Windows asks about the firewall, allow **Private networks** so phones can open the page.

**For a mini PC that should survive power cuts:**
- Set the BIOS option *"Restore on AC power loss" → Power On*.
- Turn on automatic sign-in (Win + R → `netplwiz`; on some Windows versions use Settings → Accounts → Sign-in options).
- Settings → System → Power → *Sleep: Never*.

### 🐧 Linux mini PC / Raspberry Pi
```bash
curl -fsSL https://raw.githubusercontent.com/meetasharali/imou-azan/main/scripts/install-linux.sh | sudo bash
```
Runs as a background service that starts at boot (no login needed). Check the time zone with `timedatectl`.

### 🐳 Docker (NAS / server, Linux host)
```bash
git clone https://github.com/meetasharali/imou-azan && cd imou-azan
# edit TZ in docker-compose.yml, then:
docker compose up -d
```
`network_mode: host` is required so the app can find cameras on your network.

### Manual (any OS with Python 3.8+)
```bash
git clone https://github.com/meetasharali/imou-azan && cd imou-azan
python -m imou_azan            # setup page on http://<this-device>:8080
python -m imou_azan scan       # list IMOU cameras on this network
python -m imou_azan beep 192.168.1.20   # test one camera's speaker
```

---

## First-time setup (on the web page)

1. **Create an admin password.** It protects the page.
2. **Location:** search your city or press *Detect*, choose the **calculation method** and **Asr** (Hanafi / Shafi'i), then **Save settings**.
3. **Cameras:** press **Scan network**. For each camera, type its **safety code**, press **Save & check**, then **Test beep**. You should hear 3 beeps from that camera.
4. Press **Play 10-second test** to hear the azan on all cameras.
5. Done. The top of the page shows the next azan and a countdown.

Optional: per-prayer **adjust (minutes)** or **fixed time** (e.g. your masjid's jamaat time), **volume** per camera, your own **azan** or **Fajr azan** recording.

## Troubleshooting

| Problem | Fix |
|---|---|
| Scan finds no cameras | The device must be on the **same Wi-Fi/router** as the cameras. Some routers have "AP/client isolation" or guest networks that block this. Turn it off or use the main network. You can also add a camera by IP. |
| "Wrong safety code" | It's case-sensitive and printed on the camera's sticker. If you changed the device password in the IMOU app, try that instead. |
| "No speaker channel" | That model doesn't offer audio to its speaker over the local network. Please open an issue with the model name. |
| Azan is late or missing | The device was asleep or off. The app won't play more than 3 minutes late. Check the device's time zone and clock. |
| Too quiet / too loud | Per-camera volume on the page (10–200%), plus the speaker volume in the IMOU app. |
| Echo between cameras | Cameras start together, but Wi-Fi can add small delays. Turn off the azan on cameras that are very close to each other. |

## Security & privacy

- Everything runs on your device in your network. No cloud, no tracking.
- On Android, the codes stay inside the app's private storage, which other apps can't read.
- Safety codes work like API keys: **write-only**. Once saved, nobody can read them back from the page, not even the admin. You can only replace or delete them.
- They're stored on the device only. On Windows they're **encrypted with DPAPI**, tied to your Windows account, so other Windows users on the PC and anyone who copies the file can't decrypt them. On Linux/Android they're in a file that only the app's user account can open.
- The setup page is password-protected. **Don't** forward port 8080 or the cameras' ports to the internet.
- Internet is only used for optional city search / location detection (OpenStreetMap Nominatim, ipwho.is).

## Tested with

| Model | Result |
|---|---|
| IMOU Cruiser SC (outdoor PT) | ✅ login, speaker channel, beeps |

Other IMOU models are very likely to work (same Dahua-based firmware) but are untested. Please report your model in an issue.

## Credits & license

- Code: MIT License. See [LICENSE](LICENSE).
- Default azan: *"Beautiful adhan.ogg"* by **Adam-synagda**, Wikimedia Commons, **CC0 1.0** (public domain).
- Prayer-time math follows the standard astronomical method used by common prayer-time calculators. Verified against the Aladhan API.
