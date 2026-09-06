#!/usr/bin/env bash
# ==============================================================================
# Raspberry Pi Serial Port Setup Script for GPS Module
# ==============================================================================
# This script configures the hardware UART on the Raspberry Pi:
# 1. Disables Linux serial console/login shell on /dev/serial0 (ttyAMA0 / ttyS0)
#    so kernel messages and login prompts don't collide with GPS NMEA data.
# 2. Ensures UART hardware is enabled in config.txt.
# 3. Grants the current user access to the dialout group.
# ==============================================================================

set -e

echo "=================================================="
echo " Raspberry Pi UART & GPS Configuration Tool"
echo "=================================================="

# Check root privileges
if [ "$EUID" -ne 0 ]; then
    echo "[!] Please run with sudo: sudo bash $0"
    exit 1
fi

CURRENT_USER="${SUDO_USER:-$USER}"

echo "[*] Step 1: Adding '$CURRENT_USER' to 'dialout' group..."
usermod -a -G dialout "$CURRENT_USER"
echo "    [+] User added to dialout group."

echo "[*] Step 2: Stopping and disabling serial-getty services on UART..."
# Disable serial login console services that intercept UART data
for s in serial-getty@ttyAMA0.service serial-getty@ttyS0.service serial-getty@serial0.service; do
    if systemctl is-active --quiet "$s" 2>/dev/null; then
        systemctl stop "$s" || true
        echo "    [+] Stopped $s"
    fi
    if systemctl is-enabled --quiet "$s" 2>/dev/null; then
        systemctl disable "$s" || true
        echo "    [+] Disabled $s"
    fi
done

echo "[*] Step 3: Checking cmdline.txt for serial console parameters..."
CMDLINE_FILE=""
if [ -f "/boot/firmware/cmdline.txt" ]; then
    CMDLINE_FILE="/boot/firmware/cmdline.txt"
elif [ -f "/boot/cmdline.txt" ]; then
    CMDLINE_FILE="/boot/cmdline.txt"
fi

if [ -n "$CMDLINE_FILE" ]; then
    echo "    Found cmdline file: $CMDLINE_FILE"
    if grep -q "console=serial0" "$CMDLINE_FILE" || grep -q "console=ttyAMA0" "$CMDLINE_FILE" || grep -q "console=ttyS0" "$CMDLINE_FILE"; then
        echo "    [!] Removing serial console arguments from $CMDLINE_FILE..."
        cp "$CMDLINE_FILE" "${CMDLINE_FILE}.bak"
        sed -i -E 's/console=(serial0|ttyAMA0|ttyS0),[0-9]+ //g' "$CMDLINE_FILE"
        sed -i -E 's/console=(serial0|ttyAMA0|ttyS0) //g' "$CMDLINE_FILE"
        echo "    [+] Backup saved to ${CMDLINE_FILE}.bak and serial console removed."
    else
        echo "    [+] No serial console parameters found in $CMDLINE_FILE."
    fi
else
    echo "    [!] Note: cmdline.txt not found in standard /boot paths (ignoring if running in VM/container)."
fi

echo "[*] Step 4: Checking config.txt for enable_uart=1..."
CONFIG_FILE=""
if [ -f "/boot/firmware/config.txt" ]; then
    CONFIG_FILE="/boot/firmware/config.txt"
elif [ -f "/boot/config.txt" ]; then
    CONFIG_FILE="/boot/config.txt"
fi

if [ -n "$CONFIG_FILE" ]; then
    echo "    Found config file: $CONFIG_FILE"
    if ! grep -q "^enable_uart=1" "$CONFIG_FILE"; then
        echo "    [+] Appending enable_uart=1 to $CONFIG_FILE..."
        echo "" >> "$CONFIG_FILE"
        echo "# Enable UART for GPS module" >> "$CONFIG_FILE"
        echo "enable_uart=1" >> "$CONFIG_FILE"
    else
        echo "    [+] enable_uart=1 is already enabled."
    fi
else
    echo "    [!] Note: config.txt not found in standard /boot paths (ignoring if running in VM/container)."
fi

echo "=================================================="
echo " Configuration complete!"
echo " If changes were made to /boot files, please reboot:"
echo "   sudo reboot"
echo "=================================================="
