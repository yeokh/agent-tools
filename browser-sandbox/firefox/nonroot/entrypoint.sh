#!/bin/sh
# Starts Xvnc, openbox, the browser and noVNC (websockify) as an arbitrary UID.
set -e

# Give the arbitrary UID a passwd entry (/etc/passwd is group-0 writable).
if ! whoami >/dev/null 2>&1 && [ -w /etc/passwd ]; then
  echo "app:x:$(id -u):0:app:${HOME}:/bin/sh" >> /etc/passwd
fi

export XDG_RUNTIME_DIR=/tmp/runtime
mkdir -p "$XDG_RUNTIME_DIR" "$HOME/.vnc"
chmod 700 "$XDG_RUNTIME_DIR"

SEC="-SecurityTypes None"
if [ -n "$VNC_PASSWORD" ]; then
  printf '%s' "$VNC_PASSWORD" | vncpasswd -f > "$HOME/.vnc/passwd"
  chmod 600 "$HOME/.vnc/passwd"
  SEC="-SecurityTypes VncAuth -PasswordFile $HOME/.vnc/passwd"
fi

# -ac: TigerVNC 1.16 enables X access control by default; clients are in-container only.
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1
Xvnc "$DISPLAY" -geometry "$RESOLUTION" -depth 24 -rfbport 5901 $SEC \
  -localhost -AlwaysShared -ac &
for i in $(seq 1 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.2; done

openbox &
# Restart the browser if it exits so the desktop is never empty.
# FF_KIOSK=1 -> kiosk mode; FF_OPEN_URL -> start page; FF_CUSTOM_ARGS -> extra flags.
set --
[ "$FF_KIOSK" = "1" ] && set -- --kiosk
# shellcheck disable=SC2086
set -- "$@" $FF_CUSTOM_ARGS
[ -n "$FF_OPEN_URL" ] && set -- "$@" "$FF_OPEN_URL"
( while true; do browser "$@"; sleep 2; done ) &

exec websockify --web /opt/novnc 6080 localhost:5901
