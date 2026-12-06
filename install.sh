#!/usr/bin/env bash
set -euo pipefail

# This installer owns the historical framebuffer stack and changes boot/login.
# Never run it over the separately deployed embedded services.
if [ -e /etc/systemd/system/volpe-embedded-core.service ]; then
  echo "Embedded Brain detected: use tools/package_embedded.py and tools/pi_stage.py; legacy install refused." >&2
  exit 1
fi

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo ./install.sh" >&2
  exit 1
fi

APP_USER="${SUDO_USER:-pi}"
APP_DIR="/opt/volp-e"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[Volp-E] Installing packages..."
apt-get update
apt-get install -y python3 python3-opencv python3-picamera2 rsync curl espeak-ng alsa-utils

if apt-cache show python3-pycoral >/dev/null 2>&1; then
  apt-get install -y python3-pycoral
fi

echo "[Volp-E] Copying app to ${APP_DIR}..."
mkdir -p "$APP_DIR"
rsync -a --delete \
  --exclude '.git' \
  --exclude 'models/*.tflite' \
  "$SOURCE_DIR/" "$APP_DIR/"

chmod +x "$APP_DIR/bin/start-face-fb.sh"
chmod +x "$APP_DIR/bin/start-vision.sh"
chmod +x "$APP_DIR/update.sh"
chmod +x "$APP_DIR/brain/volpe_brain.py"
chmod +x "$APP_DIR/face/fb_face.py"
chmod +x "$APP_DIR/vision/face_tracker.py"
chmod +x "$APP_DIR/vision/debug_snapshot.py"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"
usermod -aG audio "$APP_USER" >/dev/null 2>&1 || true

echo "[Volp-E] Installing systemd services..."
if [ ! -f /etc/default/volp-e ]; then
  cat > /etc/default/volp-e <<'DEFAULTS'
# Optional desktop brain URL, for example:
# VOLPE_EXTERNAL_BRAIN_URL=http://IP_DU_PC:8787
VOLPE_EXTERNAL_BRAIN_URL=
DEFAULTS
fi

cp "$APP_DIR/systemd/volpe-brain.service" /etc/systemd/system/volpe-brain.service
cp "$APP_DIR/systemd/volpe-vision.service" /etc/systemd/system/volpe-vision.service
cp "$APP_DIR/systemd/volpe-face-fb.service" /etc/systemd/system/volpe-face-fb.service
sed -i "s/^User=.*/User=${APP_USER}/" /etc/systemd/system/volpe-brain.service
sed -i "s/^User=.*/User=${APP_USER}/" /etc/systemd/system/volpe-vision.service

systemctl daemon-reload
systemctl enable volpe-brain.service
systemctl enable volpe-vision.service
systemctl enable volpe-face-fb.service
systemctl stop volpe-face-svg.service >/dev/null 2>&1 || true
systemctl disable volpe-face-svg.service >/dev/null 2>&1 || true
rm -f /etc/systemd/system/volpe-face-svg.service
rm -f /etc/systemd/system/volpe-face@.service
systemctl disable "volpe-face@${APP_USER}.service" >/dev/null 2>&1 || true
systemctl disable getty@tty1.service >/dev/null 2>&1 || true
systemctl set-default multi-user.target

mkdir -p /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/volpe-autologin.conf <<GETTY
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin ${APP_USER} --noclear %I \$TERM
GETTY

USER_HOME="$(getent passwd "$APP_USER" | cut -d: -f6)"
if [ -n "$USER_HOME" ] && [ -d "$USER_HOME" ]; then
  cat > "$USER_HOME/.bash_profile" <<'PROFILE'
# Volp-E face is rendered by volpe-face-fb.service directly on /dev/fb0.
PROFILE
  chown "$APP_USER:$APP_USER" "$USER_HOME/.bash_profile"
fi

echo "[Volp-E] Done."
echo "Start now with:"
echo "  sudo systemctl start volpe-brain.service"
echo "  sudo systemctl start volpe-vision.service"
echo "  sudo systemctl start volpe-face-fb.service"
echo
echo "Vision is enabled at boot."
echo "Check it with:"
echo "  sudo systemctl status volpe-vision.service --no-pager"
echo
echo "Test modes:"
echo "  curl 'http://127.0.0.1:8765/api/mode?mode=alert'"
echo "  curl 'http://127.0.0.1:8765/api/mode?mode=normal'"
