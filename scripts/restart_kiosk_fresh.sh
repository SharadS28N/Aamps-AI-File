#!/usr/bin/env bash
set -e

echo "=== Stopping clock-kiosk.service ==="
systemctl --user stop clock-kiosk.service 2>/dev/null || true

echo "=== Killing all running firefox-esr ==="
pkill -9 -f firefox-esr 2>/dev/null || true
sleep 1

echo "=== Cleaning Firefox session store & cache ==="
PROFILE_DIR="/home/aamps/.config/mozilla/firefox/icceihco.default-esr"
if [ -d "$PROFILE_DIR" ]; then
    rm -rf "$PROFILE_DIR"/sessionstore*
    rm -f "$PROFILE_DIR"/recovery.jsonlz4
    rm -rf /home/aamps/.cache/mozilla/firefox/icceihco.default-esr/*
    
    cat << 'PREF' > "$PROFILE_DIR/user.js"
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("browser.sessionstore.max_resumed_crashes", 0);
user_pref("browser.sessionstore.enabled", false);
user_pref("browser.startup.page", 1);
user_pref("browser.startup.homepage", "http://localhost:8088/");
user_pref("browser.cache.disk.enable", false);
user_pref("browser.cache.memory.enable", false);
user_pref("browser.shell.checkDefaultBrowser", false);
PREF
    echo "user.js configured successfully in $PROFILE_DIR."
fi

echo "=== Updating autostart entry to use systemd unit ==="
cat << 'AUTO' > /home/aamps/.config/autostart/night-clock.desktop
[Desktop Entry]
Type=Application
Name=Night Clock
Comment=Persistent full-screen night clock
Exec=/usr/bin/systemctl --user start clock-kiosk.service
Terminal=false
X-GNOME-Autostart-enabled=true
AUTO

echo "=== Starting clock-kiosk.service ==="
systemctl --user daemon-reload
systemctl --user start clock-kiosk.service
sleep 3
systemctl --user status clock-kiosk.service --no-pager
